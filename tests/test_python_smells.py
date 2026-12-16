"""Tests for project.languages.python.smells. Every source is built here, in code."""

import pytest

from project.analysis.settings import AnalysisSettings
from project.languages.models import Smell
from project.languages.python.smells import (
    dead_code,
    duplicate_code,
    file_smells,
    project_smells,
)
from project.languages.python.symbols import extract_symbols

LIMITS = AnalysisSettings(
    max_complexity=10,
    max_function_lines=50,
    max_nesting=4,
    max_class_methods=20,
    max_class_lines=500,
    min_duplicate_lines=6,
)

BRANCHY = """\
def busy(a, b):
    if a and b:
        pass
    elif b:
        pass
    if a:
        pass
    if b:
        pass
    for x in a:
        pass
    return [y for y in b if y]
"""

BLOCK = "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\nf = 6\n"  # 6 code lines


def limits(**changes: int) -> AnalysisSettings:
    """Return the default limits with some of them changed."""
    return LIMITS.model_copy(update=changes)


def smells_of(source: str, settings: AnalysisSettings = LIMITS) -> list[Smell]:
    """Return the smells of one file."""
    return file_smells(source.encode(), extract_symbols(source.encode(), "app.py"), settings)


def found(source: str, settings: AnalysisSettings) -> list[tuple[str, str, str | None]]:
    """Return the kind, message and name of each smell in one file."""
    return [(smell.kind, smell.message, smell.name) for smell in smells_of(source, settings)]


def dead_names(files: dict[str, str], tests: set[str] | None = None) -> list[str | None]:
    """Return the names flagged as dead code in a project."""
    sources = {path: text.encode() for path, text in files.items()}
    symbols = {path: extract_symbols(source, path) for path, source in sources.items()}
    smells = dead_code(sources, symbols, tests or set())
    assert all(smell.kind == "dead-code" for smell in smells)
    assert all(smell.message == "never used in the project" for smell in smells)
    return [smell.name for smell in smells]


# ---- functions ----


def test_complexity() -> None:
    assert found(BRANCHY, limits(max_complexity=1)) == [
        ("complex-function", "complexity 9 (limit 1)", "busy")
    ]


def test_complexity_at_the_limit_is_fine() -> None:
    assert smells_of(BRANCHY, limits(max_complexity=9)) == []
    assert len(smells_of(BRANCHY, limits(max_complexity=8))) == 1


@pytest.mark.parametrize(
    ("body", "complexity"),
    [
        ("while a: pass", 2),
        ("return 1 if a else 2", 2),
        ("return a or b or c", 3),
        ("try:\n        pass\n    except A:\n        pass\n    except B:\n        pass", 3),
        ("match a:\n        case 1: pass\n        case 2: pass", 3),
    ],
)
def test_complexity_of_each_branch(body: str, complexity: int) -> None:
    message = f"complexity {complexity} (limit 1)"
    assert found(f"def f():\n    {body}\n", limits(max_complexity=1)) == [
        ("complex-function", message, "f")
    ]


def test_nested_definitions_do_not_count_toward_the_outer_function() -> None:
    source = """\
def outer():
    def inner(a):
        if a:
            if a:
                pass
    class Local:
        def method(self, a):
            while a:
                pass
"""
    assert found(source, limits(max_complexity=1, max_nesting=1)) == [
        ("complex-function", "complexity 3 (limit 1)", "inner"),
        ("deep-nesting", "nested 2 deep (limit 1)", "inner"),
        ("complex-function", "complexity 2 (limit 1)", "Local.method"),
    ]


def test_long_function() -> None:
    five_lines = "def f():\n" + "    x = 1\n" * 4
    settings = limits(max_function_lines=5)
    assert smells_of(five_lines, settings) == []
    expected = [("long-function", "6 lines (limit 5)", "f")]
    assert found(five_lines + "    x = 1\n", settings) == expected


def test_decorators_belong_to_the_function() -> None:
    source = "x = 1\n\n@cached\n@logged\ndef f():\n    pass\n"
    (smell,) = smells_of(source, limits(max_function_lines=3))
    assert (smell.message, smell.line) == ("4 lines (limit 3)", 3)


