"""Tests for project.analysis.models and the language models it uses."""

import pytest
from pydantic import ValidationError

from project.analysis.models import AnalysisInput, ManifestEntry, ManifestView, Symbols
from project.ingestion.models import Manifest, ManifestFile
from project.languages.models import ClassInfo, FileSymbols, FunctionInfo, ImportInfo, Smell


def test_symbols_round_trip() -> None:
    file = FileSymbols(
        path="app/models.py",
        imports=[ImportInfo(module="db", names=["connect"], level=1, line=1)],
        classes=[
            ClassInfo(
                name="User",
                bases=["object"],
                methods=[FunctionInfo(name="save", lines=(4, 6))],
                lines=(3, 6),
            )
        ],
        functions=[FunctionInfo(name="main", lines=(9, 10))],
        has_main=True,
    )
    symbols = Symbols(files={file.path: file})
    assert Symbols.model_validate_json(symbols.model_dump_json()) == symbols


def test_unknown_smell_kind_is_refused() -> None:
    with pytest.raises(ValidationError) as info:
        Smell.model_validate({"path": "app.py", "kind": "bad-smell"})
    assert [err["loc"] for err in info.value.errors()] == [("kind",)]


def test_manifest_view_reads_a_real_manifest() -> None:
    manifest = Manifest(
        source="https://github.com/someone/old-app",
        language="python",
        language_version="2.7",
        total_lines=10,
        files=[
            ManifestFile(
                path="tests/test_app.py",
                language="python",
                lines=10,
                sha256="9f86d0",
                is_test=True,
                is_generated=False,
            ),
            ManifestFile(
                path="README.txt",
                language="other",
                lines=3,
                sha256="a1b2c3",
                is_test=False,
                is_generated=False,
            ),
        ],
    )
    view = ManifestView.model_validate_json(manifest.model_dump_json())
    assert view.language == "python"
    assert view.language_version == "2.7"
    assert view.files == [
        ManifestEntry(path="tests/test_app.py", language="python", is_test=True),
        ManifestEntry(path="README.txt", language="other", is_test=False),
    ]


def test_analysis_input_refuses_an_extra_field() -> None:
    manifest = {"language": "python", "language_version": "2.7"}
    AnalysisInput.model_validate({"manifest": manifest})
    with pytest.raises(ValidationError) as info:
        AnalysisInput.model_validate({"manifest": manifest, "findings": {}})
    assert [err["loc"] for err in info.value.errors()] == [("findings",)]
