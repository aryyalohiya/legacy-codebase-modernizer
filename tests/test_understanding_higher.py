"""Tests for project.understanding.higher: folder and system summaries from file summaries."""

from pathlib import Path
from typing import Any

import pytest

from project.llm.client import LLMError, M, Size
from project.llm.fake import FakeClient
from project.understanding.cache import SummaryCache
from project.understanding.higher import HigherResult, folder_of, summarize_higher
from project.understanding.models import FileSummary

FILES = {
    "app/__init__.py": FileSummary(purpose="Sets up the app package."),
    "app/billing/invoice.py": FileSummary(purpose="Creates invoices."),
    "app/billing/refund.py": FileSummary(purpose="Pays refunds."),
    "main.py": FileSummary(purpose="Starts the application."),
}
FOLDER_PURPOSES = [
    "folder summary: (top folder)",
    "folder summary: app",
    "folder summary: app/billing",
]
BROKEN: dict[str, Any] = {"responsibilities": []}  # no purpose, so not a valid answer


def folder(name: str) -> dict[str, Any]:
    """A valid PackageSummary answer."""
    return {"purpose": f"Folder {name}.", "responsibilities": [f"{name} work"]}


SYSTEM: dict[str, Any] = {
    "purpose": "Bills customers.",
    "main_parts": ["billing"],
    "data_flow": "main calls billing.",
}


def good_answers() -> list[str | dict[str, Any]]:
    """One good answer per folder, in sorted order, then the system answer."""
    return [folder("top"), folder("app"), folder("billing"), SYSTEM]


def run(tmp_path: Path, client: Any, files: dict[str, FileSummary] | None = None) -> HigherResult:
    """Run summarize_higher with a cache in tmp_path."""
    return summarize_higher(
        files=FILES if files is None else files,
        language="python",
        language_version="2.7",
        client=client,
        cache=SummaryCache(tmp_path / "cache"),
        model="model-x",
    )


def test_folder_of() -> None:
    assert folder_of("main.py") == ""
    assert folder_of("app/billing/refund.py") == "app/billing"


def test_folders_then_system_all_large(tmp_path: Path) -> None:
    client = FakeClient(good_answers())
    run(tmp_path, client)
    assert [call.purpose for call in client.calls] == [*FOLDER_PURPOSES, "system summary"]
    assert all(call.size == "large" for call in client.calls)
    billing = client.calls[2].prompt
    assert "Creates invoices." in billing and "Pays refunds." in billing
    assert "Starts the application." not in billing
    assert "def " not in billing and "import " not in billing


def test_system_prompt_holds_the_folder_summaries(tmp_path: Path) -> None:
    client = FakeClient(good_answers())
    run(tmp_path, client)
    prompt = client.calls[3].prompt
    for name in ["top", "app", "billing"]:
        assert f"Folder {name}." in prompt
    assert '"(top folder)"' in prompt
    assert "Creates invoices." not in prompt


def test_results(tmp_path: Path) -> None:
    result = run(tmp_path, FakeClient(good_answers()))
    assert list(result.packages) == ["", "app", "app/billing"]
    assert result.packages["app/billing"].purpose == "Folder billing."
    assert result.system is not None and result.system.purpose == "Bills customers."
    assert result.flagged == []
    assert (result.calls, result.cache_hits) == (4, 0)


def test_bad_folder_is_flagged_and_the_rest_go_on(tmp_path: Path) -> None:
    client = FakeClient([folder("top"), folder("app"), BROKEN, BROKEN, SYSTEM])
    result = run(tmp_path, client)
    assert "Your previous answer was invalid" in client.calls[3].prompt
    assert [file.path for file in result.flagged] == ["app/billing/"]
    assert result.flagged[0].reason.startswith("could not summarize folder: ")
    assert list(result.packages) == ["", "app"]
    assert result.system is not None
    system_prompt = client.calls[4].prompt
    assert "Folder app." in system_prompt and "app/billing" not in system_prompt


def test_two_bad_system_answers(tmp_path: Path) -> None:
    client = FakeClient([folder("top"), folder("app"), folder("billing"), BROKEN, BROKEN])
    result = run(tmp_path, client)
    assert result.system is None
    assert [file.path for file in result.flagged] == ["(system)"]
    assert result.flagged[0].reason.startswith("could not summarize the system: ")
    assert len(result.packages) == 3


def test_no_file_summaries(tmp_path: Path) -> None:
    client = FakeClient()
    result = run(tmp_path, client, files={})
    assert client.calls == []
    assert result.packages == {}
    assert result.system is None
    assert result.flagged == []


def test_second_run_uses_the_cache(tmp_path: Path) -> None:
    first = run(tmp_path, FakeClient(good_answers()))
    client = FakeClient()
    second = run(tmp_path, client)
    assert client.calls == []
    assert second.packages == first.packages
    assert second.system == first.system
    assert (second.calls, second.cache_hits) == (0, 4)


def test_changed_file_redoes_its_folder_and_the_system(tmp_path: Path) -> None:
    run(tmp_path, FakeClient(good_answers()))
    changed = {**FILES, "app/billing/refund.py": FileSummary(purpose="Pays partial refunds.")}
    client = FakeClient([folder("new billing"), SYSTEM])
    result = run(tmp_path, client, files=changed)
    assert [call.purpose for call in client.calls] == [
        "folder summary: app/billing",
        "system summary",
    ]
    assert result.packages["app/billing"].purpose == "Folder new billing."
    assert (result.calls, result.cache_hits) == (2, 2)


class FailingClient(FakeClient):
    """A client whose structured calls fail with an LLMError that is not a bad answer."""

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Always fail, as if the API were down."""
        raise LLMError("the API is down")


def test_llm_error_is_raised(tmp_path: Path) -> None:
    with pytest.raises(LLMError, match="the API is down"):
        run(tmp_path, FailingClient())
