"""Models used by the language interfaces.

TestCall, TestResult and StylePack are still placeholders: later phases fill them in.
"""

from typing import Literal

from pydantic import BaseModel

SmellKind = Literal[
    "complex-function",
    "long-function",
    "deep-nesting",
    "god-class",
    "duplicate-code",
    "dead-code",
    "eval-exec",
    "dynamic-import",
    "dynamic-call",
    "parse-error",
]


class TestInfo(BaseModel):
    """Which test framework a repo uses, and its test files."""

    __test__ = False  # tells pytest this is not a test class

    framework: str | None = None
    test_files: list[str] = []


class FunctionInfo(BaseModel):
    """One function or method."""

    name: str
    lines: tuple[int, int]  # first and last line, 1-based


class ClassInfo(BaseModel):
    """One class."""

    name: str
    bases: list[str] = []  # as written, e.g. "object", "models.Model"
    methods: list[FunctionInfo] = []
    lines: tuple[int, int]  # first and last line, 1-based


class ImportInfo(BaseModel):
    """One import statement."""

    module: str  # e.g. "app.db"; "" for "from . import x"
    names: list[str] = []  # the names after "from ... import"
    level: int = 0  # number of leading dots
    line: int


class FileSymbols(BaseModel):
    """What one file imports and defines."""

    path: str
    imports: list[ImportInfo] = []
    classes: list[ClassInfo] = []
    functions: list[FunctionInfo] = []  # top-level functions only
    has_main: bool = False  # has an if __name__ == "__main__": block
    console_scripts: dict[str, str] = {}  # only for setup.py: script name -> "module:function"
    parse_error: str | None = None  # set on syntax errors; the rest is filled in where possible


class Smell(BaseModel):
    """One code smell found in a file."""

    path: str
    kind: SmellKind
    message: str = ""
    line: int | None = None
    name: str | None = None  # the function or class it is about


class TestCall(BaseModel):
    """One call to make against the old code."""

    __test__ = False  # tells pytest this is not a test class

    function: str
    args: list[object] = []


class TestResult(BaseModel):
    """What one call returned, or the error it raised."""

    __test__ = False  # tells pytest this is not a test class

    call: TestCall
    output: object = None
    error: str | None = None


class StylePack(BaseModel):
    """The style rules for the target language."""

    name: str
    rules: list[str] = []
