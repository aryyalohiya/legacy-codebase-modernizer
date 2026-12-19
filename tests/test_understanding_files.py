"""Tests for project.understanding.files: the bottom-up walk, retries, flagging and the cache."""

from pathlib import Path
from typing import Any

import pytest

from project.llm.client import LLMError, M, Size
from project.llm.fake import FakeClient
from project.understanding.cache import SummaryCache
from project.understanding.files import FileWalkResult, summarize_files
from project.understanding.models import GraphView, ManifestView, SymbolsView

CODE = {
    "utils.py": "def utils_code():\n    return {'x': 1}\n",
    "a.py": "import b\nimport utils\n\ndef a_code():\n    return utils.utils_code()\n",
    "b.py": "import a\nimport utils\n\ndef b_code():\n    return a.a_code()\n",
    "main.py": "import a\n\ndef main_code():\n    return a.a_code()\n",
}
ORDER = [["utils.py"], ["a.py", "b.py"], ["main.py"]]
EDGES = [
    ("a.py", "b.py"),
    ("a.py", "utils.py"),
    ("b.py", "a.py"),
    ("b.py", "utils.py"),
    ("main.py", "a.py"),
]


def answer(*paths: str, purpose: str = "Purpose of") -> dict[str, Any]:
    """A valid UnitAnswer dict with one entry per path."""
    return {"files": [{"path": p, "summary": {"purpose": f"{purpose} {p}."}} for p in paths]}


def good_answers() -> list[str | dict[str, Any]]:
    """One good answer per unit, in order."""
    return [answer("utils.py"), answer("a.py", "b.py"), answer("main.py")]


def manifest(utils_sha: str = "sha-utils") -> ManifestView:
    """The manifest view of the small workspace."""
    files = [
        {"path": p, "language": "python", "sha256": f"sha-{p}", "is_test": False} for p in CODE
    ]
    files[0]["sha256"] = utils_sha
    return ManifestView.model_validate(
        {"language": "python", "language_version": "2.7", "files": files}
    )


