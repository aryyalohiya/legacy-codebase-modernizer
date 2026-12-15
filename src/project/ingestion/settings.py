"""The Ingestion limits, read from environment variables / `.env` like the core settings.

This is the "small settings class in your own folder" from CLAUDE.md.
"""

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from project.settings import SettingsError


class IngestionSettings(BaseSettings):
    """The Ingestion limits. Each field reads the environment variable of the same name."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    max_lines: int = Field(default=20_000, gt=0)  # Python lines allowed, counted after cleanup
    max_file_kb: int = Field(default=500, gt=0)  # a bigger single file is skipped
    max_download_mb: int = Field(default=500, gt=0)  # a clone growing past this is stopped
    max_unzipped_mb: int = Field(default=500, gt=0)  # a zip expanding past this is refused
    max_files: int = Field(default=20_000, gt=0)  # more files than this is refused
    clone_timeout_s: int = Field(default=120, gt=0)  # a clone taking longer is stopped
    gitleaks_path: str = "gitleaks"  # the program, or its full path if it is not on PATH


def load_ingestion_settings() -> IngestionSettings:
    """Read the limits, turning a validation error into a short SettingsError."""
    try:
        return IngestionSettings()
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in error.errors()
        ]
        raise SettingsError("Invalid settings: " + "; ".join(problems)) from error
