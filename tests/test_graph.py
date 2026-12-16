"""Tests for project.analysis.graph."""

import pytest

from project.analysis.graph import build_graph
from project.analysis.models import Edge

SIMPLE = {"orders.py": ["db.py", "utils.py"], "utils.py": ["db.py"], "db.py": []}
CYCLE = {"main.py": ["a.py"], "a.py": ["b.py", "utils.py"], "b.py": ["a.py"], "utils.py": []}
THREE_CYCLE = {"x.py": ["y.py"], "y.py": ["z.py"], "z.py": ["x.py"]}
SELF_IMPORT = {"a.py": ["a.py"], "alone.py": []}


def test_simple_graph() -> None:
    graph = build_graph(SIMPLE, {})
    assert graph.nodes == ["db.py", "orders.py", "utils.py"]
    assert graph.edges == [
        Edge(source="orders.py", target="db.py"),
        Edge(source="orders.py", target="utils.py"),
        Edge(source="utils.py", target="db.py"),
    ]
    assert graph.cycles == []
    assert graph.order == [["db.py"], ["utils.py"], ["orders.py"]]


def test_cycle_is_one_unit() -> None:
    graph = build_graph(CYCLE, {})
    assert graph.cycles == [["a.py", "b.py"]]
    assert graph.order == [["utils.py"], ["a.py", "b.py"], ["main.py"]]


def test_three_file_cycle_is_one_unit() -> None:
    graph = build_graph(THREE_CYCLE, {})
    assert graph.cycles == [["x.py", "y.py", "z.py"]]
    assert graph.order == [["x.py", "y.py", "z.py"]]


def test_self_import_is_ignored_and_lone_files_are_kept() -> None:
    graph = build_graph(SELF_IMPORT, {})
    assert graph.nodes == ["a.py", "alone.py"]
    assert graph.edges == []
    assert graph.cycles == []
    assert graph.order == [["a.py"], ["alone.py"]]


@pytest.mark.parametrize("dependencies", [SIMPLE, CYCLE, THREE_CYCLE, SELF_IMPORT])
def test_every_file_is_in_the_order_once(dependencies: dict[str, list[str]]) -> None:
    order = build_graph(dependencies, {}).order
    assert sorted(file for unit in order for file in unit) == sorted(dependencies)


@pytest.mark.parametrize("dependencies", [SIMPLE, CYCLE, THREE_CYCLE, SELF_IMPORT])
def test_input_order_does_not_matter(dependencies: dict[str, list[str]]) -> None:
    external = {file: ["os"] for file in dependencies}
    shuffled = {file: targets[::-1] for file, targets in reversed(dependencies.items())}
    shuffled_external = dict(reversed(external.items()))
    first = build_graph(dependencies, external)
    second = build_graph(shuffled, shuffled_external)
    assert first.model_dump_json() == second.model_dump_json()  # also compares dictionary order


def test_external_imports_keeps_only_files_that_have_some() -> None:
    graph = build_graph(SIMPLE, {"orders.py": ["datetime", "flask"], "db.py": []})
    assert graph.external_imports == {"orders.py": ["datetime", "flask"]}
