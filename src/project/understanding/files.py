"""Summarize every file bottom-up, one unit of the processing order at a time.

Each prompt holds that unit's code plus the summaries of what it imports, never their code, so
every prompt stays small however big the repo is. A bad answer gets one more try; if that is bad
too, the unit's files are flagged and the walk carries on.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from project.llm.client import LLMClient, StructuredAnswerError
from project.understanding.cache import SummaryCache, summary_hash, unit_key
from project.understanding.models import (
    FileSummary,
    FlaggedFile,
    GraphView,
    ManifestView,
    SymbolsView,
    UnitAnswer,
)
from project.understanding.templates import load_template, render

MAX_REASON_DETAILS = 200  # flag reasons keep at most this many characters of the details


@dataclass
class FileWalkResult:
    """What the walk produced: the summaries, the flagged files and how much Claude was used."""

    summaries: dict[str, FileSummary]  # by path, sorted
    flagged: list[FlaggedFile]  # sorted by path
    calls: int  # Claude calls made
    cache_hits: int  # units answered from the cache


def check_answer(answer: UnitAnswer, unit: list[str]) -> str | None:
    """None if the answer has exactly one entry per unit path, else what is wrong with it."""
    paths = [entry.path for entry in answer.files]
    missing = sorted(set(unit) - set(paths))
    extra = sorted(set(paths) - set(unit))
    repeated = sorted({path for path in paths if paths.count(path) > 1})
    problems = []
    if missing:
        problems.append(f"missing files: {', '.join(missing)}")
    if extra:
        problems.append(f"files not asked for: {', '.join(extra)}")
    if repeated:
        problems.append(f"files given more than once: {', '.join(repeated)}")
    return "; ".join(problems) or None


def code_section(unit: list[str], workspace: Path) -> str:
    """Each file's code under a ### <path> heading, in a fenced block."""
    parts = []
    for path in unit:
        code = (workspace / path).read_text(encoding="utf-8")
        parts.append(f"### {path}\n\n```\n{code}\n```")
    return "\n\n".join(parts)


def ask_unit(client: LLMClient, prompt: str, unit: list[str]) -> UnitAnswer | str:
    """Ask once for the unit's answer: the answer if it is good, else the details of what is wrong.

    Only a bad answer is turned into details; any other LLMError is raised.
    """
    purpose = f"file summary: {', '.join(unit)}"
    try:
        answer = client.ask_structured(prompt, UnitAnswer, size="small", purpose=purpose)
    except StructuredAnswerError as error:
        return error.details
    return check_answer(answer, unit) or answer


def summarize_files(
    *,
    manifest: ManifestView,
    symbols: SymbolsView,
    graph: GraphView,
    workspace: Path,
    client: LLMClient,
    cache: SummaryCache,
    model: str,
) -> FileWalkResult:
    """Summarize every file in graph.order, bottom-up, using the cache where it can."""
    template = load_template("file_summary")
    hashes = {file.path: file.sha256 for file in manifest.files}
    imports: dict[str, set[str]] = {}
    for edge in graph.edges:  # the source file imports the target file
        imports.setdefault(edge["source"], set()).add(edge["target"])

    summaries: dict[str, FileSummary] = {}
    flagged: list[FlaggedFile] = []
    calls = 0
    cache_hits = 0

    for unit in graph.order:
        imported: set[str] = set()
        for path in unit:
            imported |= imports.get(path, set())
        # A flagged dependency has no summary, so it is simply left out.
        deps = sorted(path for path in imported - set(unit) if path in summaries)
        key = unit_key(
            [(path, hashes[path]) for path in unit],
            [(dep, summary_hash(summaries[dep])) for dep in deps],
            template.key,
            model,
        )

        cached = cache.get(key)
        if cached is not None:
            cache_hits += 1
            summaries.update({entry.path: entry.summary for entry in cached.files})
            continue

        dependency_summaries = {dep: summaries[dep].model_dump(mode="json") for dep in deps}
        prompt = render(
            template,
            language=manifest.language,
            language_version=manifest.language_version,
            paths="\n".join(f"- {path}" for path in unit),
            code=code_section(unit, workspace),
            symbols=json.dumps({path: symbols.files.get(path, {}) for path in unit}, indent=2),
            dependency_summaries=json.dumps(dependency_summaries, indent=2) if deps else "none",
        )

        result = ask_unit(client, prompt, unit)
        calls += 1
        if isinstance(result, str):  # a bad answer: one more try, told what was wrong
            retry_prompt = (
                f"{prompt}\n\n## Your previous answer was invalid\n\n{result}\n\n"
                "Answer again with the answer tool."
            )
            result = ask_unit(client, retry_prompt, unit)
            calls += 1
        if isinstance(result, str):  # still bad: flag the unit, cache nothing, carry on
            reason = f"could not summarize: {result[:MAX_REASON_DETAILS]}"
            flagged.extend(FlaggedFile(path=path, reason=reason) for path in unit)
            continue

        summaries.update({entry.path: entry.summary for entry in result.files})
        cache.put(key, result)

    return FileWalkResult(
        summaries=dict(sorted(summaries.items())),
        flagged=sorted(flagged, key=lambda file: file.path),
        calls=calls,
        cache_hits=cache_hits,
    )
