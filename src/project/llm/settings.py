"""The Claude client's settings, read from environment variables / `.env`."""

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from project.settings import SettingsError


class LLMSettings(BaseSettings):
    """Model names, prices and call limits. Each field reads the env variable of the same name."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # From ANTHROPIC_API_KEY; only needed when a real call is made.
    anthropic_api_key: SecretStr | None = None
    # High-volume jobs: file summaries, the function map, fix rounds 1-3.
    model_small: str = "claude-haiku-5-5"
    # Hard reasoning: folder and system summaries, the blueprint, first write of each file,
    # the last fix round, the README.
    model_large: str = "claude-sonnet-5-5"
    # Prices in US dollars per million tokens. Check
    # https://platform.claude.com/docs/en/models/overview and update in .env if they change.
    price_small_input: float = Field(default=0.10, ge=0)
    price_small_output: float = Field(default=0.50, ge=0)
    price_large_input: float = Field(default=2.0, ge=0)
    price_large_output: float = Field(default=10.0, ge=0)
    # The SDK retries busy or rate-limited calls, waiting longer each time.
    max_retries: int = Field(default=4, ge=0)
    timeout_s: float = Field(default=120, gt=0)
    max_tokens: int = Field(default=4096, gt=0)  # the longest answer allowed per call


def load_llm_settings() -> LLMSettings:
    """Read the settings, turning a validation error into a short SettingsError."""
    try:
        return LLMSettings()
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in error.errors()
        ]
        raise SettingsError("Invalid settings: " + "; ".join(problems)) from error