SYMBOLS = SymbolsView(files={p: {"functions": [{"name": p[:-3] + "_code"}]} for p in CODE})
GRAPH = GraphView(order=ORDER, edges=[{"source": s, "target": t} for s, t in EDGES])


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A small workspace with the four files."""
    folder = tmp_path / "workspace"
    folder.mkdir()
    for path, code in CODE.items():
        (folder / path).write_text(code, encoding="utf-8")
    return folder


def walk(
    workspace: Path, client: Any, view: ManifestView | None = None, cache_name: str = "cache"
) -> FileWalkResult:
    """Run summarize_files on the small workspace with a cache next to it."""
    return summarize_files(
        manifest=view or manifest(),
        symbols=SYMBOLS,
        graph=GRAPH,
        workspace=workspace,
        client=client,
        cache=SummaryCache(workspace.parent / cache_name),
        model="model-x",
    )


def test_prompts_go_bottom_up(workspace: Path) -> None:
    client = FakeClient(good_answers())
    result = walk(workspace, client)
    purposes = [call.purpose for call in client.calls]
    assert purposes == [
        "file summary: utils.py",
        "file summary: a.py, b.py",
        "file summary: main.py",
    ]
    assert list(result.summaries) == ["a.py", "b.py", "main.py", "utils.py"]
    assert result.flagged == []
    assert (result.calls, result.cache_hits) == (3, 0)


def test_cycle_group_is_one_prompt(workspace: Path) -> None:
    client = FakeClient(good_answers())
    walk(workspace, client)
    prompt = client.calls[1].prompt
    assert "### a.py" in prompt and "### b.py" in prompt
    assert CODE["a.py"] in prompt and CODE["b.py"] in prompt


def test_prompt_holds_own_code_and_dependency_summaries_only(workspace: Path) -> None:
    client = FakeClient(good_answers())
    walk(workspace, client)
    prompt = client.calls[2].prompt
    assert CODE["main.py"] in prompt
    assert "Purpose of a.py." in prompt
    assert "a_code():" not in prompt.replace(CODE["main.py"], "")
    assert "utils_code():" not in prompt


def test_bad_answer_gets_one_retry(workspace: Path) -> None:
    broken: dict[str, Any] = {"files": [{"path": "utils.py", "summary": {"inputs": []}}]}
    client = FakeClient([broken, *good_answers()])
    result = walk(workspace, client)
    assert len(client.calls) == 4
    assert "Your previous answer was invalid" in client.calls[1].prompt
    assert result.summaries["utils.py"].purpose == "Purpose of utils.py."
    assert result.flagged == []


def test_answer_with_wrong_paths_gets_the_retry(workspace: Path) -> None:
    client = FakeClient(
        [answer("utils.py"), answer("a.py"), answer("a.py", "b.py"), answer("main.py")]
    )
    result = walk(workspace, client)
    assert len(client.calls) == 4
    assert "Your previous answer was invalid" in client.calls[2].prompt
    assert "b.py" in client.calls[2].prompt.split("Your previous answer was invalid")[1]
    assert result.flagged == []


def test_two_bad_answers_flag_the_unit_and_the_walk_goes_on(workspace: Path) -> None:
    broken: dict[str, Any] = {"files": []}
    client = FakeClient([broken, broken, answer("a.py", "b.py"), answer("main.py")])
    result = walk(workspace, client)
    assert [file.path for file in result.flagged] == ["utils.py"]
    assert result.flagged[0].reason.startswith("could not summarize: ")
    assert "utils.py" not in result.summaries
    assert list(result.summaries) == ["a.py", "b.py", "main.py"]
    ab_prompt = client.calls[2].prompt
    assert "Purpose of utils.py." not in ab_prompt
    assert ab_prompt.rstrip().endswith("none")


def test_second_run_uses_the_cache(workspace: Path) -> None:
    first = walk(workspace, FakeClient(good_answers()))
    client = FakeClient()
    second = walk(workspace, client)
    assert client.calls == []
    assert second.summaries == first.summaries
    assert (second.calls, second.cache_hits) == (0, 3)


def test_changed_file_with_new_summary_redoes_its_importers(workspace: Path) -> None:
    walk(workspace, FakeClient(good_answers()))
    # utils.py's summary changes, so a.py+b.py are asked again; their summaries change too,
    # so main.py is asked again as well.
    client = FakeClient(
        [
            answer("utils.py", purpose="New purpose of"),
            answer("a.py", "b.py", purpose="New purpose of"),
            answer("main.py"),
        ]
    )
    result = walk(workspace, client, manifest(utils_sha="sha-utils-changed"))
    assert [call.purpose for call in client.calls] == [
        "file summary: utils.py",
        "file summary: a.py, b.py",
        "file summary: main.py",
    ]
    assert result.summaries["utils.py"].purpose == "New purpose of utils.py."
    assert (result.calls, result.cache_hits) == (3, 0)


def test_unchanged_dependency_summary_stops_the_ripple(workspace: Path) -> None:
    walk(workspace, FakeClient(good_answers()))
    # utils.py's summary changes, but a.py+b.py's new summaries are the same as before,
    # so main.py still comes from the cache.
    client = FakeClient([answer("utils.py", purpose="New purpose of"), answer("a.py", "b.py")])
    result = walk(workspace, client, manifest(utils_sha="sha-utils-changed"))
    assert (result.calls, result.cache_hits) == (2, 1)


def test_changed_file_with_same_summary_keeps_its_importers_cached(workspace: Path) -> None:
    walk(workspace, FakeClient(good_answers()))
    client = FakeClient([answer("utils.py")])
    result = walk(workspace, client, manifest(utils_sha="sha-utils-changed"))
    assert len(client.calls) == 1
    assert (result.calls, result.cache_hits) == (1, 2)


class FailingClient(FakeClient):
    """A client whose structured calls fail with an LLMError that is not a bad answer."""

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Always fail, as if the API were down."""
        raise LLMError("the API is down")


def test_llm_error_is_raised_not_flagged(workspace: Path) -> None:
    with pytest.raises(LLMError, match="the API is down"):
        walk(workspace, FailingClient())
