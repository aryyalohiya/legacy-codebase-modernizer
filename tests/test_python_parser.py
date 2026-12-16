"""Tests for project.languages.python.parser."""

import pytest

from project.languages.python.parser import first_error_line, node_text, parse


def test_valid_code_has_no_errors() -> None:
    tree = parse(b"x = 1\n")
    assert not tree.root_node.has_error
    assert first_error_line(tree) is None


def test_syntax_error_gives_its_line() -> None:
    assert first_error_line(parse(b"def f(:\n    pass\n")) == 1


def test_node_text_replaces_bytes_that_are_not_utf_8() -> None:
    assert node_text(parse(b"# caf\xe9\n").root_node.children[0]) == "# caf\ufffd"


@pytest.mark.parametrize(
    "source",
    [
        'print "hello"\n',
        'exec "x = 1"\n',
        'print >>sys.stderr, "x"\n',
        "try:\n    pass\nexcept ValueError, e:\n    pass\n",
        "y = `x`\n",
        "if a <> b: pass\n",
        "n = 0777\n",
        's = ur"x"\n',
        'raise E, "m"\n',
    ],
)
def test_python_2_code_parses_without_errors(source: str) -> None:
    assert first_error_line(parse(source.encode())) is None
