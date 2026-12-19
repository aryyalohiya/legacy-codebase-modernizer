"""The Understanding agent's settings, read from environment variables / `.env`."""

from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from project.settings import SettingsError


class UnderstandingSettings(BaseSettings):
    """Where saved answers live. Each field reads the environment variable of the same name."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Next to the runs folder, shared by every run; already in .gitignore.
    cache_dir: Path = Path("./cache")


def load_understanding_settings() -> UnderstandingSettings:
    """Read the settings, turning a validation error into a short SettingsError."""
    try:
        return UnderstandingSettings()
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in error.errors()
        ]
        raise SettingsError("Invalid settings: " + "; ".join(problems)) from error
