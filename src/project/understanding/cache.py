"""Saved answers, so the same question is never asked twice.

Each answer is filed under a key that is a fingerprint of everything that went into the question:
the unit's code, the summaries of what it imports, the prompt template's version and the model.
"""

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ValidationError

from project.understanding.models import UnitAnswer


def summary_hash(summary: BaseModel) -> str:
    """The sha256 of a summary as JSON with sorted keys, so equal summaries hash the same."""
    text = json.dumps(summary.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unit_key(
    files: list[tuple[str, str]],
    dependencies: list[tuple[str, str]],
    template_key: str,
    model: str,
) -> str:
    """The cache key of one unit: a sha256 of its files, its dependencies, template and model.

    files are (path, content sha256); dependencies are (path, summary_hash). Both are sorted by
    path, so the order they are given in does not matter.
    """
    lines = [f"{path}:{sha}" for path, sha in sorted(files)]
    lines += [f"{path}:{sha}" for path, sha in sorted(dependencies)]
    lines += [template_key, model]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def model_key(parts: list[str], template_key: str, model: str) -> str:
    """The cache key of a folder or system summary: a sha256 of its parts, template and model.

    parts are sorted, so the order they are given in does not matter.
    """
    lines = [*sorted(parts), template_key, model]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


class SummaryCache:
    """One JSON file per answer, named <key>.json, in the cache/understanding/ folder."""

    def __init__(self, folder: Path) -> None:
        """folder is where the answers are saved; it is made on the first put."""
        self.folder = folder

    def get(self, key: str) -> UnitAnswer | None:
        """The saved answer for key, or None if there is none or the file is damaged."""
        path = self.folder / f"{key}.json"
        try:
            return UnitAnswer.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return None

    def put(self, key: str, answer: UnitAnswer) -> None:
        """Save the answer under key."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{key}.json").write_text(answer.model_dump_json(indent=2), encoding="utf-8")

    def get_as[M: BaseModel](self, key: str, schema: type[M]) -> M | None:
        """Like get, for any model: the saved schema for key, or None if missing or damaged."""
        path = self.folder / f"{key}.json"
        try:
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return None

    def put_model(self, key: str, model: BaseModel) -> None:
        """Like put, for any model: save it under key."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{key}.json").write_text(model.model_dump_json(indent=2), encoding="utf-8")
