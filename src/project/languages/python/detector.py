"""The Python detector: is this a Python project, Python 2 or 3, and which files are tests."""

import os
import re
import warnings
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from project.ingestion.limits import count_lines
from project.languages.models import TestInfo
from project.languages.registry import register_detector

# Only these files count when working out which language a project is mainly written in.
SOURCE_EXTENSIONS = {
    *(".py", ".java", ".js", ".jsx", ".ts", ".tsx", ".php", ".rb", ".go", ".c", ".h"),
    *(".cpp", ".cc", ".hpp", ".cs", ".kt", ".scala", ".swift", ".rs", ".pl", ".m"),
}
MIN_PYTHON_SHARE = 50  # percent of source-code lines

TEST_FOLDERS = {"test", "tests", "testing"}
TEST_FILE_PATTERNS = (
    *("test_*.py", "*_test.py", "*_tests.py"),
    *("test-*.py", "*-test.py", "*-tests.py"),
    *("tests.py", "conftest.py"),
)

VERSION_FILES = {"setup.py", "setup.cfg", "pyproject.toml", "tox.ini"}

# Each is searched line by line, and only in files that Python 3 can't compile.
PYTHON_2_PATTERNS = [
    re.compile(r"^\s*print\s+[^(\s=]"),  # print "x"
    re.compile(r"except\s+[\w.]+\s*,\s*\w+\s*:"),  # except ValueError, e:
    re.compile(r"except\s*\([^)]*\)\s*,\s*\w+\s*:"),  # except (IOError, OSError), e:
    re.compile(r"^\s*raise\s+[\w.]+\s*,"),  # raise ValueError, "msg"
    re.compile(r"""^\s*exec\s+["']"""),  # exec "x = 1"
    re.compile(r"`[^`]+`"),  # `x`, the old repr(x)
    re.compile(r"<>"),  # the old !=
    re.compile(r"""\bur["']"""),  # ur"x"
    re.compile(r"\b0[0-7]+\b"),  # 0777, now 0o777
]

# Programming Language :: Python :: 3.6
CLASSIFIER = re.compile(r"Programming Language :: Python :: (\d)(?:\.(\d+))?")
# python_requires=">=3.6" (setup.py, setup.cfg) or requires-python = ">=3.6" (pyproject.toml)
REQUIRES = re.compile(r"""(?:python_requires|requires-python)["']?\s*[=:]\s*["']?([^"'\n]*)""")
# The versions a requirement starts from: 3.6 in ">=3.6,!=3.7.*,<4"
REQUIRED_VERSION = re.compile(r"(?:>=|==|~=|>)\s*(\d)(?:\.(\d+))?")
# The envlist setting in tox.ini, with the indented lines that continue it
ENVLIST = re.compile(r"^env_?list\s*=.*(?:\n[ \t]+.*)*", re.MULTILINE)
# py36, or the group in py{27,36}
TOX_ENV = re.compile(r"\bpy(\d+|\{[^}]*\})")

UNITTEST_IMPORT = re.compile(r"^\s*(?:import\s.*\bunittest|from\s+unittest)\b", re.MULTILINE)

Version = tuple[int, int | None]  # (3, 6) for "3.6", (3, None) for just "3"


class PythonDetector:
    """Recognizes Python projects, their version and their tests."""

    name = "python"

    def matches(self, files: list[Path]) -> bool:
        """Is this mainly a Python project?"""
        return python_share(files) >= MIN_PYTHON_SHARE

    def detect_version(self, files: list[Path]) -> str:
        """Return "2.7", the lowest Python 3 version the metadata names, or "3".

        Any sign of Python 2 gives "2.7", even next to Python 3 hints: the code must still run on 2.
        """
        non_test = [file for file, path in _relative_paths(files).items() if not is_test_path(path)]
        versions = _metadata_versions(non_test)
        if any(major == 2 for major, _ in versions) or _has_python_2_syntax(non_test):
            return "2.7"
        minors = [minor for major, minor in versions if major == 3 and minor is not None]
        return f"3.{min(minors)}" if minors else "3"

    def find_tests(self, files: list[Path]) -> TestInfo:
        """Which files are tests, and how are they run?"""
        tests = {
            path: file
            for file, path in _relative_paths(files).items()
            if _is_python(file) and is_test_path(path)
        }
        framework = _find_framework(files, list(tests.values()))
        return TestInfo(framework=framework, test_files=sorted(tests))