def test_deep_nesting() -> None:
    source = """\
def f(a):
    if a:
        for x in a:
            while x:
                try:
                    with x:
                        if x:
                            pass
                finally:
                    pass
"""
    assert found(source, limits(max_nesting=5)) == [
        ("deep-nesting", "nested 6 deep (limit 5)", "f")
    ]
    assert smells_of(source, limits(max_nesting=6)) == []


def test_elif_chain_stays_one_deep() -> None:
    source = "def f(a):\n    if a:\n        pass\n" + "    elif a:\n        pass\n" * 4
    assert smells_of(source + "    else:\n        pass\n", limits(max_nesting=1)) == []


def test_methods_are_named_after_their_class() -> None:
    source = """\
class Order:
    def plain(self):
        pass

    @property
    def decorated(self):
        pass
"""
    smells = smells_of(source, limits(max_function_lines=1))
    assert [(smell.name, smell.line) for smell in smells] == [
        ("Order.plain", 2),
        ("Order.decorated", 5),
    ]


def test_very_deep_code_does_not_hit_the_recursion_limit() -> None:
    source = "def f():\n    return " + "(" * 3000 + "1" + ")" * 3000 + "\n"
    assert smells_of(source) == []


# ---- classes and syntax errors ----


def test_god_class() -> None:
    source = "class Big:\n" + "    def m(self): pass\n" * 3
    by_methods = [("god-class", "3 methods, 4 lines (limits 2, 500)", "Big")]
    assert found(source, limits(max_class_methods=2)) == by_methods
    by_lines = [("god-class", "3 methods, 4 lines (limits 20, 3)", "Big")]
    assert found(source, limits(max_class_lines=3)) == by_lines
    assert smells_of(source, limits(max_class_methods=3, max_class_lines=4)) == []


def test_parse_error() -> None:
    (smell,) = smells_of("x = 1\ny = = 2\n")
    assert (smell.kind, smell.message) == ("parse-error", "syntax error near line 2")
    assert smell.line == 2


# ---- dynamic code ----


@pytest.mark.parametrize(
    ("statement", "kind"),
    [
        ('eval("x")', "eval-exec"),
        ('exec("x")', "eval-exec"),
        ('exec "x"', "eval-exec"),
        ('__import__("os")', "dynamic-import"),
        ("importlib.import_module(name)", "dynamic-import"),
        ("import_module(name)", "dynamic-import"),
        ("getattr(obj, name)()", "dynamic-call"),
    ],
)
def test_dynamic_code(statement: str, kind: str) -> None:
    (smell,) = smells_of(f"def run(obj, name):\n    pass\n    {statement}\n")
    assert (smell.kind, smell.line, smell.name) == (kind, 3, "run")
    (smell,) = smells_of(f"{statement}\n")
    assert (smell.kind, smell.line, smell.name) == (kind, 1, None)


def test_dynamic_code_in_a_method() -> None:
    (smell,) = smells_of('class A:\n    def run(self):\n        eval("x")\n')
    assert smell.name == "A.run"


@pytest.mark.parametrize("statement", ['getattr(obj, "x")', "model.eval()", "make()()"])
def test_ordinary_calls_are_not_dynamic(statement: str) -> None:
    assert smells_of(f"{statement}\n") == []


# ---- duplicates ----


def test_duplicate_code_in_two_files() -> None:
    spaced = BLOCK.replace("c = 3\n", "\n    # a comment\n    c = 3\n")
    sources = {"b.py": b"import os\n" + spaced.encode(), "a.py": b"\n" + BLOCK.encode()}
    assert duplicate_code(sources, LIMITS) == [
        Smell(
            path="b.py",
            kind="duplicate-code",
            message="6 lines repeated from a.py:2",
            line=2,
        )
    ]


def test_duplicate_code_in_one_file() -> None:
    (smell,) = duplicate_code({"a.py": (BLOCK + "x = 0\n" + BLOCK).encode()}, LIMITS)
    assert (smell.line, smell.message) == (8, "6 lines repeated from a.py:1")


