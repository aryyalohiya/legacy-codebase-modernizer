"""Turn Python source into a tree-sitter syntax tree."""

from collections.abc import Iterator

import tree_sitter_python
from tree_sitter import Language, Node, Parser, Tree

# Reads Python 2 and 3, and still gives a tree for files with syntax errors.
PARSER = Parser(Language(tree_sitter_python.language()))


def parse(source: bytes) -> Tree:
    """Parse the source of one Python file."""
    return PARSER.parse(source)


def node_text(node: Node) -> str:
    """Return the source text of a node."""
    return (node.text or b"").decode("utf-8", errors="replace")


def walk(node: Node) -> Iterator[Node]:
    """Yield the node and everything below it, in source order."""
    waiting = [node]  # a list, not recursion: deeply nested code can't hit the recursion limit
    while waiting:
        current = waiting.pop()
        yield current
        waiting.extend(reversed(current.children))  # reversed, so the first child is popped first


def first_error_line(tree: Tree) -> int | None:
    """Return the 1-based line of the first syntax error, or None if there are none."""
    if not tree.root_node.has_error:
        return None
    for node in walk(tree.root_node):
        if node.is_error or node.is_missing:
            return node.start_point.row + 1
    return None
