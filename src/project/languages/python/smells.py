"""Measure Python code for smells and flag dynamic code, from tree-sitter syntax trees.

A smell is not a bug but a sign of code that is hard to understand or change. Dynamic code decides
at runtime what to call or import, so the dependency graph may miss arrows there.
"""

import re
from collections import Counter
from collections.abc import Iterator

from tree_sitter import Node

from project.analysis.settings import AnalysisSettings
from project.languages.models import ClassInfo, FileSymbols, FunctionInfo, Smell, SmellKind
from project.languages.python.parser import first_error_line, node_text, parse, walk

DEFINITIONS = {"function_definition", "class_definition"}

# Each of these adds one path through a function. A boolean_operator is a single "and" or "or".
BRANCHES = {
    *("if_statement", "elif_clause", "for_statement", "while_statement", "except_clause"),
    *("conditional_expression", "for_in_clause", "if_clause", "case_clause", "boolean_operator"),
}

# Each of these adds one nesting level
BLOCKS = {
    *("if_statement", "for_statement", "while_statement"),
    *("try_statement", "with_statement", "match_statement"),
}

# Calls that run or import something only known at runtime
DYNAMIC_CALLS: dict[str, SmellKind] = {
    "eval": "eval-exec",
    "exec": "eval-exec",
    "__import__": "dynamic-import",
    "import_module": "dynamic-import",
    "importlib.import_module": "dynamic-import",
}


def project_smells(
    sources: dict[str, bytes],
    symbols: dict[str, FileSymbols],
    test_paths: set[str],
    limits: AnalysisSettings,
) -> list[Smell]:
    """Return every smell in the project, sorted by path, line and kind. The dicts are by path."""
    smells = duplicate_code(sources, limits) + dead_code(sources, symbols, test_paths)
    for path, source in sources.items():
        smells += file_smells(source, symbols[path], limits)
    return sorted(smells, key=lambda smell: (smell.path, smell.line or 0, smell.kind))


def file_smells(source: bytes, symbols: FileSymbols, limits: AnalysisSettings) -> list[Smell]:
    """Return the smells that can be seen by looking at one file alone."""
    tree = parse(source)
    smells = _god_classes(symbols, limits)
    if symbols.parse_error is not None:
        smells.append(
            Smell(
                path=symbols.path,
                kind="parse-error",
                message=symbols.parse_error,
                line=first_error_line(tree),
            )
        )
    for node in walk(tree.root_node):
        if node.type == "function_definition":
            smells += _function_smells(node, symbols.path, limits)
        else:
            smells += _dynamic_code(node, symbols.path)
    return smells


def duplicate_code(sources: dict[str, bytes], limits: AnalysisSettings) -> list[Smell]:
    """Flag blocks of lines that already appeared earlier, in the same or another file."""
    size = limits.min_duplicate_lines
    files = {path: _code_lines(sources[path]) for path in sorted(sources)}
    # Where each window of lines was seen: its text (a dict hashes it) -> path and index in files
    first_seen: dict[str, tuple[str, int]] = {}
    last_seen: dict[str, tuple[str, int]] = {}
    smells: list[Smell] = []
    for path, lines in files.items():
        start = 0
        while start + size <= len(lines):
            window = "\n".join(text for _, text in lines[start : start + size])
            first_path, first = first_seen.setdefault(window, (path, start))
            last_path, last = last_seen.get(window, (path, start))
            last_seen[window] = (path, start)
            # New here, or overlapping its last place: a run of equal lines only repeats itself
            if last_path == path and last + size > start:
                start += 1
                continue
            earlier = files[first_path][first:]
            if first_path == path:
                earlier = files[path][first:start]  # it must end before this place starts
            length = _matching_lines(earlier, lines[start:])
            message = f"{length} lines repeated from {first_path}:{earlier[0][0]}"
            line = lines[start][0]
            smells.append(Smell(path=path, kind="duplicate-code", message=message, line=line))
            start += length  # past the whole block, so it is flagged only once
    return smells


def dead_code(
    sources: dict[str, bytes], symbols: dict[str, FileSymbols], test_paths: set[str]
) -> list[Smell]:
    """Flag top-level functions and classes whose name is used nowhere in the project."""
    used = _used_names(sources) | {"main"}
    for file in symbols.values():
        for target in file.console_scripts.values():  # e.g. "app.cli:run"
            used.update(re.findall(r"\w+", target))

    smells: list[Smell] = []
    for path, file in symbols.items():
        if path in test_paths:  # test functions are found by the test runner, not by name
            continue
        skipped = used | _decorated_or_exported(sources[path])
        top_level: list[FunctionInfo | ClassInfo] = [*file.functions, *file.classes]
        for item in top_level:
            if item.name not in skipped and not item.name.startswith("_"):
                smells.append(
                    Smell(
                        path=path,
                        kind="dead-code",
                        message="never used in the project",
                        line=item.lines[0],
                        name=item.name,
                    )
                )
    return smells


def _function_smells(function: Node, path: str, limits: AnalysisSettings) -> list[Smell]:
    """Measure one function and compare it with the limits."""
    parent = function.parent
    # A decorated function starts at its first decorator
    whole = parent if parent is not None and parent.type == "decorated_definition" else function
    line = whole.start_point.row + 1
    length = whole.end_point.row - whole.start_point.row + 1

    complexity = 1
    nesting = 0
    for node, depth in _own_nodes(function):
        complexity += node.type in BRANCHES  # True counts as 1
        nesting = max(nesting, depth)

    problems: list[tuple[SmellKind, str]] = []
    if complexity > limits.max_complexity:
        message = f"complexity {complexity} (limit {limits.max_complexity})"
        problems.append(("complex-function", message))
    if length > limits.max_function_lines:
        problems.append(("long-function", f"{length} lines (limit {limits.max_function_lines})"))
    if nesting > limits.max_nesting:
        problems.append(("deep-nesting", f"nested {nesting} deep (limit {limits.max_nesting})"))
    name = _function_name(function)
    return [
        Smell(path=path, kind=kind, message=message, line=line, name=name)
        for kind, message in problems
    ]


