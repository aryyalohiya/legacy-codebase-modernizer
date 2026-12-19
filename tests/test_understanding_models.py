"""Tests for project.understanding.models."""

import pytest
from pydantic import BaseModel, ValidationError

from project.analysis.models import Edge, Graph, Symbols
from project.ingestion.models import Manifest, ManifestFile
from project.languages.models import FileSymbols, FunctionInfo, ImportInfo
from project.understanding.models import (
    FileSummary,
    FlaggedFile,
    FunctionSummary,
    GraphView,
    ManifestFileView,
    ManifestView,
    PackageSummary,
    Summaries,
    SymbolsView,
    SystemSummary,
    UnderstandingInput,
    UnitAnswer,
    UnitFile,
)

ANSWER_SHAPES: list[type[BaseModel]] = [
    FunctionSummary,
    FileSummary,
    UnitFile,
    UnitAnswer,
    PackageSummary,
    SystemSummary,
]


@pytest.mark.parametrize("model", ANSWER_SHAPES)
def test_every_answer_field_has_a_description(model: type[BaseModel]) -> None:
    for name, field in model.model_fields.items():
        assert field.description, f"{model.__name__}.{name} has no description"


def test_answer_schema_carries_business_rules_and_its_description() -> None:
    schema = str(UnitAnswer.model_json_schema())
    description = FileSummary.model_fields["business_rules"].description
    assert description is not None
    assert "business_rules" in schema
    assert description in schema


def test_file_summary_needs_only_a_purpose() -> None:
    summary = FileSummary(purpose="Sends invoices.")
    assert summary.inputs == []
    assert summary.business_rules == []
    assert summary.functions == []
    with pytest.raises(ValidationError):
        FileSummary.model_validate({"inputs": ["orders"]})


def test_views_read_real_manifest_symbols_and_graph() -> None:
    manifest = Manifest(
        source="https://github.com/someone/old-app",
        language="python",
        language_version="2.7",
        total_lines=10,
        files=[
            ManifestFile(
                path="app/orders.py",
                language="python",
                lines=10,
                sha256="9f86d0",
                is_test=False,
                is_generated=False,
            )
        ],
    )
    symbols = Symbols(
        files={
            "app/orders.py": FileSymbols(
                path="app/orders.py",
                imports=[ImportInfo(module="db", names=["connect"], level=1, line=1)],
                functions=[FunctionInfo(name="ship", lines=(3, 8))],
            )
        }
    )
    graph = Graph(
        nodes=["app/db.py", "app/orders.py"],
        edges=[Edge(source="app/orders.py", target="app/db.py")],
        order=[["app/db.py"], ["app/orders.py"]],
    )

    manifest_view = ManifestView.model_validate_json(manifest.model_dump_json())
    symbols_view = SymbolsView.model_validate_json(symbols.model_dump_json())
    graph_view = GraphView.model_validate_json(graph.model_dump_json())

    assert manifest_view.language_version == "2.7"
    assert manifest_view.files == [
        ManifestFileView(path="app/orders.py", language="python", sha256="9f86d0", is_test=False)
    ]
    assert symbols_view.files["app/orders.py"]["functions"][0]["name"] == "ship"
    assert graph_view.order == [["app/db.py"], ["app/orders.py"]]
    assert graph_view.edges == [{"source": "app/orders.py", "target": "app/db.py"}]


def test_understanding_input_refuses_an_extra_field() -> None:
    data = {
        "manifest": {"language": "python", "language_version": "2.7"},
        "symbols": {},
        "graph": {},
    }
    UnderstandingInput.model_validate(data)
    with pytest.raises(ValidationError) as info:
        UnderstandingInput.model_validate({**data, "smells": {}})
    assert [err["loc"] for err in info.value.errors()] == [("smells",)]


def test_summaries_round_trip() -> None:
    summaries = Summaries(
        system=SystemSummary(purpose="Takes orders.", data_flow="Web -> orders -> db."),
        packages={"": PackageSummary(purpose="The app.", responsibilities=["Orders"])},
        files={
            "app/orders.py": FileSummary(
                purpose="Ships orders.",
                business_rules=["Orders over 100 ship free"],
                functions=[FunctionSummary(name="Order.ship", does="Ships an order.")],
            )
        },
        flagged=[FlaggedFile(path="app/broken.py", reason="Claude's answer was invalid")],
    )
    assert Summaries.model_validate_json(summaries.model_dump_json()) == summaries
