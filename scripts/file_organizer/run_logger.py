from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict

from .config import Config


def _log_path(config: Config, run_id: str) -> Path:
    report_dir = config.report_dir or Path(".")
    log_dir = report_dir / "run_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / f"run_{run_id}.jsonl"


def log_run_event(config: Config, run_id: str, event: str, payload: Dict[str, Any]) -> None:
    entry = {
        "run_id": run_id,
        "event": event,
        "timestamp": time.time(),
        "payload": payload,
    }
    path = _log_path(config, run_id)
    with open(path, "a", encoding=config.encoding) as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
