"""Load the prompt templates and fill them in."""

import re
import string
from dataclasses import dataclass
from importlib import resources

TEMPLATES_PACKAGE = "project.prompts.understanding"
VERSION_LINE = re.compile(r"<!-- version: (\d+) -->")


@dataclass(frozen=True)
class PromptTemplate:
    """One prompt template: its name, its version and its text without the version line."""

    name: str  # the file name without .md, e.g. "file_summary"
    version: int  # bumped whenever the text changes, so cached answers are not reused
    text: str

    @property
    def key(self) -> str:
        """The name and version together, e.g. "file_summary@v1"."""
        return f"{self.name}@v{self.version}"


def read_template_file(name: str) -> str:
    """Read <name>.md from the templates package."""
    return resources.files(TEMPLATES_PACKAGE).joinpath(f"{name}.md").read_text(encoding="utf-8")


def load_template(name: str) -> PromptTemplate:
    """Load one template; its first line must be <!-- version: N -->."""
    first_line, _, body = read_template_file(name).partition("\n")
    match = VERSION_LINE.fullmatch(first_line.strip())
    if match is None:
        raise ValueError(f"{name}.md must start with a line like <!-- version: 1 -->")
    return PromptTemplate(name=name, version=int(match.group(1)), text=body)


def render(template: PromptTemplate, **values: str) -> str:
    """Fill in every $placeholder; a missing value raises KeyError."""
    return string.Template(template.text).substitute(**values)
