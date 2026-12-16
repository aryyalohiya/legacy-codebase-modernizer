"""Tests for project.languages.python.detector. Every project is built here, in code."""

from pathlib import Path

import pytest

import project.languages.python  # noqa: F401  (registers the detector)
from project.languages.python.detector import PythonDetector, is_test_path
from project.languages.registry import get_detector

DETECTOR = PythonDetector()
CLASSIFIER = "Programming Language :: Python :: "


def make_project(tmp_path: Path, files: dict[str, str]) -> list[Path]:
    """Create a project holding the given files and return their absolute paths."""
    paths = []
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    return paths


def setup_py(*versions: str) -> str:
    """Return a setup.py with a classifier for each version."""
    classifiers = [CLASSIFIER + version for version in versions]
    return f"from setuptools import setup\n\nsetup(classifiers={classifiers!r})\n"


# ---- matches ----


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"a.py": "x = 1\n", "pkg/b.py": "y = 2\n"}, True),
        ({"A.java": "class A {}\n", "B.java": "class B {}\n"}, False),
        ({"a.py": "x = 1\n" * 60, "b.js": "x = 1;\n" * 40}, True),
        ({"a.py": "x = 1\n" * 50, "b.js": "x = 1;\n" * 50}, True),
        ({"a.py": "x = 1\n" * 40, "b.js": "x = 1;\n" * 60}, False),
        ({"a.py": "x = 1\n", "b.txt": "words\n" * 500, "c.html": "<p>\n" * 500}, True),
        ({"notes.txt": "words\n"}, False),
        ({}, False),
    ],
    ids=["python", "java", "60-40", "50-50", "40-60", "text files", "no source", "no files"],
)
def test_matches(tmp_path: Path, files: dict[str, str], expected: bool) -> None:
    assert DETECTOR.matches(make_project(tmp_path, files)) is expected


# ---- detect_version ----


@pytest.mark.parametrize(
    "code",
    [
        'print "x"\n',
        "try:\n    pass\nexcept ValueError, e:\n    pass\n",
        "try:\n    pass\nexcept (IOError, OSError), e:\n    pass\n",
        'raise ValueError, "msg"\n',
        'exec "x = 1"\n',
        "x = 1\ny = `x`\n",
        "a = b = 1\nif a <> b:\n    pass\n",
        's = ur"x"\n',
        "n = 0777\n",
    ],
    ids=[
        "print",
        "except",
        "except tuple",
        "raise",
        "exec",
        "backticks",
        "not equal",
        "ur string",
        "octal",
    ],
)
def test_python_2_syntax(tmp_path: Path, code: str) -> None:
    files = make_project(tmp_path, {"app.py": code, "ok.py": "x = 1\n"})
    assert DETECTOR.detect_version(files) == "2.7"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"app.py": "x = 1\n"}, "3"),
        ({"app.py": "x = 1\n", "tests/test_app.py": 'print "x"\n'}, "3"),
        ({"app.py": 's = """\nprint "x"\n"""\n# print "x"\n'}, "3"),
        ({"app.py": "def broken(:\n"}, "3"),
        ({"setup.py": 'setup(python_requires=">=3.6")\n'}, "3.6"),
        ({"setup.py": 'setup(python_requires=">=2.7, !=3.0.*")\n'}, "2.7"),
        ({"pyproject.toml": '[project]\nrequires-python = ">=3.10,<4"\n'}, "3.10"),
        ({"setup.cfg": "[options]\npython_requires = >=3.8\n"}, "3.8"),
        ({"setup.py": setup_py("3", "3.7", "3.8")}, "3.7"),
        ({"setup.py": setup_py("3.9", "3.10")}, "3.9"),
        ({"setup.py": setup_py("2.7")}, "2.7"),
        ({"setup.py": setup_py("2.7", "3.6"), "app.py": "x = 1\n"}, "2.7"),
        ({"tox.ini": "[tox]\nenvlist = py35,py36\n"}, "3.5"),
        ({"tox.ini": "[tox]\nenvlist = py26,py27\n"}, "2.7"),
        ({"tox.ini": "[tox]\nenvlist =\n    py36\n    py{27,35}-django\n"}, "2.7"),
        ({"app.py": "x = 1\n", "tests/demo/setup.py": setup_py("2.7")}, "3"),
    ],
    ids=[
        "no metadata",
        "python 2 in a test only",
        "print in a string and a comment",
        "broken but not python 2",
        "python_requires",
        "python_requires from 2",
        "requires-python",
        "setup.cfg",
        "classifiers",
        "3.9 is lower than 3.10",
        "classifiers for 2 only",
        "classifiers for 2 and 3",
        "tox",
        "tox for 2 only",
        "tox on several lines",
        "metadata of a test project",
    ],
)
def test_detect_version(tmp_path: Path, files: dict[str, str], expected: str) -> None:
    project_files = make_project(tmp_path, {"README.txt": "hello\n", **files})
    assert DETECTOR.detect_version(project_files) == expected


# ---- tests and frameworks ----


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_a.py",
        "pkg/test/helpers.py",
        "test_x.py",
        "x_test.py",
        "conftest.py",
        "test-markdown.py",
        "regression-tests.py",
        "run_tests.py",
        "tests.py",
    ],
)
def test_is_test_path(path: str) -> None:
    assert is_test_path(path)


@pytest.mark.parametrize(
    "path", ["app.py", "contest.py", "latest.py", "testsuite_helper.py", "latest-version.py"]
)
def test_is_not_test_path(path: str) -> None:
    assert not is_test_path(path)


@pytest.mark.parametrize(
    ("extra", "framework"),
    [
        ({"requirements.txt": "pytest\n"}, "pytest"),
        ({"requirements-dev.txt": "nose\npytest\n"}, "pytest"),
        ({"pytest.ini": ""}, "pytest"),
        ({"setup.py": 'setup(tests_require=["nose"])\n'}, "nose"),
        ({"setup.py": 'setup(name="diagnose")\n'}, None),
        ({}, None),
    ],
)
def test_framework_from_metadata(
    tmp_path: Path, extra: dict[str, str], framework: str | None
) -> None:
    files = {"tests/test_a.py": "x = 1\n", "tests/data.txt": "1\n", "app.py": "x = 1\n", **extra}
    info = DETECTOR.find_tests(make_project(tmp_path, files))
    assert info.framework == framework
    assert info.test_files == ["tests/test_a.py"]


def test_conftest_means_pytest(tmp_path: Path) -> None:
    files = {"test_b.py": "x = 1\n", "conftest.py": "", "app.py": "x = 1\n"}
    info = DETECTOR.find_tests(make_project(tmp_path, files))
    assert info.framework == "pytest"
    assert info.test_files == ["conftest.py", "test_b.py"]


@pytest.mark.parametrize(
    "line", ["import unittest", "import os, unittest", "from unittest import TestCase"]
)
def test_unittest_from_import(tmp_path: Path, line: str) -> None:
    files = make_project(tmp_path, {"tests/test_a.py": line + "\n", "app.py": "x = 1\n"})
    assert DETECTOR.find_tests(files).framework == "unittest"


def test_no_tests(tmp_path: Path) -> None:
    info = DETECTOR.find_tests(make_project(tmp_path, {"app.py": "import unittest\n"}))
    assert info.framework is None
    assert info.test_files == []


# ---- registration ----


def test_registered() -> None:
    assert isinstance(get_detector("python"), PythonDetector)
