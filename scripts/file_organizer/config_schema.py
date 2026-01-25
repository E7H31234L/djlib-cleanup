from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Union

from pydantic import BaseModel, Field, ValidationError


class FileOrganizerSettings(BaseModel):
    source_dir: Optional[Path] = None
    target_root: Optional[Path] = None
    quarantine_root: Optional[Path] = None
    backup_root: Optional[Path] = None
    report_dir: Optional[Path] = None
    progress_file: Optional[Path] = None
    batch_size: int = 100
    source_recursive: bool = False
    source_filter: Optional[str] = None
    backup_overwrites: bool = True
    create_archive: bool = True
    dry_run: bool = False
    preserve_tags: Union[Dict[str, str], list[str]] = Field(default_factory=dict)


class FileOrganizerConfig(BaseModel):
    file_organizer: FileOrganizerSettings = Field(default_factory=FileOrganizerSettings)


def validate_config(data: dict) -> FileOrganizerConfig:
    try:
        return FileOrganizerConfig.model_validate(data)
    except ValidationError as exc:  # pragma: no cover
        raise ValueError(str(exc)) from exc
