"""The logging hook: for every agent, what went in, what came out, and how long it took.

Each finished or failed agent adds one JSON line to runs/<run-id>/log.jsonl, and the same
goes to Python logging.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from project.orchestrator.hooks import STAGE_FAILED, STAGE_FINISHED, Event, register_hook_factory
from project.orchestrator.run_folder import run_path
from project.plugins.interfaces import Storage

LOG_FILE = "log.jsonl"
logger = logging.getLogger("project.agents")


class LoggingHook:
    """Writes one log line for every finished or failed agent."""

    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def handle(self, event: Event) -> None:
        """Log stage_finished and stage_failed events; ignore everything else."""
        if event.name not in (STAGE_FINISHED, STAGE_FAILED):
            return
        entry: dict[str, Any] = {
            "time": datetime.now(UTC).isoformat(),
            "event": event.name,
            "agent": event.agent,
            "duration_s": round(event.data.get("duration_s", 0.0), 4),
            "input": event.data.get("input"),
            "output": event.data.get("output"),
            "error": event.error,
        }
        line = json.dumps(entry)
        logger.info(line)
        path = run_path(event.run_id, LOG_FILE)
        existing = self.storage.load(path) if self.storage.exists(path) else b""
        self.storage.save(path, existing + (line + "\n").encode("utf-8"))


@register_hook_factory
def make_logging_hook(storage: Storage) -> LoggingHook:
    """Build the logging hook for this run storage."""
    return LoggingHook(storage)
