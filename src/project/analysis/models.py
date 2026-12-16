"""The shapes of symbols.json, graph.json and smells.json, and the Analysis agent's input."""

from pydantic import BaseModel, ConfigDict

from project.agents.base import Artifact
from project.languages.models import FileSymbols, Smell


class Symbols(Artifact):
    """What each file imports and defines, saved as symbols.json."""

    files: dict[str, FileSymbols] = {}  # by path


class Edge(BaseModel):
    """One dependency: source imports target, so depends on it."""

    source: str
    target: str


class Graph(Artifact):
    """Which files depend on which, and the order to process them in, saved as graph.json."""

    nodes: list[str] = []  # project Python files, sorted
    edges: list[Edge] = []  # sorted
    external_imports: dict[str, list[str]] = {}  # file -> modules outside the project, sorted
    cycles: list[list[str]] = []  # groups of 2+ files that import each other
    order: list[list[str]] = []  # units in bottom-up order; each inner list sorted


class Smells(Artifact):
    """All the problems found in the code, saved as smells.json."""

    smells: list[Smell] = []  # sorted by path, line, kind


class ManifestEntry(BaseModel):
    """The part of one manifest.json file entry that Analysis needs."""

    model_config = ConfigDict(extra="ignore")

    path: str
    language: str
    is_test: bool


class ManifestView(BaseModel):
    """The part of manifest.json that Analysis needs; its other fields are dropped.

    Defined here because agents never import another agent's models.
    """

    model_config = ConfigDict(extra="ignore")

    language: str
    language_version: str
    files: list[ManifestEntry] = []


class AnalysisInput(BaseModel):
    """What the Analysis agent reads: manifest.json."""

    model_config = ConfigDict(extra="forbid")

    manifest: ManifestView


class AnalysisOutput(BaseModel):
    """What the Analysis agent returns: one field per file it writes."""

    symbols: Symbols
    graph: Graph
    smells: Smells
