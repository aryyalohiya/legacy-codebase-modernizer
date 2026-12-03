"""Dummy agent for Phase 1: counts the files in the source folder (0 if not a local folder)."""

from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from project.agents.base import Agent, Artifact, RunContext
from project.agents.registry import register_agent


class CountInput(BaseModel):
    """The input of DummyCount: nothing."""

    # reads no files, so any field is a mistake
    model_config = ConfigDict(extra="forbid")


class FileCount(Artifact):
    """count.json: how many files the source folder holds."""

    folder: str
    files: int


class CountOutput(BaseModel):
    """The output of DummyCount."""

    count: FileCount


@register_agent
class DummyCount(Agent):
    """Counts the files under the source folder."""

    name: ClassVar[str] = "dummy_count"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"count": "count.json"}
    input_model: ClassVar[type[BaseModel]] = CountInput
    output_model: ClassVar[type[BaseModel]] = CountOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        folder = Path(ctx.source)
        files = sum(1 for path in folder.rglob("*") if path.is_file()) if folder.is_dir() else 0
        return CountOutput(count=FileCount(folder=ctx.source, files=files))
