import os
from pathlib import Path
from typing import Optional


class PathResolver:
    def __init__(self) -> None:
        user = os.environ.get("USER") or "user"
        self.project_root = Path(
            os.environ.get(
                "PROJECT_ROOT",
                str(Path.home() / ".local" / "share" / "projects" / "djlib-cleanup"),
            )
        )
        self.workspace_root = Path(
            os.environ.get("WORKSPACE_ROOT", str(Path.home() / ".local" / "share" / "projects"))
        )
        self.mount_candidates = [
            Path("/media") / user,
            Path("/mnt"),
        ]

    def resolve_source(self) -> Path:
        candidates = []
        for base in [self.workspace_root, self.project_root]:
            candidates.extend(
                [
                    base / "normalized_20260124_140444",
                    base / "input" / "normalized_files",
                ]
            )

        for base in self.mount_candidates:
            if base.exists():
                for path in base.rglob("normalized_20260124_140444"):
                    if path.is_dir():
                        candidates.append(path)

        for candidate in candidates:
            if candidate.exists():
                return candidate

        raise FileNotFoundError("No normalized source directory found. Use --source.")

    def resolve_music_root(self) -> Path:
        name_env = os.environ.get("DJLIB_MUSIC_ROOT_NAMES")
        names = [n.strip() for n in (name_env or "Music,music").split(",") if n.strip()]
        for base in self.mount_candidates:
            if not base.exists():
                continue
            for name in names:
                for found in base.rglob(name):
                    if found.is_dir():
                        return found

        return self.workspace_root / "music_root"