def _own_nodes(function: Node) -> Iterator[tuple[Node, int]]:
    """Yield each node in a function's body with the number of blocks it is in.

    A block counts itself. The bodies of functions and classes defined inside are left out.
    """
    body = function.child_by_field_name("body")
    waiting = [] if body is None else [(body, 0)]  # a list instead of recursion, as in walk
    while waiting:
        node, depth = waiting.pop()
        if node.type in BLOCKS:
            depth += 1
        yield node, depth
        inner_body = node.child_by_field_name("body") if node.type in DEFINITIONS else None
        waiting.extend((child, depth) for child in node.children if child != inner_body)


def _god_classes(symbols: FileSymbols, limits: AnalysisSettings) -> list[Smell]:
    """Flag classes with too many methods or too many lines."""
    smells: list[Smell] = []
    for item in symbols.classes:
        methods = len(item.methods)
        lines = item.lines[1] - item.lines[0] + 1
        if methods > limits.max_class_methods or lines > limits.max_class_lines:
            allowed = f"limits {limits.max_class_methods}, {limits.max_class_lines}"
            smells.append(
                Smell(
                    path=symbols.path,
                    kind="god-class",
                    message=f"{methods} methods, {lines} lines ({allowed})",
                    line=item.lines[0],
                    name=item.name,
                )
            )
    return smells


def _dynamic_code(node: Node, path: str) -> list[Smell]:
    """Flag a node that runs, imports or calls something only known at runtime."""
    kind: SmellKind | None = None
    message = ""
    if node.type == "exec_statement":  # Python 2: exec "x = 1"
        kind, message = "eval-exec", "exec statement"
    elif node.type == "call":
        called = node.child_by_field_name("function")
        if called is not None and called.type == "call":  # the result of a call is called
            if _called_name(called) == "getattr":
                kind, message = "dynamic-call", "calls the result of getattr()"
        else:
            name = _called_name(node)
            kind, message = DYNAMIC_CALLS.get(name), f"calls {name}()"
    if kind is None:
        return []
    line = node.start_point.row + 1
    return [Smell(path=path, kind=kind, message=message, line=line, name=_enclosing_function(node))]


def _called_name(call: Node) -> str:
    """Return what a call calls, as written: "eval" or "importlib.import_module"."""
    called = call.child_by_field_name("function")
    return "" if called is None else node_text(called)


def _enclosing_function(node: Node) -> str | None:
    """Return the name of the innermost function around a node, or None outside any function."""
    parent = node.parent
    while parent is not None:
        if parent.type == "function_definition":
            return _function_name(parent)
        parent = parent.parent
    return None


def _function_name(function: Node) -> str:
    """Return a function's name, or Class.method when it is defined in a class."""
    name = _defined_name(function)
    parent = function.parent
    while parent is not None and parent.type not in DEFINITIONS:
        parent = parent.parent
    if parent is not None and parent.type == "class_definition":
        return f"{_defined_name(parent)}.{name}"
    return name


def _defined_name(definition: Node) -> str:
    """Return the name a function or class definition gives."""
    name = definition.child_by_field_name("name")
    return "" if name is None else node_text(name)


def _code_lines(source: bytes) -> list[tuple[int, str]]:
    """Return a file's lines as (line number, stripped text), without blank and comment lines."""
    lines: list[tuple[int, str]] = []
    for number, line in enumerate(source.splitlines(), start=1):
        text = line.decode("utf-8", errors="replace").strip()
        if text and not text.startswith("#"):
            lines.append((number, text))
    return lines


def _matching_lines(earlier: list[tuple[int, str]], later: list[tuple[int, str]]) -> int:
    """Return how many lines, counted from the start, have the same text in both places."""
    length = 0
    for (_, old), (_, new) in zip(earlier, later, strict=False):  # stops at the shorter one
        if old != new:
            break
        length += 1
    return length


def _decorated_or_exported(source: bytes) -> set[str]:
    """Return a file's top-level names that have a decorator or are listed in __all__.

    A decorator may register the function somewhere, and __all__ offers names to other projects.
    """
    names: set[str] = set()
    for node in parse(source).root_node.children:
        if node.type == "decorated_definition":
            definition = node.child_by_field_name("definition")
            if definition is not None:
                names.add(_defined_name(definition))
        elif node.type == "expression_statement":
            names.update(_exported_names(node.children[0]))
    return names


def _exported_names(statement: Node) -> list[str]:
    """Return the strings in __all__ = [...] or (...), or nothing for any other statement."""
    left = statement.child_by_field_name("left")
    right = statement.child_by_field_name("right")
    if left is None or node_text(left) != "__all__":
        return []
    if right is None or right.type not in {"list", "tuple"}:
        return []
    return [node_text(node) for node in walk(right) if node.type == "string_content"]


def _used_names(sources: dict[str, bytes]) -> set[str]:
    """Return the names that appear anywhere other than as the name of a definition."""
    appears: Counter[str] = Counter()
    defined: Counter[str] = Counter()
    for source in sources.values():
        for node in walk(parse(source).root_node):
            if node.type == "identifier":
                appears[node_text(node)] += 1
            elif node.type in DEFINITIONS:
                defined[_defined_name(node)] += 1
    return {name for name, count in appears.items() if count > defined[name]}
