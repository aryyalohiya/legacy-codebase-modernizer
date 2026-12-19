"""The shape of every summary, and the Understanding agent's input and output.

The Field descriptions of the answer shapes are sent to Claude as part of the answer schema, so
they are written as instructions.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from project.agents.base import Artifact

# --- The answer shapes: what Claude fills in -------------------------------------------------


class FunctionSummary(BaseModel):
    """What one public function or method does."""

    name: str = Field(
        description="The name as written in the code; for a method write Class.method."
    )
    does: str = Field(description="What it does, in one short line.")
    side_effects: list[str] = Field(
        default=[],
        description="Anything it changes outside itself, such as files, databases or network "
        "calls; leave empty if none.",
    )


class FileSummary(BaseModel):
    """What one file does, written before it is rewritten."""

    purpose: str = Field(description="What the file is for, in one or two sentences.")
    inputs: list[str] = Field(
        default=[],
        description="The data it reads: arguments, files, environment variables, requests.",
    )
    outputs: list[str] = Field(default=[], description="What it returns, writes or sends.")
    side_effects: list[str] = Field(
        default=[],
        description="Anything it changes outside itself: databases, files, emails, network calls.",
    )
    business_rules: list[str] = Field(
        default=[],
        description="The most important thing to capture: every decision the business relies "
        "on, often buried in if statements, each written as a plain rule, e.g. "
        '"Orders over 100 ship free".',
    )
    external_dependencies: list[str] = Field(
        default=[], description="The outside libraries or services it uses."
    )
    functions: list[FunctionSummary] = Field(
        default=[], description="Its public functions and methods, one entry each."
    )
    notes: list[str] = Field(
        default=[], description="Anything important that does not fit the other fields."
    )


class UnitFile(BaseModel):
    """The summary of one file in a unit."""

    path: str = Field(description="The file's path, exactly as given in the prompt.")
    summary: FileSummary = Field(description="The summary of this file.")


class UnitAnswer(BaseModel):
    """The answer for one unit of the order: one file, or files that import each other."""

    files: list[UnitFile] = Field(
        description="One entry for every file in this unit, and no other files."
    )


class PackageSummary(BaseModel):
    """What one folder of the code is for."""

    purpose: str = Field(description="What the folder is for, in one or two sentences.")
    responsibilities: list[str] = Field(
        default=[], description="The jobs this folder's files do, one short item each."
    )


class SystemSummary(BaseModel):
    """What the whole application does."""

    purpose: str = Field(description="What the application does, in one or two sentences.")
    main_parts: list[str] = Field(
        default=[], description="Its main parts, each with what it does, one short item each."
    )
    data_flow: str = Field(description="How data moves between the main parts, in a few sentences.")


# --- The output: summaries.json --------------------------------------------------------------


class FlaggedFile(BaseModel):
    """A file that could not be summarized, and why."""

    path: str
    reason: str


class Summaries(Artifact):
    """Every summary of the code, saved as summaries.json."""

    system: SystemSummary | None = None
    packages: dict[str, PackageSummary] = {}  # by folder path, "" for the top folder
    files: dict[str, FileSummary] = {}  # by file path
    flagged: list[FlaggedFile] = []


class UnderstandingOutput(BaseModel):
    """What the Understanding agent returns: one field per file it writes."""

    summaries: Summaries


# --- The input: only the parts of other agents' files that Understanding needs -----------------
# Defined here because agents never import another agent's models.


class ManifestFileView(BaseModel):
    """The part of one manifest.json file entry that Understanding needs."""

    model_config = ConfigDict(extra="ignore")

    path: str
    language: str
    sha256: str
    is_test: bool


class ManifestView(BaseModel):
    """The part of manifest.json that Understanding needs."""

    model_config = ConfigDict(extra="ignore")

    language: str
    language_version: str
    files: list[ManifestFileView] = []


class SymbolsView(BaseModel):
    """symbols.json as plain data: only shown to Claude, so its inner shape is not modelled."""

    model_config = ConfigDict(extra="ignore")

    files: dict[str, dict[str, Any]] = {}  # by path


class GraphView(BaseModel):
    """The part of graph.json that Understanding needs: the order and the edges."""

    model_config = ConfigDict(extra="ignore")

    order: list[list[str]] = []  # units in bottom-up order
    edges: list[dict[str, str]] = []  # {"source": ..., "target": ...}


class UnderstandingInput(BaseModel):
    """What the Understanding agent reads: manifest.json, symbols.json and graph.json."""

    model_config = ConfigDict(extra="forbid")

    manifest: ManifestView
    symbols: SymbolsView
    graph: GraphView
