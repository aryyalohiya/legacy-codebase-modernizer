"""End-to-end tests of the `project` command, through the real CLI.

They use the dummy pipeline, except where a test copies in the real pipeline.yaml.
"""

import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from project.cli import app
from tests.conftest import FIXTURES

REPO_PIPELINE = Path(__file__).parent.parent / "pipeline.yaml"
DUMMY_PIPELINE = FIXTURES / "pipelines" / "dummy.yaml"
runner = CliRunner()


@pytest.fixture(autouse=True)
def in_temp_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with the dummy pipeline and default settings."""
    shutil.copy(DUMMY_PIPELINE, tmp_path / "pipeline.yaml")
    monkeypatch.chdir(tmp_path)
    for name in ("RUNS_DIR", "PIPELINE_FILE", "STORAGE", "APPROVAL", "DELIVERY"):
        monkeypatch.delenv(name, raising=False)


def invoke(*args: str) -> Result:
    """Run `project <args>`."""
    return runner.invoke(app, list(args))


def run_id_of(result: Result) -> str:
    """The run id in a command's output."""
    match = re.search(r"Run (\d{4}-\d{2}-\d{2}-\d{3})", result.output)
    assert match, result.output
    return match.group(1)


def assert_clean_error(result: Result, message: str) -> None:
    """The command exited 1 and printed the message, without a traceback."""
    assert result.exit_code == 1, result.output
    assert message in result.output
    assert "Traceback" not in result.output
    assert isinstance(result.exception, SystemExit)


def read_json(path: Path) -> dict[str, object]:
    """Load a JSON file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_help_lists_commands() -> None:
    result = invoke("--help")
    assert result.exit_code == 0
    for command in ("run", "resume", "status", "rerun"):
        assert command in result.output


def test_full_run(tmp_path: Path) -> None:
    result = invoke("run", "anything")
    assert result.exit_code == 0, result.output
    folder = tmp_path / "runs" / run_id_of(result)
    state = read_json(folder / "run.json")
    assert state["status"] == "done"
    assert state["loop_round"] == 2
    for name in ("count.json", "loop.json", "log.jsonl"):
        assert (folder / name).exists()


def test_stage_resume_status_rerun(tmp_path: Path) -> None:
    result = invoke("run", "anything", "--stage", "dummy_count")
    assert result.exit_code == 0, result.output
    assert "stopped" in result.output
    run_id = run_id_of(result)

    result = invoke("resume", run_id)
    assert result.exit_code == 0, result.output
    assert "done" in result.output
    log = (tmp_path / "runs" / run_id / "log.jsonl").read_text(encoding="utf-8")
    count_runs = [line for line in log.splitlines() if json.loads(line)["agent"] == "dummy_count"]
    assert len(count_runs) == 1

    result = invoke("status", run_id)
    assert result.exit_code == 0, result.output
    assert re.search(r"dummy_loop\s+done", result.output)

    result = invoke("rerun", run_id, "dummy_loop")
    assert result.exit_code == 0, result.output
    assert read_json(tmp_path / "runs" / run_id / "loop.json")["attempt"] == 4


def test_resume_with_stage_stops_again() -> None:
    run_id = run_id_of(invoke("run", "anything", "--stage", "dummy_count"))
    result = invoke("resume", run_id, "--stage", "dummy_loop")
    assert result.exit_code == 0, result.output
    assert "stopped" in result.output


def test_unsafe_zip_fails_ingestion(tmp_path: Path) -> None:
    shutil.copy(REPO_PIPELINE, tmp_path / "pipeline.yaml")
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as archive:
        archive.writestr("../evil.py", "x = 1\n")
    result = invoke("run", "evil.zip")
    assert result.exit_code == 1, result.output

    result = invoke("status", run_id_of(result))
    assert re.search(r"ingestion\s+failed\s+UnsafeArchive", result.output), result.output


def test_status_of_unknown_run() -> None:
    assert_clean_error(invoke("status", "2000-01-01-001"), "No run '2000-01-01-001'")


def test_unknown_stage() -> None:
    assert_clean_error(invoke("run", "x", "--stage", "nope"), "is not an agent in the pipeline")


def test_broken_pipeline_yaml(tmp_path: Path) -> None:
    (tmp_path / "pipeline.yaml").write_text("steps: [\n", encoding="utf-8")
    assert_clean_error(invoke("run", "x"), "not valid YAML")


def test_damaged_run_json(tmp_path: Path) -> None:
    run_id = run_id_of(invoke("run", "anything"))
    (tmp_path / "runs" / run_id / "run.json").write_text("{not json", encoding="utf-8")
    assert_clean_error(invoke("status", run_id), "is damaged")


def test_unknown_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE", "s3")
    assert_clean_error(invoke("status", "2000-01-01-001"), "Unknown storage 's3'")
