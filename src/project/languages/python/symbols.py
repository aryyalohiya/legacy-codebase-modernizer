"""List what one Python file defines.

That is its imports, classes and functions, whether it can be run directly, and (for setup.py)
the console scripts it declares.
"""

import re

from tree_sitter import Node

from project.languages.models import ClassInfo, FileSymbols, FunctionInfo, ImportInfo
from project.languages.python.parser import first_error_line, node_text, parse, walk

# The condition of an "is this file run directly?" block, without spaces and with double quotes
MAIN_CONDITIONS = {'__name__=="__main__"', '"__main__"==__name__'}

# "billing = app.cli:main", as a quoted string
CONSOLE_SCRIPT = re.compile(r"""["']\s*([\w.-]+)\s*=\s*([\w.]+:[\w.]+)\s*["']""")

# What can stand in a class's brackets without being a base class: metaclass=M, **options, # note
NOT_A_BASE = {"keyword_argument", "dictionary_splat", "comment"}


def extract_symbols(source: bytes, path: str) -> FileSymbols:
    """List what a file defines. With syntax errors, use the parts that could be parsed."""
    tree = parse(source)
    root = tree.root_node
    error_line = first_error_line(tree)
    return FileSymbols(
        path=path,
        imports=_imports(root),
        classes=_classes(root),
        functions=_functions(root),
        has_main=_has_main(root),
        console_scripts=_console_scripts(root) if _is_setup_py(path) else {},
        parse_error=None if error_line is None else f"syntax error near line {error_line}",
    )


def _lines(node: Node) -> tuple[int, int]:
    """Return the first and last line of a node, 1-based."""
    return (node.start_point.row + 1, node.end_point.row + 1)


def _field_text(node: Node, field: str) -> str:
    """Return the text of a named part of a node, e.g. a function's "name" ("" if missing)."""
    child = node.child_by_field_name(field)
    return "" if child is None else node_text(child)


def _imports(root: Node) -> list[ImportInfo]:
    """Return every import in the file, also those inside functions and try blocks."""
    imports: list[ImportInfo] = []
    for node in walk(root):
        if node.type == "import_statement":
            imports += _plain_import(node)
        elif node.type == "import_from_statement":
            imports.append(_from_import(node))
        elif node.type == "future_import_statement":  # from __future__ import ...
            line = _lines(node)[0]
            imports.append(ImportInfo(module="__future__", names=_imported_names(node), line=line))
    return imports


def _plain_import(node: Node) -> list[ImportInfo]:
    """Read "import a.b, c as d": one ImportInfo per module."""
    line = _lines(node)[0]
    return [ImportInfo(module=name, line=line) for name in _imported_names(node)]


def _from_import(node: Node) -> ImportInfo:
    """Read "from a.b import x" or "from ..pkg import y"."""
    module = _field_text(node, "module_name")  # with its leading dots, e.g. "..pkg"
    name = module.lstrip(". ")  # spaces too: "from .. pkg import y" is allowed
    level = module[: len(module) - len(name)].count(".")
    return ImportInfo(module=name, names=_imported_names(node), level=level, line=_lines(node)[0])


def _imported_names(node: Node) -> list[str]:
    """Return the names an import statement lists, without their "as" names."""
    names: list[str] = []
    for child in node.children_by_field_name("name"):
        if child.type == "aliased_import":  # x as y
            names.append(_field_text(child, "name"))
        else:
            names.append(node_text(child))
    if any(child.type == "wildcard_import" for child in node.children):
        names.append("*")
    return names


def _definitions(parent: Node, node_type: str) -> list[tuple[Node, tuple[int, int]]]:
    """Return the classes or functions directly inside a node, each with its lines.

    A decorated one is wrapped in a decorated_definition node, whose lines include the decorators.
    """
    found: list[tuple[Node, tuple[int, int]]] = []
    for child in parent.children:
        definition: Node | None = child
        if child.type == "decorated_definition":
            definition = child.child_by_field_name("definition")
        if definition is not None and definition.type == node_type:
            found.append((definition, _lines(child)))
    return found


def _functions(parent: Node) -> list[FunctionInfo]:
    """Return the functions directly inside a node: the whole file, or a class body."""
    return [
        FunctionInfo(name=_field_text(node, "name"), lines=lines)
        for node, lines in _definitions(parent, "function_definition")
    ]


def _classes(root: Node) -> list[ClassInfo]:
    """Return the top-level classes."""
    classes: list[ClassInfo] = []
    for node, lines in _definitions(root, "class_definition"):
        body = node.child_by_field_name("body")
        classes.append(
            ClassInfo(
                name=_field_text(node, "name"),
                bases=_bases(node),
                methods=[] if body is None else _functions(body),
                lines=lines,
            )
        )
    return classes


def _bases(class_node: Node) -> list[str]:
    """Return a class's base classes as written, without keywords such as metaclass=M."""
    arguments = class_node.child_by_field_name("superclasses")
    if arguments is None:
        return []
    # named_children leaves out the brackets and commas
    return [node_text(child) for child in arguments.named_children if child.type not in NOT_A_BASE]


def _has_main(root: Node) -> bool:
    """Tell whether the file has a top-level if __name__ == "__main__": block."""
    for node in root.children:
        if node.type == "if_statement":
            condition = "".join(_field_text(node, "condition").split())  # without any spaces
            if condition.replace("'", '"') in MAIN_CONDITIONS:
                return True
    return False


def _is_setup_py(path: str) -> bool:
    """Tell whether this is a setup.py, in any folder."""
    return path == "setup.py" or path.endswith("/setup.py")


def _console_scripts(root: Node) -> dict[str, str]:
    """Return the scripts in the entry_points=... argument: name -> "module:function"."""
    scripts: dict[str, str] = {}
    for node in walk(root):
        if node.type == "keyword_argument" and _field_text(node, "name") == "entry_points":
            scripts.update(CONSOLE_SCRIPT.findall(_field_text(node, "value")))
    return scripts
