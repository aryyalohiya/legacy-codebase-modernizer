"""Tests for project.understanding.cache."""

from pathlib import Path

from project.understanding.cache import SummaryCache, summary_hash, unit_key
from project.understanding.models import FileSummary, UnitAnswer, UnitFile

FILES = [("a.py", "aaa"), ("b.py", "bbb")]
DEPS = [("utils.py", summary_hash(FileSummary(purpose="Helpers.")))]


def test_unit_key_ignores_order() -> None:
    first = unit_key(FILES, DEPS, "file_summary@v1", "model-x")
    second = unit_key(list(reversed(FILES)), list(reversed(DEPS)), "file_summary@v1", "model-x")
    assert first == second


def test_unit_key_changes_with_every_input() -> None:
    base = unit_key(FILES, DEPS, "file_summary@v1", "model-x")
    other_deps = [("utils.py", summary_hash(FileSummary(purpose="Other helpers.")))]
    assert unit_key([("a.py", "changed"), ("b.py", "bbb")], DEPS, "file_summary@v1", "model-x") != (
        base
    )
    assert unit_key(FILES, other_deps, "file_summary@v1", "model-x") != base
    assert unit_key(FILES, DEPS, "file_summary@v2", "model-x") != base
    assert unit_key(FILES, DEPS, "file_summary@v1", "model-y") != base


def test_put_then_get(tmp_path: Path) -> None:
    cache = SummaryCache(tmp_path / "understanding")
    answer = UnitAnswer(files=[UnitFile(path="a.py", summary=FileSummary(purpose="Does a."))])
    cache.put("k1", answer)
    assert cache.get("k1") == answer


def test_missing_or_damaged_entry_gives_none(tmp_path: Path) -> None:
    cache = SummaryCache(tmp_path)
    assert cache.get("nothing") is None
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    assert cache.get("broken") is None
