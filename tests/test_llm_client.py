"""Tests for project.llm.client, with a stub in place of the Anthropic SDK (no network)."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import anthropic
import httpx2
import pytest
from pydantic import BaseModel, SecretStr

from project.agents.base import Agent, RunContext
from project.llm.client import ClaudeClient, LLMError, StructuredAnswerError
from project.llm.settings import LLMSettings
from project.orchestrator.run_folder import load_json
from project.plugins.local_storage import LocalStorage
from tests.helpers import Empty, Note, NoteOutput, make_orchestrator
from tests.test_llm_settings import SETTING_NAMES

PROMPT = "Summarise this secret prompt text"
FAKE_KEY = "sk-test-not-a-real-key"


class Summary(BaseModel):
    """A small structured answer."""

    title: str
    lines: int


class StubMessages:
    """Stands in for api.messages: records each create() call and returns a set response."""

    def __init__(self, content: list[SimpleNamespace], error: Exception | None = None) -> None:
        self.content = content
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        usage = SimpleNamespace(input_tokens=1000, output_tokens=200)
        return SimpleNamespace(content=self.content, usage=usage)


class StubAPI:
    """Stands in for anthropic.Anthropic."""

    def __init__(self, content: list[SimpleNamespace], error: Exception | None = None) -> None:
        self.messages = StubMessages(content, error)


class EventList:
    """Collects fired events as (name, data) pairs."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, name: str, **data: Any) -> None:
        self.events.append((name, data))


def text_api(text: str = "hi") -> StubAPI:
    """A stub answering with one text block."""
    return StubAPI([SimpleNamespace(type="text", text=text)])


def tool_api(data: dict[str, Any]) -> StubAPI:
    """A stub answering with one tool_use block named answer."""
    return StubAPI([SimpleNamespace(type="tool_use", name="answer", input=data)])


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with no setting variables, so the real .env stays out."""
    monkeypatch.chdir(tmp_path)
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings() -> LLMSettings:
    """The default settings, with no key."""
    return LLMSettings()


def test_ask_small_uses_small_model(settings: LLMSettings) -> None:
    api = text_api()
    client = ClaudeClient(settings, EventList(), api=api)
    assert client.ask(PROMPT, size="small", purpose="test") == "hi"
    [call] = api.messages.calls
    assert call["model"] == "claude-haiku-5-5"
    assert call["max_tokens"] == 4096
    assert call["messages"] == [{"role": "user", "content": PROMPT}]
    assert "system" not in call and "tools" not in call


def test_ask_passes_system(settings: LLMSettings) -> None:
    api = text_api()
    ClaudeClient(settings, EventList(), api=api).ask(
        PROMPT, size="small", purpose="test", system="Be brief."
    )
    assert api.messages.calls[0]["system"] == "Be brief."


def test_ask_large_uses_large_model_and_prices(settings: LLMSettings) -> None:
    api = text_api()
    events = EventList()
    client = ClaudeClient(settings, events, api=api)
    client.ask(PROMPT, size="large", purpose="test")
    assert api.messages.calls[0]["model"] == "claude-sonnet-5-5"
    assert client.prices_for("large") == (2.0, 10.0)
    # 1000 / 1e6 * 2.0 + 200 / 1e6 * 10.0 = 0.002 + 0.002
    assert events.events[0][1]["cost_usd"] == pytest.approx(0.004)


def test_cost_on_small_model(settings: LLMSettings) -> None:
    events = EventList()
    ClaudeClient(settings, events, api=text_api()).ask(PROMPT, size="small", purpose="test")
    assert events.events[0][1]["cost_usd"] == pytest.approx(0.0002)


def test_events_per_call(settings: LLMSettings) -> None:
    events = EventList()
    ClaudeClient(settings, events, api=text_api("secret answer text")).ask(
        PROMPT, size="small", purpose="file_summary"
    )
    assert [name for name, _ in events.events] == ["llm_call", "metrics"]
    llm_call, metrics = events.events[0][1], events.events[1][1]
    assert llm_call == {
        "model": "claude-haiku-5-5",
        "size": "small",
        "purpose": "file_summary",
        "input_tokens": 1000,
        "output_tokens": 200,
        "cost_usd": pytest.approx(0.0002),
    }
    assert metrics == {
        "input_tokens": 1000,
        "output_tokens": 200,
        "cost_usd": pytest.approx(0.0002),
        "llm_calls": 1,
    }
    for _, data in events.events:
        assert PROMPT not in str(data)
        assert "secret answer text" not in str(data)


def test_ask_structured_returns_model(settings: LLMSettings) -> None:
    api = tool_api({"title": "Parser", "lines": 12})
    client = ClaudeClient(settings, EventList(), api=api)
    answer = client.ask_structured(PROMPT, Summary, size="small", purpose="test")
    assert answer == Summary(title="Parser", lines=12)
    call = api.messages.calls[0]
    assert call["tools"] == [
        {
            "name": "answer",
            "description": "Give your answer in this exact shape.",
            "input_schema": Summary.model_json_schema(),
        }
    ]
    assert call["tool_choice"] == {"type": "tool", "name": "answer"}


def test_ask_structured_bad_answer(settings: LLMSettings) -> None:
    events = EventList()
    client = ClaudeClient(settings, events, api=tool_api({"title": "Parser", "lines": "many"}))
    with pytest.raises(StructuredAnswerError) as info:
        client.ask_structured(PROMPT, Summary, size="small", purpose="test")
    assert "lines" in info.value.details
    assert [name for name, _ in events.events] == ["llm_call", "metrics"]


def test_ask_structured_without_tool_block(settings: LLMSettings) -> None:
    client = ClaudeClient(settings, EventList(), api=text_api())
    with pytest.raises(StructuredAnswerError):
        client.ask_structured(PROMPT, Summary, size="small", purpose="test")


def test_missing_key_raises_on_first_call(settings: LLMSettings) -> None:
    client = ClaudeClient(settings, EventList())  # creating it does not raise
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        client.ask(PROMPT, size="small", purpose="test")


def test_api_error_becomes_llm_error() -> None:
    settings = LLMSettings(anthropic_api_key=SecretStr(FAKE_KEY))
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.APIConnectionError(request=request)
    events = EventList()
    client = ClaudeClient(settings, events, api=StubAPI([], error=error))
    with pytest.raises(LLMError) as info:
        client.ask(PROMPT, size="small", purpose="test")
    assert str(info.value) == "Claude call failed (APIConnectionError)"
    assert info.value.__cause__ is error
    assert PROMPT not in str(info.value) and FAKE_KEY not in str(info.value)
    assert events.events == []


class TwoCallAgent(Agent):
    """Makes two Claude calls through a stub API."""

    name: ClassVar[str] = "two_calls"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "two_calls.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        settings = LLMSettings()
        client = ClaudeClient(settings, ctx.fire, api=text_api())
        first = client.ask("one", size="small", purpose="test")
        second = client.ask("two", size="small", purpose="test")
        return NoteOutput(note=Note(text=first + second))


def test_orchestrator_sums_metrics(storage: LocalStorage) -> None:
    agents: dict[str, type[Agent]] = {"two_calls": TwoCallAgent}
    state = make_orchestrator(storage, [{"agent": "two_calls"}], agents).start("src")
    metrics = load_json(storage, state.run_id, "run.json")["agents"]["two_calls"]["metrics"]
    assert metrics["input_tokens"] == 2000
    assert metrics["output_tokens"] == 400
    assert metrics["llm_calls"] == 2
    assert metrics["cost_usd"] == pytest.approx(0.0004)
