"""Tests for project.ingestion.limits."""

import pytest

from project.ingestion.errors import TooLarge
from project.ingestion.limits import check_line_limit, count_lines
from project.ingestion.settings import IngestionSettings


@pytest.mark.parametrize(("text", "expected"), [("", 0), ("a", 1), ("a\nb\n", 2), ("a\r\nb", 2)])
def test_count_lines(text: str, expected: int) -> None:
    assert count_lines(text) == expected


def test_line_limit() -> None:
    limits = IngestionSettings(max_lines=10)
    check_line_limit(10, limits)
    with pytest.raises(TooLarge, match="^11 Python lines, limit 10$"):
        check_line_limit(11, limits)
