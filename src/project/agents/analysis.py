"""The Analysis agent: maps the legacy code with ordinary tools (no LLM).

It writes what each file defines (symbols.json), which files depend on which and the bottom-up
order (graph.json), and the problems in the code (smells.json). The language-specific work is done
by the analyzer registered for the manifest's language; this agent works the same for any language.
"""

from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel

from project.agents.base import Agent, RunContext
from project.agents.registry import register_agent
from project.analysis.capabilities import ReportsExternalImports
from project.analysis.graph import build_graph
from project.analysis.models import AnalysisInput, AnalysisOutput, Graph, Smells, Symbols
from project.discovery import import_submodules
from project.languages.interfaces import LanguageAnalyzer
from project.languages.models import FileSymbols, Smell
from project.languages.registry import get_analyzer


class AnalysisError(Exception):
    """A file listed in the manifest is missing from the workspace."""


@register_agent
class AnalysisAgent(Agent):
    """Lists the symbols, dependencies and smells of the code in the workspace."""

    name: ClassVar[str] = "analysis"
    reads: ClassVar[list[str]] = ["manifest.json"]
    writes: ClassVar[dict[str, str]] = {
        "symbols": "symbols.json",
        "graph": "graph.json",
        "smells": "smells.json",
    }
    input_model: ClassVar[type[BaseModel]] = AnalysisInput
    output_model: ClassVar[type[BaseModel]] = AnalysisOutput

    def run(self, input: BaseModel, ctx: RunContext) -> AnalysisOutput:
        """Analyse every workspace file that is in the manifest's language."""
        assert isinstance(input, AnalysisInput)
        manifest = input.manifest
        import_submodules("project.languages")  # each language registers its analyzer
        analyzer = get_analyzer(manifest.language)
        workspace = ctx.storage.local_path(f"{ctx.run_id}/workspace")

        paths = sorted(file.path for file in manifest.files if file.language == manifest.language)
        for path in paths:
            if not (workspace / path).is_file():
                raise AnalysisError(f"{path} is in manifest.json but not in the workspace")

        return AnalysisOutput(
            symbols=Symbols(files={path: _symbols(analyzer, workspace, path) for path in paths}),
            graph=_graph(analyzer, workspace, paths),
            smells=Smells(smells=_smells(analyzer, workspace, paths)),
        )


def _symbols(analyzer: LanguageAnalyzer, workspace: Path, path: str) -> FileSymbols:
    """Return what one file imports and defines, under its workspace-relative path."""
    return analyzer.extract_symbols(workspace / path).model_copy(update={"path": path})


def _graph(analyzer: LanguageAnalyzer, workspace: Path, paths: list[str]) -> Graph:
    """Build the dependency graph from the imports of every file."""
    dependencies: dict[str, list[str]] = {}
    external: dict[str, list[str]] = {}
    for path in paths:
        file = workspace / path
        targets = analyzer.resolve_imports(file, workspace)
        dependencies[path] = sorted(target.relative_to(workspace).as_posix() for target in targets)
        if isinstance(analyzer, ReportsExternalImports):  # an optional extra
            external[path] = analyzer.external_imports(file, workspace)
    return build_graph(dependencies, external)


def _smells(analyzer: LanguageAnalyzer, workspace: Path, paths: list[str]) -> list[Smell]:
    """Return the smells of all files, with workspace-relative paths, sorted."""
    prefix = f"{workspace.as_posix()}/"
    smells = [
        smell.model_copy(
            update={
                "path": smell.path.removeprefix(prefix),
                # A duplicate-code message names another file
                "message": smell.message.replace(prefix, ""),
            }
        )
        for smell in analyzer.find_smells([workspace / path for path in paths])
    ]
    return sorted(smells, key=lambda smell: (smell.path, smell.line or 0, smell.kind))
