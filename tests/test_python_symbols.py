"""Tests for project.languages.python.symbols."""

import pytest

from project.languages.models import ClassInfo, FileSymbols, FunctionInfo, ImportInfo
from project.languages.python.symbols import extract_symbols

SETUP_PY = """\
from setuptools import setup

setup(
    name="billing",
    entry_points={"console_scripts": ["billing = app.cli:main", "report=app.report:run"]},
)
"""


def symbols_of(source: str, path: str = "app.py") -> FileSymbols:
    """Extract the symbols of a source string."""
    return extract_symbols(source.encode(), path)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (
            "import a.b, c as d",
            [ImportInfo(module="a.b", line=2), ImportInfo(module="c", line=2)],
        ),
        (
            "from a.b import x, y as z",
            [ImportInfo(module="a.b", names=["x", "y"], line=2)],
        ),
        (
            "from a import (\n    x,\n    y,\n)",
            [ImportInfo(module="a", names=["x", "y"], line=2)],
        ),
        ("from . import x", [ImportInfo(module="", names=["x"], level=1, line=2)]),
        ("from ..pkg import y", [ImportInfo(module="pkg", names=["y"], level=2, line=2)]),
        ("from a import *", [ImportInfo(module="a", names=["*"], line=2)]),
        (
            "from __future__ import division",
            [ImportInfo(module="__future__", names=["division"], line=2)],
        ),
    ],
)
def test_import_forms(statement: str, expected: list[ImportInfo]) -> None:
    assert symbols_of(f"# first line\n{statement}\n").imports == expected


def test_imports_inside_blocks_are_found_in_source_order() -> None:
    source = """\
try:
    import json
except ImportError:
    import simplejson

def load():
    from app import db

import os
"""
    found = [(item.module, item.line) for item in symbols_of(source).imports]
    assert found == [("json", 2), ("simplejson", 4), ("app", 7), ("os", 9)]


def test_class_with_bases_and_methods() -> None:
    source = """\
class A(B, mod.C, metaclass=M):
    limit = 3

    def save(self):
        pass

    @property
    def name(self):
        return "a"
"""
    assert symbols_of(source).classes == [
        ClassInfo(
            name="A",
            bases=["B", "mod.C"],
            methods=[
                FunctionInfo(name="save", lines=(4, 5)),
                FunctionInfo(name="name", lines=(7, 9)),
            ],
            lines=(1, 9),
        )
    ]


def test_decorated_class_starts_at_its_decorator() -> None:
    source = "import x\n\n@x.register\nclass A:\n    pass\n"
    assert symbols_of(source).classes == [ClassInfo(name="A", lines=(3, 5))]


def test_only_top_level_functions_are_listed() -> None:
    source = """\
def outer():
    def nested():
        pass

@cached
def second():
    pass

class A:
    def method(self):
        pass

if True:
    def conditional():
        pass
"""
    assert symbols_of(source).functions == [
        FunctionInfo(name="outer", lines=(1, 3)),
        FunctionInfo(name="second", lines=(5, 7)),
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('if __name__ == "__main__":\n    main()\n', True),
        ("if __name__ == '__main__':\n    main()\n", True),
        ('if "__main__" == __name__:\n    main()\n', True),
        ('if __name__ == "x":\n    main()\n', False),
        ('def f():\n    if __name__ == "__main__":\n        main()\n', False),
    ],
)
def test_has_main(source: str, expected: bool) -> None:
    assert symbols_of(source).has_main is expected


@pytest.mark.parametrize("path", ["setup.py", "billing/setup.py"])
def test_console_scripts_from_setup_py(path: str) -> None:
    expected = {"billing": "app.cli:main", "report": "app.report:run"}
    assert symbols_of(SETUP_PY, path).console_scripts == expected


def test_console_scripts_from_a_plain_string() -> None:
    source = 'setup(entry_points="billing = app.cli:main")\n'
    assert symbols_of(source, "setup.py").console_scripts == {"billing": "app.cli:main"}


@pytest.mark.parametrize("path", ["app.py", "my_setup.py"])
def test_no_console_scripts_from_other_files(path: str) -> None:
    assert symbols_of(SETUP_PY, path).console_scripts == {}


def test_syntax_error_keeps_what_could_be_parsed() -> None:
    source = """\
def before():
    return 1

def broken(x)
    return 2

y = 3
"""
    symbols = symbols_of(source)
    assert FunctionInfo(name="before", lines=(1, 2)) in symbols.functions
    assert symbols.parse_error == "syntax error near line 4"


def test_python_2_file() -> None:
    source = """\
class Parser(object):
    def run(self):
        print "x"

def load(text):
    try:
        return int(text)
    except ValueError, e:
        print "x"
"""
    symbols = symbols_of(source)
    assert [item.name for item in symbols.classes] == ["Parser"]
    assert symbols.functions == [FunctionInfo(name="load", lines=(5, 9))]
    assert symbols.parse_error is None
