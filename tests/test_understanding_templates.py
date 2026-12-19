"""Tests for project.understanding.templates and the prompt templates themselves."""

import re

import pytest

from project.understanding import templates
from project.understanding.templates import load_template, render

PLACEHOLDERS = {
    "file_summary": [
        "language",
        "language_version",
        "paths",
        "code",
        "symbols",
        "dependency_summaries",
    ],
    "package_summary": ["language", "folder", "file_summaries"],
    "system_summary": ["language", "language_version", "package_summaries"],
}


@pytest.mark.parametrize("name", sorted(PLACEHOLDERS))
def test_template_loads_with_version_1(name: str) -> None:
    template = load_template(name)
    assert template.name == name
    assert template.version == 1
    assert template.key == f"{name}@v1"
    assert not template.text.startswith("<!--")


@pytest.mark.parametrize("name", sorted(PLACEHOLDERS))
def test_render_fills_every_placeholder(name: str) -> None:
    template = load_template(name)
    values = {placeholder: f"<{placeholder}>" for placeholder in PLACEHOLDERS[name]}
    text = render(template, **values)
    assert re.search(r"\$\w", text) is None
    for value in values.values():
        assert value in text


@pytest.mark.parametrize("name", sorted(PLACEHOLDERS))
def test_render_refuses_a_missing_value(name: str) -> None:
    template = load_template(name)
    values = {placeholder: "x" for placeholder in PLACEHOLDERS[name][1:]}
    with pytest.raises(KeyError):
        render(template, **values)


def test_code_with_braces_and_dollars_passes_through() -> None:
    code = 'def f(x):\n    return "${x}" + {"a": 1}["a"] + "$y"\n'
    values = {placeholder: "x" for placeholder in PLACEHOLDERS["file_summary"]}
    text = render(load_template("file_summary"), **{**values, "code": code})
    assert code in text


@pytest.mark.parametrize("name", sorted(PLACEHOLDERS))
def test_no_template_names_a_language(name: str) -> None:
    assert "python" not in load_template(name).text.lower()


def test_missing_version_line_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(templates, "read_template_file", lambda name: "Summarize $code\n")
    with pytest.raises(ValueError, match="broken.md"):
        load_template("broken")
