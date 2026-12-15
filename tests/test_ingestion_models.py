"""Tests for project.ingestion.models and project.ingestion.errors."""

import json

import pytest
from pydantic import ValidationError

from project.ingestion import errors
from project.ingestion.models import Finding, IngestionInput, Manifest, ManifestFile

EXAMPLE_MANIFEST = """
{"schema_version": "1", "source": "https://github.com/someone/old-app", "commit_sha": "a1b2c3d",
 "language": "python", "language_version": "2.7", "tests": {"present": true, "runner": "pytest"},
 "total_lines": 8421,
 "files": [{"path": "app/models.py", "language": "python", "lines": 312, "sha256": "9f86d0",
            "is_test": false, "is_generated": false}],
 "skipped": [{"path": ".env", "reason": "secrets file"}]}
"""


def test_example_manifest_round_trips() -> None:
    manifest = Manifest.model_validate_json(EXAMPLE_MANIFEST)
    assert json.loads(manifest.model_dump_json()) == json.loads(EXAMPLE_MANIFEST)


def test_unknown_file_language_is_refused() -> None:
    data = {
        "path": "App.java",
        "language": "java",
        "lines": 10,
        "sha256": "9f86d0",
        "is_test": False,
        "is_generated": False,
    }
    with pytest.raises(ValidationError) as info:
        ManifestFile.model_validate(data)
    assert [err["loc"] for err in info.value.errors()] == [("language",)]


def test_finding_cannot_hold_the_secret() -> None:
    assert set(Finding.model_fields) == {"path", "line", "kind"}


def test_ingestion_input_refuses_any_field() -> None:
    IngestionInput.model_validate({})
    with pytest.raises(ValidationError):
        IngestionInput.model_validate({"manifest": {}})


def test_every_error_is_an_ingestion_error() -> None:
    classes = {name: item for name, item in vars(errors).items() if isinstance(item, type)}
    assert set(classes) == {
        "IngestionError",
        "SourceNotFound",
        "UnsafeArchive",
        "TooLarge",
        "UnsupportedLanguage",
    }
    assert all(issubclass(item, errors.IngestionError) for item in classes.values())
