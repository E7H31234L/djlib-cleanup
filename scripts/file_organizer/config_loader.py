from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict

from .resolver import PathResolver
from .config_schema import FileOrganizerSettings, validate_config

import tomllib


def default_config_path() -> Path:
    resolver = PathResolver()
    return resolver.project_root / "scripts" / "file_organizer" / "config.toml"


def _default_config_template(settings: FileOrganizerSettings) -> str:
    preserve_tags = settings.preserve_tags
    tags_line = "preserve_tags = []"
    if isinstance(preserve_tags, dict) and preserve_tags:
        items = ", ".join([f"\"{k}\"" for k in preserve_tags.keys()])
        tags_line = f"preserve_tags = [{items}]"
    elif isinstance(preserve_tags, list) and preserve_tags:
        items = ", ".join([f"\"{k}\"" for k in preserve_tags])
        tags_line = f"preserve_tags = [{items}]"

    def path_value(value: Path | None) -> str:
        return f"\"{value}\"" if value else "\"/path/to/override\""

    return (
        "[file_organizer]\n"
        f"source_dir = {path_value(settings.source_dir)}\n"
        f"target_root = {path_value(settings.target_root)}\n"
        f"quarantine_root = {path_value(settings.quarantine_root)}\n"
        f"backup_root = {path_value(settings.backup_root)}\n"
        f"batch_size = {settings.batch_size}\n"
        f"source_recursive = {str(settings.source_recursive).lower()}\n"
        f"backup_overwrites = {str(settings.backup_overwrites).lower()}\n"
        f"create_archive = {str(settings.create_archive).lower()}\n"
        f"dry_run = {str(settings.dry_run).lower()}\n\n"
        "# Optional tag preservation (list or map)\n"
        f"{tags_line}\n"
    )


def _settings_from_env(settings: FileOrganizerSettings) -> FileOrganizerSettings:
    def env_path(name: str) -> Path | None:
        value = os.environ.get(name)
        if not value:
            return None
        return Path(os.path.expandvars(os.path.expanduser(value)))

    overrides = {
        "source_dir": env_path("DJLIB_SOURCE_DIR"),
        "target_root": env_path("DJLIB_MUSIC_ROOT"),
        "quarantine_root": env_path("DJLIB_QUARANTINE_ROOT"),
        "backup_root": env_path("DJLIB_BACKUP_ROOT"),
        "report_dir": env_path("DJLIB_REPORT_DIR"),
        "progress_file": env_path("DJLIB_PROGRESS_FILE"),
    }
    for key, value in overrides.items():
        if value:
            setattr(settings, key, value)
    return settings


def ensure_config_exists(config_path: Path) -> None:
    if config_path.exists():
        return

    settings = _settings_from_env(FileOrganizerSettings())
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(_default_config_template(settings), encoding="utf-8")


def load_file_organizer_config(config_path: Path) -> Dict[str, Any]:
    if not config_path:
        return {"settings": {}, "preserve_tags": {}}

    ensure_config_exists(config_path)

    with open(config_path, "rb") as handle:
        data = tomllib.load(handle)

    validated = validate_config(data)
    settings: FileOrganizerSettings = validated.file_organizer
    preserve_tags = settings.preserve_tags or {}
    if isinstance(preserve_tags, list):
        preserve_tags = {tag: "Keep" for tag in preserve_tags}

    resolved_settings = {
        "source_dir": settings.source_dir,
        "target_root": settings.target_root,
        "quarantine_root": settings.quarantine_root,
        "backup_root": settings.backup_root,
        "report_dir": settings.report_dir,
        "progress_file": settings.progress_file,
        "batch_size": settings.batch_size,
        "source_recursive": settings.source_recursive,
        "source_filter": settings.source_filter,
        "backup_overwrites": settings.backup_overwrites,
        "create_archive": settings.create_archive,
        "dry_run": settings.dry_run,
    }

    return {"settings": resolved_settings, "preserve_tags": preserve_tags}
