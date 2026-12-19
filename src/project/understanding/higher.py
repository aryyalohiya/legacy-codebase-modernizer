"""Folder and system summaries, written by the large model from the file summaries.

They are made only from summaries, never from code, so these prompts stay small too: each folder
from the summaries of the files directly inside it, and the system from the folder summaries.
"""

import json
from dataclasses import dataclass
from pathlib import PurePosixPath

from pydantic import BaseModel

from project.llm.client import LLMClient, Size, StructuredAnswerError
from project.understanding.cache import SummaryCache, model_key, summary_hash
from project.understanding.files import MAX_REASON_DETAILS
from project.understanding.models import FileSummary, FlaggedFile, PackageSummary, SystemSummary
from project.understanding.templates import load_template, render

TOP_FOLDER = "(top folder)"  # how the top folder ("") is shown to Claude


def folder_of(path: str) -> str:
    """The file's folder with forward slashes, "" for the top folder."""
    folder = str(PurePosixPath(path.replace("\\", "/")).parent)
    return "" if folder == "." else folder


@dataclass
class HigherResult:
    """The folder and system summaries, what failed, and how much Claude was used."""

    packages: dict[str, PackageSummary]  # by folder, sorted; "" for the top folder
    system: SystemSummary | None  # None if there were no folder summaries or it failed
    flagged: list[FlaggedFile]  # sorted by path
    calls: int  # Claude calls made
    cache_hits: int  # summaries answered from the cache


class CountingClient:
    """Passes every call on to another client and counts them."""

    def __init__(self, client: LLMClient) -> None:
        """client is the one that really answers."""
        self.client = client
        self.calls = 0

    def ask(self, prompt: str, *, size: Size, purpose: str, system: str | None = None) -> str:
        """Count the call and pass it on."""
        self.calls += 1
        return self.client.ask(prompt, size=size, purpose=purpose, system=system)

    def ask_structured[M: BaseModel](
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Count the call and pass it on."""
        self.calls += 1
        return self.client.ask_structured(prompt, schema, size=size, purpose=purpose, system=system)


def ask_once_more[M: BaseModel](
    client: LLMClient, prompt: str, schema: type[M], purpose: str
) -> M | str:
    """Ask the large model; a bad answer gets one more try, told what was wrong.

    Returns the answer, or the details of the last bad answer. Other LLMErrors are raised.
    """
    try:
        return client.ask_structured(prompt, schema, size="large", purpose=purpose)
    except StructuredAnswerError as error:
        details = error.details
    retry_prompt = (
        f"{prompt}\n\n## Your previous answer was invalid\n\n{details}\n\n"
        "Answer again with the answer tool."
    )
    try:
        return client.ask_structured(retry_prompt, schema, size="large", purpose=purpose)
    except StructuredAnswerError as error:
        return error.details


def summarize_higher(
    *,
    files: dict[str, FileSummary],
    language: str,
    language_version: str,
    client: LLMClient,
    cache: SummaryCache,
    model: str,
) -> HigherResult:
    """Summarize every folder from its files' summaries, then the system from the folders."""
    counting = CountingClient(client)
    packages: dict[str, PackageSummary] = {}
    flagged: list[FlaggedFile] = []
    cache_hits = 0

    # 1. Folders: flagged files have no summary, so they are simply not in a folder's list.
    folders: dict[str, dict[str, FileSummary]] = {}
    for path, summary in sorted(files.items()):
        folders.setdefault(folder_of(path), {})[path] = summary

    package_template = load_template("package_summary")
    for folder, folder_files in sorted(folders.items()):
        parts = [f"{path}:{summary_hash(summary)}" for path, summary in folder_files.items()]
        key = model_key(parts, package_template.key, model)
        cached = cache.get_as(key, PackageSummary)
        if cached is not None:
            cache_hits += 1
            packages[folder] = cached
            continue

        file_summaries = {path: s.model_dump(mode="json") for path, s in folder_files.items()}
        prompt = render(
            package_template,
            language=language,
            folder=folder or TOP_FOLDER,
            file_summaries=json.dumps(file_summaries, indent=2),
        )
        purpose = f"folder summary: {folder or TOP_FOLDER}"
        result = ask_once_more(counting, prompt, PackageSummary, purpose)
        if isinstance(result, str):  # two bad answers: flag the folder, cache nothing
            reason = f"could not summarize folder: {result[:MAX_REASON_DETAILS]}"
            flagged.append(FlaggedFile(path=f"{folder}/" if folder else "/", reason=reason))
            continue
        packages[folder] = result
        cache.put_model(key, result)

    # 2. System: only from the folder summaries, and only if there is at least one.
    system: SystemSummary | None = None
    if packages:
        system_template = load_template("system_summary")
        parts = [f"{folder}:{summary_hash(summary)}" for folder, summary in packages.items()]
        key = model_key(parts, system_template.key, model)
        system = cache.get_as(key, SystemSummary)
        if system is not None:
            cache_hits += 1
        else:
            package_summaries = {
                folder or TOP_FOLDER: summary.model_dump(mode="json")
                for folder, summary in packages.items()
            }
            prompt = render(
                system_template,
                language=language,
                language_version=language_version,
                package_summaries=json.dumps(package_summaries, indent=2),
            )
            answer = ask_once_more(counting, prompt, SystemSummary, "system summary")
            if isinstance(answer, str):  # two bad answers: flag the system, cache nothing
                reason = f"could not summarize the system: {answer[:MAX_REASON_DETAILS]}"
                flagged.append(FlaggedFile(path="(system)", reason=reason))
            else:
                system = answer
                cache.put_model(key, answer)

    return HigherResult(
        packages=dict(sorted(packages.items())),
        system=system,
        flagged=sorted(flagged, key=lambda file: file.path),
        calls=counting.calls,
        cache_hits=cache_hits,
    )
