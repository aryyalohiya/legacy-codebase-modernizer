"""The smell limits, read from environment variables / `.env`. Phase 7 uses the same limits."""

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from project.settings import SettingsError


class AnalysisSettings(BaseSettings):
    """The smell limits. Each field reads the environment variable of the same name."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    max_complexity: int = Field(default=10, gt=0)  # cyclomatic complexity above this is complex
    max_function_lines: int = Field(default=50, gt=0)  # a function longer than this is long
    max_nesting: int = Field(default=4, gt=0)  # blocks nested deeper than this are too deep
    max_class_methods: int = Field(default=20, gt=0)  # more methods than this is a god class
    max_class_lines: int = Field(default=500, gt=0)  # a class longer than this is a god class
    min_duplicate_lines: int = Field(default=6, gt=0)  # identical runs of at least this many lines


def load_analysis_settings() -> AnalysisSettings:
    """Read the limits, turning a validation error into a short SettingsError."""
    try:
        return AnalysisSettings()
    except ValidationError as error:
        problems = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in error.errors()
        ]
        raise SettingsError("Invalid settings: " + "; ".join(problems)) from error
