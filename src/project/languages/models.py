"""Placeholder models used by the language interfaces.

Later phases fill them in (by adding).
"""

from pydantic import BaseModel


class TestInfo(BaseModel):
    """Which test framework a repo uses, and its test files."""

    __test__ = False  # tells pytest this is not a test class

    framework: str | None = None
    test_files: list[str] = []


class FileSymbols(BaseModel):
    """The functions and classes defined in one file."""

    path: str
    functions: list[str] = []
    classes: list[str] = []


class Smell(BaseModel):
    """One code smell found in a file."""

    path: str
    kind: str
    message: str = ""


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
