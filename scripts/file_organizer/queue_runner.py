from __future__ import annotations

import os
import time
from typing import Optional

from redis import Redis
from rq import Queue

from .config import Config
from .config_loader import default_config_path, load_file_organizer_config
from .organizer import FileOrganizer
from .run_logger import log_run_event


def redis_connection() -> Redis:
    url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    return Redis.from_url(url)


def enqueue_run(dry_run_override: Optional[bool] = None) -> str:
    queue = Queue("djlib", connection=redis_connection())
    job = queue.enqueue(
        "scripts.file_organizer.queue_runner.run_job",
        dry_run_override,
        job_timeout="2h",
    )
    return job.id


def run_job(dry_run_override: Optional[bool] = None) -> None:
    config_path = default_config_path()
    config_data = load_file_organizer_config(config_path)
    settings = config_data.get("settings", {})
    preserve_from_config = config_data.get("preserve_tags", {})

    config = Config(
        batch_size=settings.get("batch_size", 100),
        source_dir=settings.get("source_dir"),
        target_root=settings.get("target_root"),
        quarantine_root=settings.get("quarantine_root"),
        report_dir=settings.get("report_dir"),
        progress_file=settings.get("progress_file"),
        backup_root=settings.get("backup_root"),
        source_recursive=bool(settings.get("source_recursive", False)),
        source_filter=settings.get("source_filter"),
        backup_overwrites=settings.get("backup_overwrites", True),
    )

    preserve_tags = dict(config.default_preserved_tags or {})
    for tag, action in preserve_from_config.items():
        cleaned = str(tag).strip().lower()
        if cleaned:
            preserve_tags[cleaned] = action

    create_archive = settings.get("create_archive", True)
    dry_run = settings.get("dry_run", False)
    if dry_run_override is not None:
        dry_run = dry_run_override

    run_id = str(int(time.time()))
    operator = os.environ.get("DJLIB_OPERATOR") or "unknown"
    log_run_event(
        config,
        run_id,
        "start",
        {
            "operator": operator,
            "dry_run": dry_run,
            "create_archive": create_archive,
            "source_dir": str(config.source_dir) if config.source_dir else None,
            "target_root": str(config.target_root) if config.target_root else None,
        },
    )

    organizer = FileOrganizer(
        config,
        preserve_tags=preserve_tags,
        create_archive=create_archive,
        dry_run=dry_run,
    )
    try:
        organizer.run()
        log_run_event(config, run_id, "complete", {"status": "ok"})
    except Exception as exc:
        log_run_event(config, run_id, "error", {"status": "error", "message": str(exc)})
        raise
