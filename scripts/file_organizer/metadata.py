import shutil
from pathlib import Path
from typing import Dict, Tuple

from .config import Config


class MetadataStripper:
    def __init__(self, preserve_tags: Dict[str, str], config: Config) -> None:
        self.preserve_tags = preserve_tags
        self.config = config

    def strip_to_temp(self, source: Path, temp_path: Path) -> Tuple[bool, str]:
        try:
            shutil.copy2(source, temp_path)
        except OSError as exc:
            return False, f"Copy failed: {exc}"

        if source.suffix.lower() not in self.config.audio_extensions:
            return True, "Non-audio file copied"

        try:
            from mutagen.flac import FLAC
            from mutagen.easyid3 import EasyID3
            from mutagen.mp4 import MP4
        except ImportError:
            return False, "mutagen is required for metadata stripping"

        ext = source.suffix.lower()
        try:
            if ext == ".flac":
                audio = FLAC(temp_path)
                self._strip_generic(audio)
            elif ext == ".mp3":
                audio = EasyID3(temp_path)
                self._strip_generic(audio)
            elif ext == ".m4a":
                audio = MP4(temp_path)
                self._strip_mp4(audio)
            else:
                return True, "Unsupported audio type"
            audio.save()
        except Exception as exc:
            return False, f"Metadata stripping failed: {exc}"

        return True, "Metadata stripped"

    def _strip_generic(self, audio) -> None:
        preserved = {}
        for tag, action in self.preserve_tags.items():
            if action.lower() == "keep" and tag in audio:
                try:
                    preserved[tag] = audio.get(tag)
                except Exception:
                    preserved[tag] = None

        audio.clear()
        for tag, value in preserved.items():
            if value:
                audio[tag] = value

    def _strip_mp4(self, audio) -> None:
        preserved = {}
        tag_map = {
            "artist": "\xa9ART",
            "track": "trkn",
            "album": "\xa9alb",
            "title": "\xa9nam",
            "genre": "\xa9gen",
            "year": "\xa9day",
        }
        for tag, action in self.preserve_tags.items():
            if action.lower() == "keep" and tag in tag_map:
                key = tag_map[tag]
                if key in audio:
                    preserved[key] = audio[key]

        audio.clear()
        for key, value in preserved.items():
            audio[key] = value