def test_five_repeated_lines_are_not_a_duplicate() -> None:
    five = BLOCK.replace("f = 6\n", "")
    sources = {"a.py": (five + "x = 0\n").encode(), "b.py": (five + "y = 0\n").encode()}
    assert duplicate_code(sources, LIMITS) == []


def test_a_long_copied_block_is_one_smell() -> None:
    block = "".join(f"x{number} = {number}\n" for number in range(14))
    sources = {"a.py": f"a = 1\n{block}a = 2\n".encode(), "b.py": f"{block}b = 3\n".encode()}
    (smell,) = duplicate_code(sources, LIMITS)
    assert (smell.path, smell.line) == ("b.py", 1)
    assert smell.message == "14 lines repeated from a.py:2"


@pytest.mark.parametrize("count", [7, 8, 12, 30])
def test_equal_lines_in_a_row_are_not_a_duplicate(count: int) -> None:
    assert duplicate_code({"a.py": b"x = 1\n" * count}, LIMITS) == []


def test_a_block_copied_right_below_itself_is_a_duplicate() -> None:
    smells = duplicate_code({"a.py": (BLOCK * 3).encode()}, LIMITS)
    message = "6 lines repeated from a.py:1"
    assert [(smell.line, smell.message) for smell in smells] == [(7, message), (13, message)]


# ---- dead code ----


def test_unused_function_and_class_are_dead() -> None:
    assert dead_names({"a.py": "def unused(): pass\n\nclass Unused: pass\n"}) == [
        "unused",
        "Unused",
    ]


def test_a_second_definition_is_not_a_use() -> None:
    files = {"a.py": "def same(): pass\n", "b.py": "def same(): pass\n"}
    assert dead_names(files) == ["same", "same"]


def test_function_used_in_another_file_is_not_dead() -> None:
    files = {"a.py": "def used(): pass\n", "b.py": "import a\na.used()\n"}
    assert dead_names(files) == []


def test_names_that_are_never_dead() -> None:
    setup = 'setup(entry_points={"console_scripts": ["bill = app:run"]})\n'
    files = {
        "app.py": "def _helper(): pass\n\ndef main(): pass\n\ndef run(): pass\n",
        "setup.py": setup,
        "test_app.py": "def test_it(): pass\n",
    }
    assert dead_names(files, tests={"test_app.py"}) == []


def test_decorated_definitions_are_not_dead() -> None:
    source = "@app.route('/')\ndef index(): pass\n\n@register\nclass Plugin: pass\n"
    assert dead_names({"a.py": source}) == []


@pytest.mark.parametrize("exported", ['["api", "Api"]', "('api', 'Api')"])
def test_names_in_all_are_not_dead(exported: str) -> None:
    source = f"__all__ = {exported}\n\ndef api(): pass\n\nclass Api: pass\n\ndef other(): pass\n"
    assert dead_names({"a.py": source}) == ["other"]
    assert dead_names({"a.py": source, "b.py": "def api(): pass\n"}) == ["other", "api"]


# ---- the whole project ----


def test_project_smells_are_sorted() -> None:
    files = {
        "b.py": BLOCK + "eval(a)\n",
        "a.py": "eval(x)\n" + BLOCK + "def unused():\n    exec(a)\n    if a: pass\n",
    }
    sources = {path: text.encode() for path, text in files.items()}
    symbols = {path: extract_symbols(source, path) for path, source in sources.items()}
    settings = limits(max_complexity=1, max_function_lines=2)
    smells = project_smells(sources, symbols, set(), settings)
    assert [(smell.path, smell.line, smell.kind) for smell in smells] == [
        ("a.py", 1, "eval-exec"),
        ("a.py", 8, "complex-function"),
        ("a.py", 8, "dead-code"),
        ("a.py", 8, "long-function"),
        ("a.py", 9, "eval-exec"),
        ("b.py", 1, "duplicate-code"),
        ("b.py", 7, "eval-exec"),
    ]
