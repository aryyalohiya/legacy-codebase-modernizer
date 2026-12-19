"""A fake Claude client for tests: the same methods, answers given in advance, no network."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from project.llm.client import M, Size, Usage, fire_usage, validate_answer


@dataclass(frozen=True)
class FakeCall:
    """One call made to the FakeClient."""

    method: str  # "ask" or "ask_structured"
    prompt: str
    size: Size
    purpose: str
    schema: str | None  # the schema's class name for ask_structured, else None


class FakeClient:
    """Gives back the answers it was given, in order, and records every call."""

    def __init__(
        self,
        answers: list[str | dict[str, Any]] | None = None,
        fire: Callable[..., None] | None = None,
    ) -> None:
        """answers are used in order; fire, if given, gets the same events as ClaudeClient."""
        self.answers = list(answers or [])
        self.fire = fire
        self.calls: list[FakeCall] = []

    def _next(self, call: FakeCall) -> str | dict[str, Any]:
        """Record the call, fire the events with 0 tokens, and take the next answer."""
        self.calls.append(call)
        if not self.answers:
            raise AssertionError("FakeClient ran out of answers")
        if self.fire is not None:
            usage = Usage(model=f"fake-{call.size}", input_tokens=0, output_tokens=0, cost_usd=0.0)
            fire_usage(self.fire, usage, call.size, call.purpose)
        return self.answers.pop(0)

    def ask(self, prompt: str, *, size: Size, purpose: str, system: str | None = None) -> str:
        """Return the next answer, which must be a str."""
        answer = self._next(FakeCall("ask", prompt, size, purpose, None))
        assert isinstance(answer, str), "FakeClient.ask needs a str answer"
        return answer

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Return the next answer, a dict, validated as the schema."""
        answer = self._next(FakeCall("ask_structured", prompt, size, purpose, schema.__name__))
        assert isinstance(answer, dict), "FakeClient.ask_structured needs a dict answer"
        return validate_answer(answer, schema)