def is_test_path(relative_path: str) -> bool:
    """Tell from a path relative to the workspace (forward slashes) whether a file is a test."""
    path = PurePosixPath(relative_path)
    in_test_folder = any(folder in TEST_FOLDERS for folder in path.parts[:-1])
    return in_test_folder or any(fnmatchcase(path.name, name) for name in TEST_FILE_PATTERNS)


def python_share(files: list[Path]) -> float:
    """Return the percentage of source-code lines that are Python (0 if there are none)."""
    python_lines = 0
    all_lines = 0
    for file in files:
        if file.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        lines = count_lines(_read(file))
        all_lines += lines
        if _is_python(file):
            python_lines += lines
    return 100 * python_lines / all_lines if all_lines else 0


def _read(file: Path) -> str:
    """Read a text file. Cleanup already made it UTF-8; any odd byte left must not crash us."""
    return file.read_text(encoding="utf-8", errors="replace")


def _is_python(file: Path) -> bool:
    """Tell whether this is a .py file."""
    return file.suffix.lower() == ".py"


def _relative_paths(files: list[Path]) -> dict[Path, str]:
    """Map each file to its path relative to the deepest folder that contains all of them."""
    if not files:
        return {}  # commonpath needs at least one path
    root = os.path.commonpath([file.parent for file in files])
    return {file: file.relative_to(root).as_posix() for file in files}


def _has_python_2_syntax(files: list[Path]) -> bool:
    """Tell whether any .py file fails to compile on Python 3 and has a Python-2-only line."""
    for file in files:
        if not _is_python(file):
            continue
        text = _read(file)
        if not _compiles(text, file) and _has_python_2_line(text):
            return True
    return False


def _compiles(text: str, file: Path) -> bool:
    """Tell whether Python 3 accepts the code. It is only compiled, never run."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # old code triggers many, e.g. for "\d"
        try:
            compile(text, str(file), "exec")
        except (SyntaxError, ValueError, RecursionError, MemoryError):  # the last 2: deep nesting
            return False
    return True


def _has_python_2_line(text: str) -> bool:
    """Tell whether any line matches one of the Python-2-only patterns."""
    return any(pattern.search(line) for line in text.splitlines() for pattern in PYTHON_2_PATTERNS)


def _metadata_versions(files: list[Path]) -> list[Version]:
    """Return every Python version named in the project's metadata files."""
    versions: list[Version] = []
    for file in files:
        if file.name not in VERSION_FILES:
            continue
        text = _read(file)
        found = CLASSIFIER.findall(text)
        for requirement in REQUIRES.findall(text):
            found += REQUIRED_VERSION.findall(requirement)
        versions += [(int(major), int(minor) if minor else None) for major, minor in found]
        if file.name == "tox.ini":
            versions += _tox_versions(text)
    return versions


def _tox_versions(text: str) -> list[Version]:
    """Return the versions in tox.ini's envlist: py27 is (2, 7), py310 is (3, 10)."""
    versions: list[Version] = []
    for envlist in ENVLIST.findall(text):
        for env in TOX_ENV.findall(envlist):
            for digits in re.findall(r"\d+", env):
                versions.append((int(digits[0]), int(digits[1:]) if digits[1:] else None))
    return versions


def _find_framework(files: list[Path], test_files: list[Path]) -> str | None:
    """Return the test framework the project names, else unittest if its tests import it."""
    names = {file.name for file in files}
    metadata = "\n".join(_read(file) for file in files if _names_test_tools(file.name))
    if "pytest" in metadata or names & {"pytest.ini", "conftest.py"}:
        return "pytest"
    if re.search(r"\bnose", metadata):  # also nosetests, but not "diagnose"
        return "nose"
    if any(UNITTEST_IMPORT.search(_read(file)) for file in test_files):
        return "unittest"
    return None


def _names_test_tools(file_name: str) -> bool:
    """Tell whether this is a file where a project names the tools it needs."""
    return file_name in VERSION_FILES or fnmatchcase(file_name, "requirements*.txt")


register_detector("python", PythonDetector())
