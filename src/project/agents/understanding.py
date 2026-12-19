"""The Understanding agent: writes plain-English summaries of the legacy code, bottom-up.

First every file with the small model, then every folder and the whole system with the large
model, from the code in the workspace and what Analysis found. It never changes code.
"""

from collections.abc import Callable
from typing import ClassVar

from pydantic import BaseModel

from project.agents.base import Agent, RunContext
from project.agents.registry import register_agent
from project.llm.client import ClaudeClient, LLMClient
from project.llm.settings import LLMSettings, load_llm_settings
from project.understanding.cache import SummaryCache
from project.understanding.files import summarize_files
from project.understanding.higher import summarize_higher
from project.understanding.models import Summaries, UnderstandingInput, UnderstandingOutput
from project.understanding.settings import load_understanding_settings


def make_client(settings: LLMSettings, fire: Callable[..., None]) -> LLMClient:
    """Return the Claude client to use. Tests replace this function to use a FakeClient."""
    return ClaudeClient(settings, fire)


class UnderstandingError(Exception):
    """A file in graph.json's order is missing from the workspace."""


@register_agent
class UnderstandingAgent(Agent):
    """Summarizes every file, every folder and the whole system."""

    name: ClassVar[str] = "understanding"
    reads: ClassVar[list[str]] = ["manifest.json", "symbols.json", "graph.json"]
    writes: ClassVar[dict[str, str]] = {"summaries": "summaries.json"}
    input_model: ClassVar[type[BaseModel]] = UnderstandingInput
    output_model: ClassVar[type[BaseModel]] = UnderstandingOutput

    def run(self, input: BaseModel, ctx: RunContext) -> UnderstandingOutput:
        """Summarize the files, then the folders and the system; save nothing but the output."""
        assert isinstance(input, UnderstandingInput)
        workspace = ctx.storage.local_path(f"{ctx.run_id}/workspace")
        for unit in input.graph.order:  # checked before any call is made
            for path in unit:
                if not (workspace / path).is_file():
                    raise UnderstandingError(f"{path} is in graph.json but not in the workspace")

        llm = load_llm_settings()
        client = make_client(llm, ctx.fire)
        cache = SummaryCache(load_understanding_settings().cache_dir / "understanding")

        files = summarize_files(
            manifest=input.manifest,
            symbols=input.symbols,
            graph=input.graph,
            workspace=workspace,
            client=client,
            cache=cache,
            model=llm.model_small,
        )
        higher = summarize_higher(
            files=files.summaries,
            language=input.manifest.language,
            language_version=input.manifest.language_version,
            client=client,
            cache=cache,
            model=llm.model_large,
        )

        # The client already fires llm_calls=1, cost and tokens on every call (files.calls +
        # higher.calls in all), so firing llm_calls here too would count each call twice.
        ctx.fire("metrics", cache_hits=files.cache_hits + higher.cache_hits)
        return UnderstandingOutput(
            summaries=Summaries(
                system=higher.system,
                packages=higher.packages,
                files=files.summaries,
                flagged=sorted(files.flagged + higher.flagged, key=lambda file: file.path),
            )
        )
