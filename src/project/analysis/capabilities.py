"""Optional extras an analyzer may offer beyond the frozen LanguageAnalyzer interface."""

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable  # so the agent can ask isinstance(analyzer, ReportsExternalImports)
class ReportsExternalImports(Protocol):
    """An analyzer that can also list the outside modules a file imports."""

    def external_imports(self, file: Path, repo: Path) -> list[str]:
        """Return the modules from outside the project that a file imports."""
        ...
