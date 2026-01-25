from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from .resolver import PathResolver

BATCH_SIZE_DEFAULT = 100


@dataclass(frozen=True)
class Config:
    encoding: str = "utf-8"
    batch_size: int = BATCH_SIZE_DEFAULT
    max_retries: int = 3
    quality_order: Optional[Dict[str, int]] = None
    audio_extensions: Tuple[str, ...] = (".flac", ".m4a", ".mp3", ".wav")
    buckets: Optional[Dict[str, Tuple[str, ...]]] = None
    default_preserved_tags: Optional[Dict[str, str]] = None
    source_dir: Optional[Path] = None
    target_root: Optional[Path] = None
    quarantine_root: Optional[Path] = None
    report_dir: Optional[Path] = None
    progress_file: Optional[Path] = None
    backup_root: Optional[Path] = None
    source_recursive: bool = False
    source_filter: Optional[str] = None
    backup_overwrites: bool = True

    def __post_init__(self):
        resolver = PathResolver()

        if self.quality_order is None:
            object.__setattr__(self, "quality_order", {"flac": 0, "m4a": 1, "mp3": 2})
        if self.buckets is None:
            object.__setattr__(
                self,
                "buckets",
                {
                    "A_C": ("A", "B", "C"),
                    "D_F": ("D", "E", "F"),
                    "G_L": ("G", "H", "I", "J", "K", "L"),
                    "M_R": ("M", "N", "O", "P", "Q", "R"),
                    "S_Z": ("S", "T", "U", "V", "W", "X", "Y", "Z"),
                    "_UNKNOWN": ("_", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"),
                },
            )
        if self.default_preserved_tags is None:
            object.__setattr__(self, "default_preserved_tags", {"artist": "Keep", "track": "Keep"})

        if self.source_dir is None:
            object.__setattr__(self, "source_dir", resolver.resolve_source())
        if self.target_root is None:
            object.__setattr__(self, "target_root", resolver.resolve_music_root())
        target_root = self.target_root or resolver.resolve_music_root()
        if self.quarantine_root is None:
            object.__setattr__(self, "quarantine_root", target_root / "quarantine")
        if self.backup_root is None:
            object.__setattr__(self, "backup_root", target_root / "backups")
        project_root = resolver.project_root
        if self.report_dir is None:
            object.__setattr__(
                self,
                "report_dir",
                project_root / "scripts" / "file_organizer" / "reports",
            )
        if self.progress_file is None:
            object.__setattr__(
                self,
                "progress_file",
                project_root / "scripts" / "file_organizer" / "progress.json",
            )

    def ensure_dirs(self) -> None:
        if self.report_dir:
            self.report_dir.mkdir(parents=True, exist_ok=True)
        if self.progress_file:
            self.progress_file.parent.mkdir(parents=True, exist_ok=True)
        if self.quarantine_root:
            self.quarantine_root.mkdir(parents=True, exist_ok=True)
        if self.backup_root:
            self.backup_root.mkdir(parents=True, exist_ok=True)
