"""The shared Claude client: every agent talks to Claude through this, never the API directly.

It picks the model, counts tokens and cost, and fires the events (CLAUDE.md rule 7).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from project.llm.settings import LLMSettings

Size = Literal["small", "large"]
M = TypeVar("M", bound=BaseModel)

ANSWER_TOOL = "answer"  # the name of the tool Claude must use for a structured answer


class LLMError(Exception):
    """The API key is missing, or a call failed after the SDK's retries."""


class StructuredAnswerError(LLMError):
    """Claude's structured answer did not match the schema."""

    def __init__(self, message: str, details: str) -> None:
        """Keep the validation errors in .details, so the caller can ask again with them."""
        super().__init__(message)
        self.details = details


@dataclass(frozen=True)
class Usage:
    """The tokens and cost of one call."""

    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class LLMClient(Protocol):
    """What agents use to talk to Claude, so tests can pass a FakeClient instead."""

    def ask(self, prompt: str, *, size: Size, purpose: str, system: str | None = None) -> str:
        """Ask Claude and return its text answer."""
        ...

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Ask Claude and return its answer validated as the schema."""
        ...


def fire_usage(fire: Callable[..., None], usage: Usage, size: Size, purpose: str) -> None:
    """Fire the llm_call and metrics events for one call. No prompt or answer text goes in."""
    fire(
        "llm_call",
        model=usage.model,
        size=size,
        purpose=purpose,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=usage.cost_usd,
    )
    fire(
        "metrics",
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=usage.cost_usd,
        llm_calls=1,
    )


def validate_answer[T: BaseModel](data: Any, schema: type[T]) -> T:
    """Validate a structured answer, turning a ValidationError into a StructuredAnswerError."""
    try:
        return schema.model_validate(data)
    except ValidationError as error:
        raise StructuredAnswerError(
            f"Claude's answer did not match {schema.__name__}", details=str(error)
        ) from error


class ClaudeClient:
    """The real client: calls the Anthropic API through the SDK."""

    def __init__(
        self, settings: LLMSettings, fire: Callable[..., None], api: Any | None = None
    ) -> None:
        """fire is the agent's ctx.fire; api lets tests pass a stub in place of the SDK."""
        self.settings = settings
        self.fire = fire
        self.api = api  # created on the first call when None

    def model_for(self, size: Size) -> str:
        """The model name for this size."""
        return self.settings.model_small if size == "small" else self.settings.model_large

    def prices_for(self, size: Size) -> tuple[float, float]:
        """The (input, output) prices per million tokens for this size."""
        s = self.settings
        if size == "small":
            return s.price_small_input, s.price_small_output
        return s.price_large_input, s.price_large_output

    def _api(self) -> Any:
        """The SDK client, created on first use; a missing key raises LLMError."""
        if self.api is None:
            key = self.settings.anthropic_api_key
            if key is None or not key.get_secret_value():
                raise LLMError("ANTHROPIC_API_KEY is not set (put it in .env)")
            self.api = anthropic.Anthropic(
                api_key=key.get_secret_value(),
                max_retries=self.settings.max_retries,
                timeout=self.settings.timeout_s,
            )
        return self.api

    def _call(self, prompt: str, size: Size, purpose: str, system: str | None, **extra: Any) -> Any:
        """Make one messages.create call, fire the events, and return the response."""
        api = self._api()
        kwargs: dict[str, Any] = {
            "model": self.model_for(size),
            "max_tokens": self.settings.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
            **extra,
        }
        if system is not None:
            kwargs["system"] = system
        try:
            response = api.messages.create(**kwargs)
        except anthropic.APIError as error:
            raise LLMError(f"Claude call failed ({type(error).__name__})") from error
        price_in, price_out = self.prices_for(size)
        tokens_in = response.usage.input_tokens
        tokens_out = response.usage.output_tokens
        usage = Usage(
            model=kwargs["model"],
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost_usd=tokens_in / 1e6 * price_in + tokens_out / 1e6 * price_out,
        )
        fire_usage(self.fire, usage, size, purpose)
        return response

    def ask(self, prompt: str, *, size: Size, purpose: str, system: str | None = None) -> str:
        """Ask Claude and return the text of all text blocks joined."""
        response = self._call(prompt, size, purpose, system)
        return "".join(block.text for block in response.content if block.type == "text")

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Make Claude answer through the "answer" tool, and validate its input as the schema."""
        tool = {
            "name": ANSWER_TOOL,
            "description": "Give your answer in this exact shape.",
            "input_schema": schema.model_json_schema(),
        }
        response = self._call(
            prompt,
            size,
            purpose,
            system,
            tools=[tool],
            tool_choice={"type": "tool", "name": ANSWER_TOOL},
        )
        for block in response.content:
            if block.type == "tool_use" and block.name == ANSWER_TOOL:
                return validate_answer(block.input, schema)
        raise StructuredAnswerError(
            f"Claude gave no {ANSWER_TOOL!r} tool answer", details="no tool_use block named answer"
        )
