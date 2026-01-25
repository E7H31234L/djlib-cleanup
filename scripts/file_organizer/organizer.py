import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import Config
from .metadata import MetadataStripper


class FileOrganizer:
    def __init__(
        self,
        config: Config,
        preserve_tags: Dict[str, str],
        create_archive: bool = True,
        dry_run: bool = False,
    ) -> None:
        self.config = config
        self.preserve_tags = preserve_tags
        self.create_archive = create_archive
        self.dry_run = dry_run
        self.progress = self._load_progress()
        self.config.ensure_dirs()

    def run(self) -> None:
        if self.create_archive:
            self._create_archive()

        groups = self._group_source_files()
        grouped_items = list(groups.items())
        total = len(grouped_items)
        processed = 0

        for batch_start in range(0, total, self.config.batch_size):
            batch = grouped_items[batch_start : batch_start + self.config.batch_size]
            for stem, files in batch:
                if stem in self.progress["processed"]:
                    continue
                self._process_group(stem, files)
                self.progress["processed"].append(stem)
                self._save_progress()
                processed += 1

            if not self._prompt_continue(processed, total):
                print("Operator stopped execution.")
                return

        self._write_report()

    def _create_archive(self) -> None:
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        target_root = self._target_root()
        archive_path = target_root / f"original_backup_stripped_{timestamp}.zip"

        if self.dry_run:
            print(f"Dry run: would create archive at {archive_path}")
            return

        stripper = MetadataStripper(self.preserve_tags, self.config)

        import tempfile
        import zipfile

        with tempfile.TemporaryDirectory(prefix="file_organizer_strip_") as temp_dir:
            temp_dir_path = Path(temp_dir)
            with zipfile.ZipFile(
                archive_path,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            ) as archive:
                for file_path in self._source_files():
                    temp_path = temp_dir_path / file_path.name
                    ok, msg = stripper.strip_to_temp(file_path, temp_path)
                    if not ok:
                        self._log_error(file_path, msg)
                        continue
                    archive.write(temp_path, arcname=file_path.name)
                    temp_path.unlink(missing_ok=True)

    def _group_source_files(self) -> Dict[str, List[Path]]:
        groups: Dict[str, List[Path]] = {}
        for file_path in self._source_files():
            key = file_path.stem.lower()
            groups.setdefault(key, []).append(file_path)
        return groups

    def _source_files(self) -> List[Path]:
        source_dir = self._source_dir()
        if self.config.source_recursive:
            files = [
                p
                for p in source_dir.rglob("*")
                if p.is_file() and p.suffix.lower() in self.config.audio_extensions
            ]
        else:
            files = [
                p
                for p in source_dir.iterdir()
                if p.is_file() and p.suffix.lower() in self.config.audio_extensions
            ]

        if self.config.source_filter:
            files = [p for p in files if self.config.source_filter in p.parts]
        return files

    def _process_group(self, stem: str, files: List[Path]) -> None:
        best_file, duplicates = self._select_best(files)

        bucket_dir = self._bucket_for_file(best_file)
        bucket_dir.mkdir(parents=True, exist_ok=True)

        existing = self._find_existing(bucket_dir, stem)
        best_candidate, to_quarantine = self._resolve_with_existing(best_file, existing)

        if best_candidate == best_file:
            self._move_file(best_file, bucket_dir / best_file.name, action="kept")
        else:
            self._move_file(best_file, self._quarantine_path(best_file.name), action="quarantined")

        for file_path in to_quarantine:
            self._move_file(file_path, self._quarantine_path(file_path.name), action="quarantined")

        for file_path in duplicates:
            self._move_file(file_path, self._quarantine_path(file_path.name), action="quarantined")

    def _select_best(self, files: List[Path]) -> Tuple[Path, List[Path]]:
        if len(files) == 1:
            return files[0], []

        ranked = sorted(files, key=self._quality_key)
        best = ranked[0]
        tied = [f for f in ranked if self._quality_key(f) == self._quality_key(best)]
        if len(tied) > 1:
            chosen = self._prompt_tie(tied)
            others = [f for f in files if f != chosen]
            return chosen, others
        return best, ranked[1:]

    def _quality_key(self, file_path: Path) -> Tuple[int, int]:
        ext = file_path.suffix.lower().lstrip(".")
        rank = (self.config.quality_order or {}).get(ext, 99)
        size = file_path.stat().st_size
        return (rank, -size)

    def _bucket_for_file(self, file_path: Path) -> Path:
        artist = self._extract_artist(file_path.stem)
        letter = self._bucket_letter(artist)

        target_root = self._target_root()
        for bucket, letters in (self.config.buckets or {}).items():
            if letter in letters:
                return target_root / bucket / letter
        return target_root / "_UNKNOWN" / letter

    def _extract_artist(self, stem: str) -> str:
        cleaned = re.sub(r"^[0-9]+[\s._-]*", "", stem)
        return cleaned.strip() or stem

    def _bucket_letter(self, artist: str) -> str:
        for ch in artist:
            if ch.isalpha():
                return ch.upper()
        return "_"

    def _find_existing(self, bucket_dir: Path, stem: str) -> List[Path]:
        matches = []
        if not bucket_dir.exists():
            return matches
        for file_path in bucket_dir.iterdir():
            if file_path.is_file() and file_path.stem.lower() == stem:
                matches.append(file_path)
        return matches

    def _resolve_with_existing(self, incoming: Path, existing: List[Path]) -> Tuple[Path, List[Path]]:
        candidates = [incoming] + existing
        best, others = self._select_best(candidates)
        return best, [f for f in others if f != incoming]

    def _move_file(self, source: Path, destination: Path, action: str) -> None:
        if self.dry_run:
            self._log_action(source, destination, action)
            return

        if destination.exists():
            if self.config.backup_overwrites and self.config.backup_root:
                backup_root = self.config.backup_root
                backup_target = self._unique_path(backup_root / destination.name)
                self.config.backup_root.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destination), str(backup_target))
                self._log_action(destination, backup_target, action="backup")
            else:
                destination = self._unique_path(destination)

        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        self._log_action(source, destination, action)

    def _unique_path(self, path: Path) -> Path:
        base = path.stem
        ext = path.suffix
        counter = 1
        candidate = path
        while candidate.exists():
            candidate = path.with_name(f"{base}_dup{counter}{ext}")
            counter += 1
        return candidate

    def _quarantine_path(self, filename: str) -> Path:
        return self._quarantine_root() / filename

    def _prompt_tie(self, files: List[Path]) -> Path:
        print("Quality tie detected. Choose file to keep:")
        for idx, file_path in enumerate(files, start=1):
            size_mb = file_path.stat().st_size / (1024 * 1024)
            print(f"{idx}. {file_path.name} ({size_mb:.2f} MB)")
        choice = input("Select number (default 1): ").strip()
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(files):
                return files[index]
        return files[0]

    def _prompt_continue(self, processed: int, total: int) -> bool:
        if processed >= total:
            return True
        response = input(f"Processed {processed}/{total}. Continue? [y/N]: ").strip().lower()
        return response == "y"

    def _load_progress(self) -> Dict[str, Any]:
        progress_file = self._progress_file()
        if not progress_file.exists():
            return {"processed": [], "errors": [], "actions": []}
        try:
            with open(progress_file, "r", encoding=self.config.encoding) as handle:
                return json.load(handle)
        except (json.JSONDecodeError, OSError):
            return {"processed": [], "errors": [], "actions": []}

    def _save_progress(self) -> None:
        progress_file = self._progress_file()
        with open(progress_file, "w", encoding=self.config.encoding) as handle:
            json.dump(self.progress, handle, indent=2, ensure_ascii=False)

    def _log_action(self, source: Path, destination: Path, action: str) -> None:
        entry = {
            "source": str(source),
            "destination": str(destination),
            "action": action,
            "timestamp": time.time(),
        }
        self.progress.setdefault("actions", []).append(entry)

    def _log_error(self, file_path: Path, message: str) -> None:
        entry = {"file": str(file_path), "message": message, "timestamp": time.time()}
        self.progress.setdefault("errors", []).append(entry)
        self._save_progress()

    def _write_report(self) -> None:
        report_dir = self._report_dir()
        report_path = report_dir / f"file_organizer_report_{int(time.time())}.json"
        summary = {
            "processed_count": len(self.progress.get("processed", [])),
            "action_count": len(self.progress.get("actions", [])),
            "error_count": len(self.progress.get("errors", [])),
        }
        report = {"summary": summary, "details": self.progress}
        with open(report_path, "w", encoding=self.config.encoding) as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
        print(f"Report written to {report_path}")

    def _source_dir(self) -> Path:
        if not self.config.source_dir:
            raise ValueError("Source directory is not configured")
        return self.config.source_dir

    def _target_root(self) -> Path:
        if not self.config.target_root:
            raise ValueError("Target root is not configured")
        return self.config.target_root

    def _quarantine_root(self) -> Path:
        if not self.config.quarantine_root:
            raise ValueError("Quarantine root is not configured")
        return self.config.quarantine_root

    def _report_dir(self) -> Path:
        if not self.config.report_dir:
            raise ValueError("Report directory is not configured")
        return self.config.report_dir

    def _progress_file(self) -> Path:
        if not self.config.progress_file:
            raise ValueError("Progress file is not configured")
        return self.config.progress_file
