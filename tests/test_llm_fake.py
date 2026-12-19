"""Tests for project.llm.fake.FakeClient."""

from typing import Any

import pytest
from pydantic import BaseModel

from project.llm.client import StructuredAnswerError
from project.llm.fake import FakeCall, FakeClient


class Summary(BaseModel):
    """A small structured answer."""

    title: str
    lines: int


def test_answers_come_back_in_order() -> None:
    client = FakeClient(["first", {"title": "Parser", "lines": 3}, "third"])
    assert client.ask("a", size="small", purpose="p") == "first"
    summary = client.ask_structured("b", Summary, size="large", purpose="q")
    assert summary == Summary(title="Parser", lines=3)
    assert client.ask("c", size="small", purpose="p") == "third"


def test_calls_are_recorded() -> None:
    client = FakeClient(["x", {"title": "T", "lines": 1}])
    client.ask("a", size="small", purpose="p")
    client.ask_structured("b", Summary, size="large", purpose="q")
    assert client.calls == [
        FakeCall("ask", "a", "small", "p", None),
        FakeCall("ask_structured", "b", "large", "q", "Summary"),
    ]


def test_bad_dict_raises_structured_answer_error() -> None:
    client = FakeClient([{"title": "T"}])
    with pytest.raises(StructuredAnswerError) as info:
        client.ask_structured("b", Summary, size="small", purpose="q")
    assert "lines" in info.value.details


def test_running_out_raises() -> None:
    client = FakeClient()
    with pytest.raises(AssertionError, match="FakeClient ran out of answers"):
        client.ask("a", size="small", purpose="p")


def test_events_fired_when_fire_given() -> None:
    events: list[tuple[str, dict[str, Any]]] = []

    def fire(name: str, **data: Any) -> None:
        events.append((name, data))

    FakeClient(["x"], fire=fire).ask("a", size="small", purpose="p")
    assert [name for name, _ in events] == ["llm_call", "metrics"]
    assert events[0][1]["purpose"] == "p" and events[0][1]["cost_usd"] == 0.0
    assert events[1][1] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "llm_calls": 1}
