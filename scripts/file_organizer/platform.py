import os
import sys
from pathlib import Path
from typing import List, Optional


def platform_system() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _expand_env_path(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(value)))


def env_path(name: str) -> Optional[Path]:
    value = os.environ.get(name)
    if not value:
        return None
    return _expand_env_path(value)


def workspace_root() -> Path:
    xdg_data = env_path("XDG_DATA_HOME")
    if xdg_data:
        return xdg_data / "projects"
    return Path.home() / ".local" / "share" / "projects"


def project_root(default_name: str) -> Path:
    override = env_path("PROJECT_ROOT")
    if override:
        return override
    return workspace_root() / default_name


def music_root_candidates() -> List[Path]:
    candidates: List[Path] = []
    env_root = env_path("DJLIB_MUSIC_ROOT")
    if env_root:
        candidates.append(env_root)
    xdg_music = env_path("XDG_MUSIC_DIR")
    if xdg_music:
        candidates.append(xdg_music)

    home = Path.home()
    system = platform_system()
    if system == "windows":
        user_profile = env_path("USERPROFILE") or home
        candidates.extend([user_profile / "Music", user_profile / "Documents" / "Music"])
    elif system == "macos":
        candidates.append(home / "Music")
    else:
        candidates.append(home / "Music")

    return candidates


def mount_candidates() -> List[Path]:
    if platform_system() != "linux":
        return []
    user = os.environ.get("USER") or "user"
    return [Path("/media") / user, Path("/mnt")]
