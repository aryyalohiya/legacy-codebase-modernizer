"""The dependency graph, its cycles and the bottom-up processing order.

Works for any language: it only sees plain file names.
"""

import networkx as nx

from project.analysis.models import Edge, Graph


def build_graph(dependencies: dict[str, list[str]], external: dict[str, list[str]]) -> Graph:
    """Build the graph from each project file's dependencies and its outside imports.

    Every project file must be a key of dependencies; a file without imports has [].
    """
    graph: nx.DiGraph[str] = nx.DiGraph()
    graph.add_nodes_from(dependencies)
    for file, targets in dependencies.items():
        graph.add_edges_from((file, target) for target in targets if target != file)

    # A strongly connected component is a group of files that can all reach each other
    components = [sorted(files) for files in nx.strongly_connected_components(graph)]
    return Graph(
        nodes=sorted(dependencies),
        edges=[Edge(source=source, target=target) for source, target in sorted(graph.edges)],
        external_imports={file: external[file] for file in sorted(external) if external[file]},
        cycles=sorted(files for files in components if len(files) > 1),
        order=_bottom_up_order(graph),
    )


def _bottom_up_order(graph: "nx.DiGraph[str]") -> list[list[str]]:
    """Return the units (one file, or one whole cycle), each after the units it depends on."""
    # condensation makes one numbered node per unit, so no cycles are left
    units = nx.condensation(graph)
    files_of: dict[int, list[str]] = {unit: sorted(units.nodes[unit]["members"]) for unit in units}
    # Reversed, the arrows go from a dependency to the files that need it. When several units
    # could come next, the one with the smallest file name does, so the order is always the same.
    order = nx.lexicographical_topological_sort(units.reverse(), key=lambda unit: files_of[unit][0])
    return [files_of[unit] for unit in order]
