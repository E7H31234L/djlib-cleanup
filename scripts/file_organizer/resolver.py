import os
import os
from pathlib import Path
from typing import List

from .platform import mount_candidates, music_root_candidates, project_root, workspace_root


class PathResolver:
    def __init__(self) -> None:
        self.project_root = project_root("djlib-cleanup")
        self.workspace_root = workspace_root()
        self.mount_candidates = mount_candidates()

    def resolve_source(self) -> Path:
        candidates: List[Path] = []
        source_override = (PathResolver._env_path("DJLIB_SOURCE_DIR")
                           or PathResolver._env_path("DJLIB_NORMALIZED_SOURCE"))
        if source_override:
            candidates.append(source_override)

        for base in [self.workspace_root, self.project_root]:
            candidates.extend(
                [
                    base / "normalized_20260124_140444",
                    base / "input" / "normalized_files",
                    base / "normalized_files",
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

        raise FileNotFoundError("No normalized source directory found. Use --source or DJLIB_SOURCE_DIR.")

    def resolve_music_root(self) -> Path:
        for candidate in music_root_candidates():
            if candidate.exists():
                return candidate

        name_env = PathResolver._env_value("DJLIB_MUSIC_ROOT_NAMES")
        names = [n.strip() for n in (name_env or "Music,music").split(",") if n.strip()]
        for base in self.mount_candidates:
            if not base.exists():
                continue
            for name in names:
                for found in base.rglob(name):
                    if found.is_dir():
                        return found

        return self.workspace_root / "music_root"

    @staticmethod
    def _env_value(name: str) -> str:
        return str(PathResolver._env_path(name) or "")

    @staticmethod
    def _env_path(name: str) -> Path | None:
        value = os.environ.get(name)
        if not value:
            return None
        return Path(os.path.expandvars(os.path.expanduser(value)))
