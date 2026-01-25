#!/usr/bin/env python3
"""
Title: DJLIB Troubleshooting Runbook
Version: 0.3.0
Author: DJLIB
Last Updated: 2026-01-20

Problem Abstract:
Goal: Maintain canonical DJ library metadata and filenames.
Stakes: Prevent data loss and maintain reliable dedupe outcomes.
Primary Risk: Misidentifying duplicates or overwriting canonical tags.

Scope:
- Covers scanning, tagging, dedupe, normalization, and archive workflows.
- Excludes format conversion and network transfer issues.

Prerequisites:
- Tools: exiftool, fpcalc, ffprobe, ffmpeg, mutagen.
- Permissions: read/write on music root and quarantine path.
- Safety: dry-run before apply; ensure backups exist.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from mutagen._file import File as MutagenFile
from mutagen.aiff import AIFF
from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.id3._frames import TALB, TCON, TIT2, TPE1, TRCK
from mutagen.id3._util import ID3NoHeaderError
from mutagen.mp4 import MP4
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

TOOL_VERSION = "djlib-unified/0.3.0"

AUDIO_EXTS = {".mp3", ".m4a", ".mp4", ".flac", ".wav", ".aiff", ".aif", ".ogg"}
JUNK_EXTS = {
    ".cue",
    ".db",
    ".ini",
    ".log",
    ".m3u",
    ".m3u8",
    ".nfo",
    ".pls",
    ".sfv",
    ".txt",
    ".url",
}
JUNK_NAMES = {".ds_store", "thumbs.db"}
HISTORY_ROOT = Path("/var/tmp/djlib_history")
DEFAULT_QUARANTINE_ROOT = Path(
    os.environ.get("DJLIB_QUARANTINE", str(Path.home() / ".local" / "share" / "djlib" / "quarantine"))
)

SOP_METADATA = {
    "title": "DJLIB Troubleshooting Runbook",
    "version": TOOL_VERSION,
    "author": "DJLIB",
    "last_updated": "2026-01-20",
    "abstract": {
        "goal": "Maintain canonical DJ library metadata and filenames.",
        "stakes": "Prevent data loss and maintain reliable dedupe outcomes.",
        "risk": "Misidentifying duplicates or overwriting canonical tags.",
    },
    "scope": [
        "Scanning, tagging, dedupe, normalization, and archive workflows.",
        "Excludes format conversion and network transfer issues.",
    ],
    "prerequisites": [
        "Tools: exiftool, fpcalc, ffprobe, ffmpeg, mutagen.",
        "Permissions: read/write on music root and quarantine path.",
        "Safety: dry-run before apply; ensure backups exist.",
    ],
}

SOP_MODULES = [
    {
        "name": "Diagnostics",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "User reports incorrect tags or unexpected duplicates.",
                "action": "Collect symptoms, error codes, impact, and recent changes.",
                "decision": "IF symptoms are incomplete THEN gather missing details.",
                "fault_path": "IF details remain unclear THEN escalate to L2.",
                "rollback": "No changes made in diagnostics.",
                "evidence": "Problem statement captured in runbook.",
                "escalation": "L2",
            },
            {
                "step": 2,
                "symptom": "Library operations fail or behave unexpectedly.",
                "action": "Run automated diagnostics to validate root availability and DB health.",
                "decision": "IF diagnostics fail THEN review fault path and escalate.",
                "fault_path": "IF critical diagnostics fail twice THEN escalate to L2.",
                "rollback": "No changes made in diagnostics.",
                "evidence": "Diagnostics JSON snapshot.",
                "escalation": "L2",
            },
        ],
    },
    {
        "name": "Validation",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "Tags missing or conflicting with AcoustID.",
                "action": "Validate tags via AcoustID when available and record conflicts.",
                "decision": "IF conflicts persist THEN flag for operator review.",
                "fault_path": "IF tags cannot be read THEN skip file and log issue.",
                "rollback": "Do not write tags during validation.",
                "evidence": "Tag validation log entry.",
                "escalation": "L2",
            },
            {
                "step": 2,
                "symptom": "Missing artist/title metadata.",
                "action": "Confirm missing tags and isolate files without required metadata.",
                "decision": "IF artist/title missing THEN exclude from dedupe and log.",
                "fault_path": "IF tag store fails THEN escalate.",
                "rollback": "No changes made during isolation.",
                "evidence": "Missing tag count and file list.",
                "escalation": "L2",
            },
        ],
    },
    {
        "name": "Dedupe",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "Duplicate audio identified by filename similarity.",
                "action": "Run filename dedupe with 95% similarity and tag match rules.",
                "decision": "IF similarity <95% THEN skip pair.",
                "fault_path": "IF matching is ambiguous THEN log and skip.",
                "rollback": "Dry-run required before apply.",
                "evidence": "dedupe_filenames report.",
                "escalation": "L2",
            },
            {
                "step": 2,
                "symptom": "Duplicate track candidates within canonical tags.",
                "action": "Apply quality ranking and quarantine non-keepers.",
                "decision": "IF quality tie THEN keep largest file.",
                "fault_path": "IF move fails THEN record and stop quarantine for that file.",
                "rollback": "Restore from quarantine if misidentified.",
                "evidence": "Quarantine move log.",
                "escalation": "L2",
            },
        ],
    },
    {
        "name": "Normalization",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "Inconsistent tags or filenames.",
                "action": "Normalize tags using canonical track data.",
                "decision": "IF tag write fails THEN record and skip file.",
                "fault_path": "IF repeated failures THEN escalate.",
                "rollback": "Restore tags from backups if needed.",
                "evidence": "Tag change log entry.",
                "escalation": "L2",
            },
            {
                "step": 2,
                "symptom": "Filenames inconsistent with canonical tags.",
                "action": "Normalize filenames using canonical artist/title.",
                "decision": "IF collision occurs THEN append suffix.",
                "fault_path": "IF rename fails THEN log and skip.",
                "rollback": "Use original_path to restore.",
                "evidence": "Filename normalization log.",
                "escalation": "L2",
            },
        ],
    },
    {
        "name": "Verification",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "Post-fix validation required.",
                "action": "Verify full system health and dependent services.",
                "decision": "IF verification fails THEN escalate.",
                "fault_path": "IF verification fails twice THEN escalate to L2.",
                "rollback": "Revert to pre-change state from quarantine/backups.",
                "evidence": "Verification summary and evidence.",
                "escalation": "L2",
            },
        ],
    },
    {
        "name": "Documentation",
        "actor": "L1 Support",
        "steps": [
            {
                "step": 1,
                "symptom": "Closure requires documentation.",
                "action": "Document root cause, resolution, and prevention.",
                "decision": "IF documentation incomplete THEN revisit runbook.",
                "fault_path": "IF root cause unknown THEN mark as unknown and escalate.",
                "rollback": "N/A",
                "evidence": "Runbook entry in DB and history log.",
                "escalation": "L2",
            },
        ],
    },
]

SCHEMA_SQL = r"""
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roots (
  root_id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  label TEXT,
  added_utc INTEGER NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  consolidated_into INTEGER,
  FOREIGN KEY(consolidated_into) REFERENCES roots(root_id)
);

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  started_utc INTEGER NOT NULL,
  root_id INTEGER NOT NULL,
  workspace TEXT NOT NULL,
  run_dir TEXT,
  session_folder TEXT,
  status TEXT,
  completed_utc INTEGER,
  archived_utc INTEGER,
  tool_version TEXT NOT NULL,
  host TEXT,
  notes TEXT,
  FOREIGN KEY(root_id) REFERENCES roots(root_id)
);

CREATE TABLE IF NOT EXISTS runbooks (
  run_id TEXT NOT NULL,
  created_utc INTEGER NOT NULL,
  operator TEXT,
  problem_json TEXT,
  theories_json TEXT,
  tests_json TEXT,
  plan TEXT,
  rollback_plan TEXT,
  verification_json TEXT,
  resolution TEXT,
  category TEXT,
  escalation_level TEXT,
  escalation_notes TEXT,
  PRIMARY KEY(run_id, created_utc),
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS tracks (
  track_id INTEGER PRIMARY KEY,
  work_key TEXT NOT NULL UNIQUE,
  canonical_artist TEXT NOT NULL,
  canonical_artist_norm TEXT NOT NULL,
  canonical_title TEXT NOT NULL,
  canonical_title_norm TEXT NOT NULL,
  canonical_album TEXT,
  canonical_album_norm TEXT,
  canonical_album_artist TEXT,
  canonical_year INTEGER,
  canonical_track_no INTEGER,
  canonical_disc_no INTEGER,
  canonical_genre TEXT,
  acoustid_id TEXT,
  acoustid_score REAL,
  confidence REAL,
  last_update_utc INTEGER
);

CREATE TABLE IF NOT EXISTS files (
  file_id INTEGER PRIMARY KEY,
  root_id INTEGER NOT NULL,
  track_id INTEGER,
  path TEXT NOT NULL,
  original_path TEXT,
  partial_sig TEXT NOT NULL,
  sha256 TEXT,
  size INTEGER,
  mtime_ns INTEGER,
  ctime_ns INTEGER,
  duration_sec REAL,
  codec TEXT,
  bitrate INTEGER,
  sample_rate INTEGER,
  status TEXT NOT NULL DEFAULT 'active',
  first_seen_utc INTEGER,
  last_seen_utc INTEGER,
  last_seen_run_id TEXT,
  keep_flag INTEGER DEFAULT 0,
  quality_score REAL,
  quarantine_path TEXT,
  FOREIGN KEY(root_id) REFERENCES roots(root_id),
  FOREIGN KEY(track_id) REFERENCES tracks(track_id),
  UNIQUE(root_id, path)
);

CREATE INDEX IF NOT EXISTS idx_files_status ON files(status);
CREATE INDEX IF NOT EXISTS idx_files_partial_sig ON files(partial_sig);
CREATE INDEX IF NOT EXISTS idx_files_track_id ON files(track_id);
CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256);

CREATE INDEX IF NOT EXISTS idx_tracks_artist_title_norm ON tracks(canonical_artist_norm, canonical_title_norm);
CREATE INDEX IF NOT EXISTS idx_tracks_title_norm ON tracks(canonical_title_norm);

CREATE TABLE IF NOT EXISTS file_tags (
  file_id INTEGER PRIMARY KEY,
  artist TEXT,
  title TEXT,
  album TEXT,
  album_artist TEXT,
  track_no INTEGER,
  disc_no INTEGER,
  year INTEGER,
  genre TEXT,
  compilation INTEGER,
  tag_json TEXT,
  fp_duration REAL,
  fp_fingerprint TEXT,
  acoustid_id TEXT,
  acoustid_score REAL,
  acoustid_artist TEXT,
  acoustid_title TEXT,
  acoustid_album TEXT,
  acoustid_json TEXT,
  mb_artist_id TEXT,
  mb_recording_id TEXT,
  mb_release_group_id TEXT,
  mb_artist_ids TEXT,
  mb_recording_ids TEXT,
  mb_release_group_ids TEXT,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_file_tags_acoustid_id ON file_tags(acoustid_id);

CREATE TABLE IF NOT EXISTS tags (
  file_id INTEGER PRIMARY KEY,
  artist TEXT,
  album TEXT,
  title TEXT,
  tracknumber TEXT,
  genre TEXT,
  bpm_tag TEXT,
  key_tag TEXT,
  mb_recording_id TEXT,
  tags_hash TEXT,
  updated_utc INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tags_hash ON tags(tags_hash);

CREATE TABLE IF NOT EXISTS artist_aliases (
  alias_id INTEGER PRIMARY KEY,
  canonical_artist TEXT NOT NULL,
  canonical_artist_norm TEXT NOT NULL,
  alias_artist TEXT NOT NULL,
  alias_artist_norm TEXT NOT NULL,
  approved_by TEXT,
  approved_utc INTEGER,
  notes TEXT,
  UNIQUE(canonical_artist_norm, alias_artist_norm)
);

CREATE INDEX IF NOT EXISTS idx_artist_aliases_alias_norm ON artist_aliases(alias_artist_norm);
CREATE INDEX IF NOT EXISTS idx_artist_aliases_canonical_norm ON artist_aliases(canonical_artist_norm);

CREATE TABLE IF NOT EXISTS probes (
  file_id INTEGER PRIMARY KEY,
  ffprobe_utc INTEGER,
  ffprobe_stderr TEXT,
  ffprobe_json TEXT,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS analysis (
  file_id INTEGER PRIMARY KEY,
  analyze_utc INTEGER,
  bpm REAL,
  bpm_conf REAL,
  key_text TEXT,
  camelot TEXT,
  key_conf REAL,
  energy REAL,
  energy_conf REAL,
  tool_id TEXT,
  tool_version TEXT,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS repair_state (
  file_id INTEGER PRIMARY KEY,
  last_seen_utc INTEGER,
  ffprobe_stderr TEXT,
  ffprobe_json TEXT,
  candidate_issues TEXT,
  candidate_severity TEXT,
  candidate_action TEXT,
  validate_ok INTEGER,
  validate_stderr TEXT,
  validate_utc INTEGER,
  validate_cache_key TEXT,
  remux_applied INTEGER,
  remux_backup_path TEXT,
  remux_utc INTEGER,
  remux_detail TEXT,
  last_update_utc INTEGER
);

CREATE TABLE IF NOT EXISTS tag_writes (
  file_id INTEGER,
  write_utc INTEGER,
  tag_version TEXT,
  wrote_ok INTEGER,
  detail TEXT,
  PRIMARY KEY(file_id, write_utc),
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  utc INTEGER NOT NULL,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  detail TEXT,
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id);
CREATE INDEX IF NOT EXISTS idx_events_utc ON events(utc);

CREATE TABLE IF NOT EXISTS duplicates (
  track_id INTEGER,
  file_id INTEGER,
  reason TEXT,
  score REAL,
  primary_flag INTEGER DEFAULT 0,
  PRIMARY KEY(track_id, file_id),
  FOREIGN KEY(track_id) REFERENCES tracks(track_id) ON DELETE CASCADE,
  FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS acoustid_cache (
  fingerprint TEXT PRIMARY KEY,
  duration REAL,
  acoustid_id TEXT,
  acoustid_score REAL,
  acoustid_artist TEXT,
  acoustid_title TEXT,
  acoustid_album TEXT,
  acoustid_json TEXT,
  mb_artist_id TEXT,
  mb_recording_id TEXT,
  mb_release_group_id TEXT,
  mb_artist_ids TEXT,
  mb_recording_ids TEXT,
  mb_release_group_ids TEXT,
  last_lookup_utc INTEGER
);
"""

# ----------------------------
# Workspace + paths
# ----------------------------

def xdg_state_home() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state")))


def xdg_data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share")))


def default_workspace() -> Path:
    return xdg_state_home() / "djlib"


def default_db_path() -> Path:
    return xdg_data_home() / "djlib" / "manifest.sqlite"


def utc_now() -> int:
    return int(time.time())


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def history_root() -> Path:
    return HISTORY_ROOT


def run_id_default() -> str:
    return time.strftime("%Y%m%d_%H%M%S") + "_" + hashlib.sha1(os.urandom(16)).hexdigest()[:8]


def run_base_dir(workspace: Path) -> Path:
    return ensure_dir(workspace / "runs")


def run_dir(workspace: Path, run_id: str) -> Path:
    return ensure_dir(run_base_dir(workspace) / f"djlib_{run_id}")


def run_logs_dir(run_path: Path) -> Path:
    return ensure_dir(run_path / "logs")


def run_changes_dir(run_path: Path) -> Path:
    return ensure_dir(run_path / "changes")


def run_repairs_dir(run_path: Path) -> Path:
    return ensure_dir(run_path / "repairs")


def tag_change_log_path(run_path: Path) -> Path:
    return run_changes_dir(run_path) / "tag_changes.jsonl"


def dedupe_filenames_report_path(run_path: Path) -> Path:
    return run_changes_dir(run_path) / "dedupe_filenames.jsonl"


def session_meta_path(run_path: Path) -> Path:
    return run_path / "session.json"


def load_session_meta(run_path: Path) -> Optional[Dict[str, Any]]:
    path = session_meta_path(run_path)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except Exception:
        return None


def save_session_meta(run_path: Path, data: Dict[str, Any]) -> None:
    path = session_meta_path(run_path)
    with path.open("w", encoding="utf-8") as fp:
        json.dump(data, fp, indent=2, ensure_ascii=True)


def update_session_meta(run_path: Path, updates: Dict[str, Any]) -> Dict[str, Any]:
    meta = load_session_meta(run_path) or {}
    meta.update(updates)
    save_session_meta(run_path, meta)
    return meta


def run_id_from_dir(run_path: Path) -> Optional[str]:
    name = run_path.name
    if name.startswith("djlib_"):
        return name[len("djlib_") :]
    return None


def list_run_dirs(workspace: Path) -> List[Path]:
    base = run_base_dir(workspace)
    if not base.exists():
        return []
    return sorted(
        (p for p in base.iterdir() if p.is_dir() and p.name.startswith("djlib_")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def latest_run_dir(workspace: Path) -> Optional[Path]:
    runs = list_run_dirs(workspace)
    return runs[0] if runs else None


def resolve_paths(args: argparse.Namespace) -> Dict[str, Path]:
    ws = Path(args.workspace).expanduser().resolve() if args.workspace else default_workspace()
    db = Path(args.db).expanduser().resolve() if args.db else default_db_path()
    ensure_dir(ws)
    ensure_dir(db.parent)
    run_base_dir(ws)
    ensure_dir(ws / "checkpoints")
    ensure_dir(ws / "quarantine")
    return {"workspace": ws, "db": db}


def default_log_path(workspace: Path, cmd: str, run_id: str) -> Path:
    run_path = run_dir(workspace, run_id)
    return run_logs_dir(run_path) / f"{cmd}.jsonl"


def jlog(fp, obj: Dict[str, Any]) -> None:
    fp.write(json.dumps(obj, ensure_ascii=True) + "\n")
    fp.flush()


@dataclass
class LogConfig:
    verbose: bool = False
    quiet: bool = False
    progress_every: int = 500
    progress_seconds: float = 10.0


LOG = LogConfig()


def log_info(msg: str) -> None:
    if not LOG.quiet:
        print(msg, file=sys.stderr)


def _format_duration_local(seconds: Optional[float]) -> Optional[str]:
    if seconds is None:
        return None
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}h{mins:02d}m"
    if mins:
        return f"{mins}m{secs:02d}s"
    return f"{secs}s"


class ProgressReporter:
    def __init__(self, phase: str, done_label: str, logfp, total: Optional[int] = None) -> None:
        self.phase = phase
        self.done_label = done_label
        self.logfp = logfp
        self.total = total
        self.start_time = time.monotonic()
        self.last_emit_time = self.start_time
        self.last_emit_count = 0
        if not LOG.quiet:
            total_note = f" ({total} items)" if total is not None else ""
            log_info(f"{phase}: start{total_note}")

    def _should_emit(self, done: int, now: float) -> bool:
        if done <= 0:
            return False
        if done - self.last_emit_count >= max(1, LOG.progress_every):
            return True
        if now - self.last_emit_time >= max(1.0, LOG.progress_seconds):
            return True
        return False

    def update(self, done: int, last_path: Optional[Path] = None) -> None:
        now = time.monotonic()
        if not self._should_emit(done, now):
            return
        elapsed = now - self.start_time
        rate = float(done) / elapsed if elapsed > 0 else 0.0
        remaining = None
        eta_sec = None
        if self.total is not None:
            remaining = max(0, int(self.total) - int(done))
            eta_sec = float(remaining) / rate if rate > 0 else None
        payload: Dict[str, Any] = {
            self.done_label: done,
            "elapsed_sec": round(elapsed, 3),
            "rate": round(rate, 3),
        }
        if self.total is not None:
            payload["total"] = self.total
            payload["remaining"] = remaining
        if eta_sec is not None:
            payload["eta_sec"] = round(eta_sec, 1)
        if last_path is not None and LOG.verbose:
            payload["last_path"] = str(last_path)
        jlog(self.logfp, {f"{self.phase}_progress": payload})

        if not LOG.quiet:
            eta_note = _format_duration_local(eta_sec)
            elapsed_note = _format_duration_local(elapsed)
            total_note = f"/{self.total}" if self.total is not None else ""
            msg = f"{self.phase}: {done}{total_note}"
            parts = []
            if elapsed_note:
                parts.append(f"elapsed {elapsed_note}")
            if rate > 0:
                parts.append(f"rate {rate:.1f}/s")
            if eta_note:
                parts.append(f"eta {eta_note}")
            if parts:
                msg = f"{msg} ({', '.join(parts)})"
            if LOG.verbose and last_path is not None:
                msg = f"{msg} last={last_path}"
            log_info(msg)

        self.last_emit_time = now
        self.last_emit_count = done

    def finish(self, done: int, extra: Optional[Dict[str, Any]] = None) -> None:
        elapsed = time.monotonic() - self.start_time
        payload: Dict[str, Any] = {
            self.done_label: done,
            "elapsed_sec": round(elapsed, 3),
        }
        if extra:
            payload.update(extra)
        jlog(self.logfp, {self.phase: payload})
        if not LOG.quiet:
            elapsed_note = _format_duration_local(elapsed)
            total_note = f"/{self.total}" if self.total is not None else ""
            suffix = f" in {elapsed_note}" if elapsed_note else ""
            log_info(f"{self.phase}: done {done}{total_note}{suffix}")


def die(msg: str, code: int = 2) -> None:
    raise SystemExit(msg)

# ----------------------------
# Subprocess helpers
# ----------------------------

@dataclass
class ProcResult:
    cmd: List[str]
    returncode: int
    stdout: str
    stderr: str


def run_capture(cmd: List[str]) -> ProcResult:
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return ProcResult(cmd=cmd, returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)

# ----------------------------
# DB + migrations
# ----------------------------

def table_exists(con: sqlite3.Connection, name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def has_column(con: sqlite3.Connection, table: str, column: str) -> bool:
    cols = con.execute(f"PRAGMA table_info({table})").fetchall()
    return any(col[1] == column for col in cols)


def has_unique_index(con: sqlite3.Connection, table: str, columns: Tuple[str, ...]) -> bool:
    indexes = con.execute(f"PRAGMA index_list({table})").fetchall()
    for idx in indexes:
        if not idx[2]:
            continue
        idx_name = idx[1]
        idx_cols = con.execute(f"PRAGMA index_info({idx_name})").fetchall()
        names = tuple(col[2] for col in idx_cols)
        if names == columns:
            return True
    return False


def has_index(con: sqlite3.Connection, table: str, index_name: str) -> bool:
    indexes = con.execute(f"PRAGMA index_list({table})").fetchall()
    return any(idx[1] == index_name for idx in indexes)


def rebuild_files_table_without_global_unique(con: sqlite3.Connection) -> None:
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='files'"
    ).fetchone()
    if not row or not row[0]:
        return
    create_sql = row[0]
    create_sql = re.sub(
        r"\bpath\s+TEXT\s+NOT\s+NULL\s+UNIQUE\b",
        "path TEXT NOT NULL",
        create_sql,
        flags=re.IGNORECASE,
    )
    create_sql = re.sub(
        r"\bpath\s+TEXT\s+UNIQUE\b",
        "path TEXT",
        create_sql,
        flags=re.IGNORECASE,
    )
    create_sql = re.sub(r",\s*UNIQUE\s*\(path\)", "", create_sql, flags=re.IGNORECASE)
    create_sql = create_sql.replace("CREATE TABLE files", "CREATE TABLE files_new")

    cols = [col[1] for col in con.execute("PRAGMA table_info(files)").fetchall()]
    col_list = ", ".join(cols)
    con.execute("BEGIN")
    try:
        con.execute("DROP TABLE IF EXISTS files_new")
        con.execute(create_sql)
        con.execute(f"INSERT INTO files_new({col_list}) SELECT {col_list} FROM files")
        con.execute("DROP TABLE files")
        con.execute("ALTER TABLE files_new RENAME TO files")
        con.commit()
    except Exception:
        con.execute("ROLLBACK")
        raise


def apply_migrations(con: sqlite3.Connection) -> None:
    if table_exists(con, "files") and has_unique_index(con, "files", ("path",)):
        rebuild_files_table_without_global_unique(con)
    if table_exists(con, "files") and not has_column(con, "files", "track_id"):
        con.execute("ALTER TABLE files ADD COLUMN track_id INTEGER")
    if table_exists(con, "files") and not has_column(con, "files", "root_id"):
        con.execute("ALTER TABLE files ADD COLUMN root_id INTEGER")
    if table_exists(con, "files") and not has_column(con, "files", "original_path"):
        con.execute("ALTER TABLE files ADD COLUMN original_path TEXT")
    if table_exists(con, "files") and not has_column(con, "files", "first_seen_utc"):
        con.execute("ALTER TABLE files ADD COLUMN first_seen_utc INTEGER")
    if table_exists(con, "files") and not has_column(con, "files", "last_seen_utc"):
        con.execute("ALTER TABLE files ADD COLUMN last_seen_utc INTEGER")
    if table_exists(con, "files") and not has_column(con, "files", "last_seen_run_id"):
        con.execute("ALTER TABLE files ADD COLUMN last_seen_run_id TEXT")
    if table_exists(con, "files") and not has_column(con, "files", "keep_flag"):
        con.execute("ALTER TABLE files ADD COLUMN keep_flag INTEGER DEFAULT 0")
    if table_exists(con, "files") and not has_column(con, "files", "quality_score"):
        con.execute("ALTER TABLE files ADD COLUMN quality_score REAL")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_artist_id"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_artist_id TEXT")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_recording_id"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_recording_id TEXT")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_release_group_id"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_release_group_id TEXT")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_artist_ids"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_artist_ids TEXT")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_recording_ids"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_recording_ids TEXT")
    if table_exists(con, "file_tags") and not has_column(con, "file_tags", "mb_release_group_ids"):
        con.execute("ALTER TABLE file_tags ADD COLUMN mb_release_group_ids TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_artist_id"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_artist_id TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_recording_id"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_recording_id TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_release_group_id"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_release_group_id TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_artist_ids"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_artist_ids TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_recording_ids"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_recording_ids TEXT")
    if table_exists(con, "acoustid_cache") and not has_column(con, "acoustid_cache", "mb_release_group_ids"):
        con.execute("ALTER TABLE acoustid_cache ADD COLUMN mb_release_group_ids TEXT")
    if table_exists(con, "files") and not has_column(con, "files", "quarantine_path"):
        con.execute("ALTER TABLE files ADD COLUMN quarantine_path TEXT")
    if table_exists(con, "files") and not has_unique_index(con, "files", ("root_id", "path")):
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_files_root_path ON files(root_id, path)")
    if table_exists(con, "files") and not has_index(con, "files", "idx_files_sha256"):
        con.execute("CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256)")
    if table_exists(con, "runs") and not has_column(con, "runs", "run_dir"):
        con.execute("ALTER TABLE runs ADD COLUMN run_dir TEXT")
    if table_exists(con, "runs") and not has_column(con, "runs", "session_folder"):
        con.execute("ALTER TABLE runs ADD COLUMN session_folder TEXT")
    if table_exists(con, "runs") and not has_column(con, "runs", "status"):
        con.execute("ALTER TABLE runs ADD COLUMN status TEXT")
    if table_exists(con, "runs") and not has_column(con, "runs", "completed_utc"):
        con.execute("ALTER TABLE runs ADD COLUMN completed_utc INTEGER")
    if table_exists(con, "runs") and not has_column(con, "runs", "archived_utc"):
        con.execute("ALTER TABLE runs ADD COLUMN archived_utc INTEGER")
    if table_exists(con, "runs") and not has_column(con, "runs", "root_id"):
        con.execute("ALTER TABLE runs ADD COLUMN root_id INTEGER")
    if table_exists(con, "tracks") and not has_column(con, "tracks", "canonical_artist_norm"):
        con.execute("ALTER TABLE tracks ADD COLUMN canonical_artist_norm TEXT")
    if table_exists(con, "tracks") and not has_column(con, "tracks", "canonical_title_norm"):
        con.execute("ALTER TABLE tracks ADD COLUMN canonical_title_norm TEXT")
    if table_exists(con, "tracks") and not has_column(con, "tracks", "canonical_album_norm"):
        con.execute("ALTER TABLE tracks ADD COLUMN canonical_album_norm TEXT")
    if table_exists(con, "tracks") and not has_column(con, "tracks", "acoustid_id"):
        con.execute("ALTER TABLE tracks ADD COLUMN acoustid_id TEXT")
    if table_exists(con, "tracks") and not has_column(con, "tracks", "acoustid_score"):
        con.execute("ALTER TABLE tracks ADD COLUMN acoustid_score REAL")
    if table_exists(con, "file_tags") and not has_index(con, "file_tags", "idx_file_tags_acoustid_id"):
        con.execute("CREATE INDEX IF NOT EXISTS idx_file_tags_acoustid_id ON file_tags(acoustid_id)")
    if not table_exists(con, "tags"):
        con.execute(
            """
            CREATE TABLE tags (
              file_id INTEGER PRIMARY KEY,
              artist TEXT,
              album TEXT,
              title TEXT,
              tracknumber TEXT,
              genre TEXT,
              bpm_tag TEXT,
              key_tag TEXT,
              mb_recording_id TEXT,
              tags_hash TEXT,
              updated_utc INTEGER NOT NULL
            )
            """
        )
        con.execute("CREATE INDEX IF NOT EXISTS idx_tags_hash ON tags(tags_hash)")
    if not table_exists(con, "repair_state"):
        con.execute(
            """
            CREATE TABLE repair_state (
              file_id INTEGER PRIMARY KEY,
              last_seen_utc INTEGER,
              ffprobe_stderr TEXT,
              ffprobe_json TEXT,
              candidate_issues TEXT,
              candidate_severity TEXT,
              candidate_action TEXT,
              validate_ok INTEGER,
              validate_stderr TEXT,
              validate_utc INTEGER,
              validate_cache_key TEXT,
              remux_applied INTEGER,
              remux_backup_path TEXT,
              remux_utc INTEGER,
              remux_detail TEXT,
              last_update_utc INTEGER
            )
            """
        )
    if not table_exists(con, "events"):
        con.execute(
            """
            CREATE TABLE events (
              event_id INTEGER PRIMARY KEY AUTOINCREMENT,
              run_id TEXT NOT NULL,
              utc INTEGER NOT NULL,
              kind TEXT NOT NULL,
              path TEXT NOT NULL,
              detail TEXT,
              FOREIGN KEY(run_id) REFERENCES runs(run_id)
            )
            """
        )
    if table_exists(con, "events") and not has_index(con, "events", "idx_events_run_id"):
        con.execute("CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id)")
    if table_exists(con, "events") and not has_index(con, "events", "idx_events_utc"):
        con.execute("CREATE INDEX IF NOT EXISTS idx_events_utc ON events(utc)")
    if table_exists(con, "duplicates") and not has_column(con, "duplicates", "track_id"):
        con.execute("ALTER TABLE duplicates RENAME TO duplicates_old")
        con.execute(
            """
            CREATE TABLE duplicates (
              track_id INTEGER,
              file_id INTEGER,
              reason TEXT,
              score REAL,
              primary_flag INTEGER DEFAULT 0,
              PRIMARY KEY(track_id, file_id),
              FOREIGN KEY(track_id) REFERENCES tracks(track_id) ON DELETE CASCADE,
              FOREIGN KEY(file_id) REFERENCES files(file_id) ON DELETE CASCADE
            )
            """
        )
        con.execute(
            """
            INSERT INTO duplicates(track_id, file_id, reason, score, primary_flag)
            SELECT f.track_id, d.file_id, d.reason, d.score, d.primary_flag
            FROM duplicates_old d
            JOIN files f ON f.file_id = d.file_id
            WHERE f.track_id IS NOT NULL
            """
        )
        con.execute("DROP TABLE duplicates_old")
    con.executescript(SCHEMA_SQL)
    if table_exists(con, "tracks"):
        rows = con.execute(
            "SELECT track_id, canonical_artist, canonical_title, canonical_album FROM tracks"
        ).fetchall()
        for row in rows:
            con.execute(
                """
                UPDATE tracks
                SET canonical_artist_norm=?, canonical_title_norm=?, canonical_album_norm=?
                WHERE track_id=?
                """,
                (
                    normalize_text(row["canonical_artist"]),
                    normalize_title_for_key(row["canonical_title"]),
                    normalize_text(row["canonical_album"]),
                    int(row["track_id"]),
                ),
            )
    if table_exists(con, "runs") and has_column(con, "runs", "music_root") and has_column(con, "runs", "root_id"):
        con.execute(
            """
            UPDATE runs
            SET root_id = (
              SELECT root_id FROM roots WHERE roots.path = runs.music_root
            )
            WHERE root_id IS NULL AND music_root IS NOT NULL
            """
        )
    con.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, applied_utc) VALUES (3, datetime('now'))"
    )
    con.commit()


def connect_db(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON;")
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA synchronous=NORMAL;")
    con.execute("PRAGMA busy_timeout=5000;")
    apply_migrations(con)
    return con


def connect_db_readonly(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON;")
    con.execute("PRAGMA busy_timeout=5000;")
    con.execute("PRAGMA query_only=ON;")
    return con

# ----------------------------
# Roots
# ----------------------------

def get_or_create_root(con: sqlite3.Connection, root_path: Path, label: Optional[str]) -> sqlite3.Row:
    path = str(root_path)
    row = con.execute("SELECT * FROM roots WHERE path=?", (path,)).fetchone()
    if row:
        return row
    con.execute(
        "INSERT INTO roots(path, label, added_utc, active) VALUES(?,?,?,1)",
        (path, label, utc_now()),
    )
    con.commit()
    return con.execute("SELECT * FROM roots WHERE path=?", (path,)).fetchone()

# ----------------------------
# File scanning and probing
# ----------------------------

def is_audio(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() in AUDIO_EXTS


def ffprobe(path: Path) -> Tuple[str, str]:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_format", "-show_streams",
        "-print_format", "json",
        str(path),
    ]
    pr = run_capture(cmd)
    return pr.stdout, pr.stderr


def keyfinder_key(path: Path) -> Optional[str]:
    if shutil.which("keyfinder-cli") is None:
        return None
    pr = run_capture(["keyfinder-cli", "-q", str(path)])
    output = (pr.stdout or "").strip()
    if not output:
        return None
    return output.splitlines()[-1].strip()


def camelot_from_key(key_text: Optional[str]) -> Optional[str]:
    if not key_text:
        return None
    mapping = {
        "C": "8B",
        "G": "9B",
        "D": "10B",
        "A": "11B",
        "E": "12B",
        "B": "1B",
        "F#": "2B",
        "Gb": "2B",
        "Db": "3B",
        "C#": "3B",
        "Ab": "4B",
        "G#": "4B",
        "Eb": "5B",
        "D#": "5B",
        "Bb": "6B",
        "A#": "6B",
        "F": "7B",
        "Am": "8A",
        "Em": "9A",
        "Bm": "10A",
        "F#m": "11A",
        "Gbm": "11A",
        "C#m": "12A",
        "Dbm": "12A",
        "G#m": "1A",
        "Abm": "1A",
        "D#m": "2A",
        "Ebm": "2A",
        "A#m": "3A",
        "Bbm": "3A",
        "Fm": "4A",
        "Cm": "5A",
        "Gm": "6A",
        "Dm": "7A",
    }
    return mapping.get(key_text)


def essentia_analyze(path: Path) -> Dict[str, Any]:
    tool = None
    for candidate in ("essentia_streaming_extractor_music", "essentia_streaming_extractor"):
        if shutil.which(candidate):
            tool = candidate
            break
    if not tool:
        return {}

    with tempfile.TemporaryDirectory(prefix="djlib_essentia_") as temp_dir:
        output_path = Path(temp_dir) / "analysis.json"
        cmd = [tool, str(path), str(output_path)]
        pr = run_capture(cmd)
        if pr.returncode != 0 or not output_path.exists():
            return {}
        try:
            data = json.loads(output_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    bpm = None
    bpm_conf = None
    energy = None
    energy_conf = None
    rhythm = data.get("rhythm") or {}
    lowlevel = data.get("lowlevel") or {}

    bpm = rhythm.get("bpm")
    bpm_conf = rhythm.get("bpm_confidence")

    if isinstance(lowlevel.get("spectral_energy"), dict):
        energy = lowlevel.get("spectral_energy", {}).get("mean")
    if energy is None:
        energy = lowlevel.get("average_loudness")

    return {
        "bpm": bpm,
        "bpm_conf": bpm_conf,
        "energy": energy,
        "energy_conf": energy_conf,
        "tool_id": tool,
    }


def parse_probe_min(ffprobe_json: str) -> Dict[str, Any]:
    try:
        obj = json.loads(ffprobe_json)
    except Exception:
        return {}
    fmt = obj.get("format", {}) or {}
    streams = obj.get("streams", []) or []
    audio = None
    for s in streams:
        if s.get("codec_type") == "audio":
            audio = s
            break
    duration = fmt.get("duration")
    bitrate = fmt.get("bit_rate")
    sample_rate = audio.get("sample_rate") if audio else None
    out = {
        "duration_sec": float(duration) if duration is not None else None,
        "codec": audio.get("codec_name") if audio else None,
        "bitrate": int(bitrate) if bitrate is not None else None,
        "sample_rate": int(sample_rate) if sample_rate is not None else None,
    }
    return out


def probe_and_update(
    con: sqlite3.Connection,
    file_id: int,
    path: Path,
) -> Tuple[str, Dict[str, Any]]:
    out, err = ffprobe(path)
    mins = parse_probe_min(out)
    st = path.stat()
    sig = partial_sig(path, st.st_size, mins.get("duration_sec"), mins.get("codec"), mins.get("sample_rate"))
    con.execute(
        """
        INSERT INTO probes(file_id, ffprobe_utc, ffprobe_stderr, ffprobe_json)
        VALUES(?,?,?,?)
        ON CONFLICT(file_id) DO UPDATE SET
          ffprobe_utc=excluded.ffprobe_utc,
          ffprobe_stderr=excluded.ffprobe_stderr,
          ffprobe_json=excluded.ffprobe_json
        """,
        (file_id, utc_now(), err, out),
    )
    con.execute(
        """
        UPDATE files
        SET size=?, mtime_ns=?, ctime_ns=?, duration_sec=?, codec=?, bitrate=?, sample_rate=?, partial_sig=?
        WHERE file_id=?
        """,
        (
            st.st_size,
            getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)),
            getattr(st, "st_ctime_ns", None),
            mins.get("duration_sec"),
            mins.get("codec"),
            mins.get("bitrate"),
            mins.get("sample_rate"),
            sig,
            file_id,
        ),
    )
    return err, mins


def remux_audio(path: Path, rel: Path, run_path: Path) -> Tuple[bool, Optional[Path], Optional[str]]:
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            delete=False,
            suffix=path.suffix,
            dir=str(path.parent),
        ) as fp:
            tmp_path = Path(fp.name)
        pr = run_capture(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0",
                "-c",
                "copy",
                "-y",
                str(tmp_path),
            ]
        )
        if pr.returncode != 0:
            detail = (pr.stderr or pr.stdout or "").strip() or None
            if tmp_path.exists():
                tmp_path.unlink()
            return False, None, detail
        backup_root = run_repairs_dir(run_path)
        backup_path = unique_quarantine_path(backup_root / rel)
        ensure_dir(backup_path.parent)
        shutil.move(str(path), str(backup_path))
        shutil.move(str(tmp_path), str(path))
        return True, backup_path, None
    except Exception as exc:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink()
        return False, None, repr(exc)


def partial_sig(path: Path, size: int, duration_sec: Optional[float], codec: Optional[str], sample_rate: Optional[int]) -> str:
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    h.update(str(duration_sec or "").encode("utf-8"))
    h.update(str(codec or "").encode("utf-8"))
    h.update(str(sample_rate or "").encode("utf-8"))
    with path.open("rb") as f:
        head = f.read(65536)
        h.update(head)
        if size > 65536:
            f.seek(max(0, size - 65536))
            h.update(f.read(65536))
    return h.hexdigest()

# ----------------------------
# Tags
# ----------------------------

def read_tags_exiftool(path: Path) -> Dict[str, Any]:
    pr = run_capture(["exiftool", "-json", "-n", str(path)])
    if pr.returncode != 0:
        return {}
    try:
        payload = json.loads(pr.stdout)
    except Exception:
        return {}
    if not payload or not isinstance(payload, list):
        return {}
    info = payload[0] if payload else {}

    def first(keys: Iterable[str]) -> Optional[str]:
        for k in keys:
            val = info.get(k)
            if val is None:
                continue
            val_str = str(val).strip()
            if val_str:
                return val_str
        return None

    def as_int(value: Optional[str]) -> Optional[int]:
        if value is None:
            return None
        text = str(value)
        for token in re.split(r"[/:\-\s]+", text):
            if token.isdigit():
                return int(token)
        digits = re.sub(r"\D", "", text)
        return int(digits) if digits else None

    def split_ids(value: Optional[str]) -> List[str]:
        if not value:
            return []
        raw = str(value)
        parts = re.split(r"[,;\s]+", raw)
        return [part.strip() for part in parts if part.strip()]

    artist = first(["Artist", "Author", "Performer", "LeadPerformer", "Band", "AlbumArtist"])
    title = first(["Title"])
    album = first(["Album", "AlbumTitle", "RecordName"])
    album_artist = first(["AlbumArtist", "Band"])
    track_no = as_int(first(["Track", "TrackNumber", "TrackNum"]))
    disc_no = as_int(first(["DiscNumber", "DiskNumber", "PartOfSet"]))
    year = as_int(first(["Year", "Date", "RecordingTime", "OriginalReleaseTime"]))
    genre = first(["Genre"])
    compilation_val = first(["Compilation", "PartOfCompilation"])
    compilation = 1 if compilation_val and str(compilation_val).strip().lower() in {"1", "true", "yes"} else 0

    mb_artist_ids = split_ids(first(["MusicBrainzArtistId", "MusicBrainzArtistID", "MusicBrainzArtistIds"]))
    mb_recording_ids = split_ids(first(["MusicBrainzRecordingId", "MusicBrainzRecordingID", "MusicBrainzTrackId", "MusicBrainzTrackID"]))
    mb_release_group_ids = split_ids(first(["MusicBrainzReleaseGroupId", "MusicBrainzReleaseGroupID"]))

    return {
        "artist": artist,
        "title": title,
        "album": album,
        "album_artist": album_artist,
        "track_no": track_no,
        "disc_no": disc_no,
        "year": year,
        "genre": genre,
        "compilation": compilation,
        "tag_json": info,
        "fp_duration": None,
        "fp_fingerprint": None,
        "acoustid_id": None,
        "acoustid_score": None,
        "acoustid_artist": None,
        "acoustid_title": None,
        "acoustid_album": None,
        "acoustid_json": None,
        "mb_artist_id": mb_artist_ids[0] if mb_artist_ids else None,
        "mb_recording_id": mb_recording_ids[0] if mb_recording_ids else None,
        "mb_release_group_id": mb_release_group_ids[0] if mb_release_group_ids else None,
        "mb_artist_ids": mb_artist_ids,
        "mb_recording_ids": mb_recording_ids,
        "mb_release_group_ids": mb_release_group_ids,
    }


def read_tags(path: Path) -> Optional[Dict[str, Any]]:
    try:
        audio = MutagenFile(path, easy=True)
    except Exception as exc:
        fallback = read_tags_exiftool(path)
        if fallback:
            return fallback
        return {"_error": repr(exc)}
    if not audio:
        fallback = read_tags_exiftool(path)
        return fallback or {}

    def first(keys: Iterable[str]) -> Optional[str]:
        for k in keys:
            val = audio.get(k)
            if val:
                return str(val[0])
        return None

    def as_int(value: Optional[str]) -> Optional[int]:
        if not value:
            return None
        try:
            return int(str(value).split("/")[0])
        except Exception:
            return None

    artist = first(["artist", "artists"])
    title = first(["title"])
    album = first(["album"])
    album_artist = first(["albumartist", "album artist"])
    track_no = as_int(first(["tracknumber"]))
    disc_no = as_int(first(["discnumber"]))
    year_val = first(["date", "originaldate", "year"])
    year = as_int(year_val)
    genre = first(["genre"])
    compilation_val = first(["compilation", "itunescompilation"])
    compilation = 1 if compilation_val and str(compilation_val).strip().lower() in {"1", "true", "yes"} else 0

    tag_json = {}
    try:
        tag_json = {k: [str(vv) for vv in v] for k, v in (audio.tags or {}).items()}
    except Exception:
        tag_json = {}

    tags = {
        "artist": artist,
        "title": title,
        "album": album,
        "album_artist": album_artist,
        "track_no": track_no,
        "disc_no": disc_no,
        "year": year,
        "genre": genre,
        "compilation": compilation,
        "tag_json": tag_json,
        "fp_duration": None,
        "fp_fingerprint": None,
        "acoustid_id": None,
        "acoustid_score": None,
        "acoustid_artist": None,
        "acoustid_title": None,
        "acoustid_album": None,
        "acoustid_json": None,
        "mb_artist_id": None,
        "mb_recording_id": None,
        "mb_release_group_id": None,
        "mb_artist_ids": [],
        "mb_recording_ids": [],
        "mb_release_group_ids": [],
    }

    fallback = None
    if tags_incomplete(tags):
        fallback = read_tags_exiftool(path)
    else:
        fallback = read_tags_exiftool(path)
    if fallback:
        for key in ["artist", "title", "album", "album_artist", "track_no", "disc_no", "year", "genre", "compilation"]:
            if not tags.get(key) and fallback.get(key) is not None:
                tags[key] = fallback[key]
        if not tags.get("tag_json") and fallback.get("tag_json"):
            tags["tag_json"] = fallback["tag_json"]
        for key in ["mb_artist_id", "mb_recording_id", "mb_release_group_id"]:
            if not tags.get(key) and fallback.get(key):
                tags[key] = fallback.get(key)
        for key in ["mb_artist_ids", "mb_recording_ids", "mb_release_group_ids"]:
            if fallback.get(key):
                tags[key] = fallback.get(key)

    return tags


def normalize_text(value: Optional[str]) -> str:
    if not value:
        return ""
    s = value.casefold()
    s = re.sub(r"\b(feat|ft|featuring)\b.*", "", s)
    s = s.replace("&", "and")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def strip_feat(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s*\(?\b(feat|ft|featuring)\b\.?[^)]*\)?", "", value, flags=re.IGNORECASE).strip()


def strip_artist_extras(value: Optional[str]) -> str:
    if not value:
        return ""
    stripped = re.sub(r"\s*\(?\b(feat|ft|featuring|vs|versus)\b\.?[^)]*\)?", "", value, flags=re.IGNORECASE)
    return stripped.strip()


def collapse_repeated_tokens(tokens: List[str], allow_pair: bool) -> List[str]:
    count = len(tokens)
    if count < 2:
        return tokens
    for size in range(1, count // 2 + 1):
        if count % size != 0:
            continue
        repeats = count // size
        chunk = tokens[:size]
        if chunk * repeats != tokens:
            continue
        if repeats >= 3 or size > 1 or allow_pair:
            return chunk
    return tokens


def normalize_repeated_tokens(value: Optional[str], allow_pair: bool) -> str:
    if not value:
        return ""
    tokens = [token for token in re.split(r"\s+", value.strip()) if token]
    collapsed = collapse_repeated_tokens(tokens, allow_pair)
    if collapsed != tokens:
        return " ".join(collapsed)
    return value.strip()


def is_multi_artist(value: Optional[str]) -> bool:
    if not value:
        return False
    return bool(re.search(r"\b(feat|ft|featuring|vs|versus|and|x)\b|[&,/+]", value, flags=re.IGNORECASE)) or "," in value


def choose_folder_artist(album_artist: Optional[str], artist: Optional[str]) -> str:
    album_artist = (album_artist or "").strip()
    artist = (artist or "").strip()
    if album_artist and not is_multi_artist(album_artist):
        chosen = album_artist
    else:
        chosen = artist
    chosen = strip_artist_extras(chosen)
    if chosen:
        return chosen
    fallback = strip_artist_extras(artist)
    return fallback or "Unknown Artist"


def choose_track_artist(artist: Optional[str]) -> str:
    artist_value = (artist or "").strip()
    if artist_value:
        cleaned = strip_artist_extras(artist_value)
        cleaned = normalize_repeated_tokens(cleaned, allow_pair=False)
        return cleaned or artist_value
    return "Unknown"


def normalize_album_and_year(album: Optional[str], year: Optional[int]) -> Tuple[str, int]:
    album_value = (album or "").strip()
    if not album_value or album_value.casefold() == "unknown album":
        return "Unknown Album", 0
    return album_value, year or 0


def normalize_album_value(album: Optional[str]) -> Optional[str]:
    if not album:
        return None
    album_value = album.strip()
    if not album_value:
        return None
    if album_value.casefold() == "unknown album":
        return None
    return album_value


def split_title_qualifier(raw_title: Optional[str], fallback: str) -> Tuple[str, Optional[str]]:
    original_title = (raw_title or "").strip()
    title = original_title or fallback
    qualifiers: List[str] = []

    def capture(match: re.Match[str]) -> str:
        qualifiers.append(match.group(1))
        return " "

    title = re.sub(r"\(([^)]*)\)", capture, title)
    title = re.sub(r"\[([^\]]*)\]", capture, title)
    title = re.sub(r"\{([^}]*)\}", capture, title)

    def is_dash_qualifier(value: str) -> bool:
        return bool(
            re.search(
                r"\b(remix|mix|edit|version|clean|dirty|explicit|instrumental|acapella|acappella|intro|outro|extended|radio|club|dub|bootleg|vip|rework|remaster|live|mono|stereo|demo|mashup|flip)\b",
                value,
                flags=re.IGNORECASE,
            )
        )

    dash_parts = [part.strip() for part in re.split(r"\s+[-\u2013\u2014]\s+", title) if part.strip()]
    if len(dash_parts) > 1 and any(is_dash_qualifier(part) for part in dash_parts[1:]):
        title = dash_parts[0]
        qualifiers.extend(dash_parts[1:])

    title = re.sub(r"[()\[\]{}]", " ", title)

    qualifier_tokens = {
        "remix",
        "mix",
        "edit",
        "version",
        "clean",
        "dirty",
        "explicit",
        "instrumental",
        "acapella",
        "acappella",
        "intro",
        "outro",
        "extended",
        "radio",
        "club",
        "dub",
        "bootleg",
        "vip",
        "rework",
        "remaster",
        "live",
        "mono",
        "stereo",
        "demo",
        "mashup",
        "flip",
    }
    qualifier_prefixes = {
        "original",
        "album",
        "radio",
        "club",
        "extended",
        "short",
        "long",
        "clean",
        "dirty",
        "explicit",
        "instrumental",
        "acapella",
        "acappella",
        "intro",
        "outro",
        "bonus",
        "full",
        "single",
    }

    def extract_trailing_qualifier(value: str) -> Tuple[str, Optional[str]]:
        tokens = [token for token in value.split() if token]
        if not tokens:
            return value, None
        collected: List[str] = []
        found = False
        i = len(tokens) - 1
        while i >= 0:
            token_raw = tokens[i]
            token_norm = re.sub(r"[^A-Za-z0-9]+", "", token_raw).lower()
            if token_norm in qualifier_tokens:
                found = True
                collected.insert(0, token_raw)
                i -= 1
                continue
            if found and token_norm in qualifier_prefixes:
                collected.insert(0, token_raw)
                i -= 1
                continue
            break
        if not found:
            return value, None
        qualifier = " ".join(collected).strip()
        remainder = " ".join(tokens[: i + 1]).strip()
        return remainder, qualifier or None

    title, tail_qualifier = extract_trailing_qualifier(title)
    if not title and original_title:
        title = original_title
        tail_qualifier = None
    if tail_qualifier:
        qualifiers.append(tail_qualifier)

    if not qualifiers and re.search(r"\bremix\b", title, flags=re.IGNORECASE):
        qualifiers.append("Remix")
        title = re.sub(r"\bremix\b", "", title, flags=re.IGNORECASE)

    title = re.sub(r"\s+", " ", title).strip()
    cleaned_qualifiers = []
    for value in qualifiers:
        cleaned = re.sub(r"[()\[\]{}]", " ", value)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            cleaned_qualifiers.append(cleaned)

    if cleaned_qualifiers:
        seen = set()
        unique_qualifiers = []
        for qualifier in cleaned_qualifiers:
            key = qualifier.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique_qualifiers.append(qualifier)
        cleaned_qualifiers = unique_qualifiers

    if len(cleaned_qualifiers) > 1:
        drop_terms = {"edit", "mix", "version"}
        filtered = [q for q in cleaned_qualifiers if q.casefold() not in drop_terms]
        if filtered:
            cleaned_qualifiers = filtered

    qualifier_text = " ".join(cleaned_qualifiers)
    qualifier_text = normalize_repeated_tokens(qualifier_text, allow_pair=True) if qualifier_text else ""
    return title or fallback, qualifier_text or None


def primary_artist(value: Optional[str]) -> str:
    if not value:
        return ""
    base = strip_feat(value)
    parts = re.split(r"\s+(?:vs\.?|&|and|x|\+)\s+|\s*/\s*|\s*,\s*", base, maxsplit=1, flags=re.IGNORECASE)
    return parts[0].strip() if parts else base.strip()


def normalize_title_for_key(value: Optional[str]) -> str:
    if not value:
        return ""
    s = value.casefold()
    s = re.sub(r"\((?:[^)]*remix|[^)]*edit|[^)]*version)[^)]*\)", "", s)
    s = re.sub(r"\b(remix|edit|version)\b", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_title_full(value: Optional[str]) -> str:
    if not value:
        return ""
    s = value.casefold()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_year_value(value: Optional[int]) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except Exception:
        return 0


def normalize_match_fields(tags: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "artist_norm": normalize_text(tags.get("artist")),
        "title_norm": normalize_title_for_key(tags.get("title")),
        "album_norm": normalize_text(tags.get("album")),
        "year": normalize_year_value(tags.get("year")),
    }


def work_key_from_fields(artist_norm: str, title_norm: str, album_norm: str, year: int) -> str:
    if not artist_norm or not title_norm:
        return "unknown"
    album_part = album_norm or "_"
    return f"{artist_norm}|{title_norm}|{album_part}|{year or 0}"


def work_key_from_tags(tags: Dict[str, Any], fallback: str) -> str:
    fields = normalize_match_fields(tags)
    if not fields["artist_norm"] or not fields["title_norm"]:
        fallback = normalize_text(fallback)
        return fallback or "unknown"
    return work_key_from_fields(
        fields["artist_norm"],
        fields["title_norm"],
        fields["album_norm"],
        fields["year"],
    )


def resolve_artist_alias(con: sqlite3.Connection, artist_value: Optional[str]) -> Dict[str, Any]:
    artist_norm = normalize_text(artist_value)
    if not artist_norm:
        return {"artist": artist_value or "", "artist_norm": "", "alias_used": False}
    row = con.execute(
        """
        SELECT canonical_artist, canonical_artist_norm
        FROM artist_aliases
        WHERE alias_artist_norm=?
        """,
        (artist_norm,),
    ).fetchone()
    if row:
        return {
            "artist": row["canonical_artist"],
            "artist_norm": row["canonical_artist_norm"],
            "alias_used": True,
            "alias_source": artist_value,
        }
    return {"artist": artist_value or "", "artist_norm": artist_norm, "alias_used": False}


def match_tier(file_fields: Dict[str, Any], track: sqlite3.Row) -> int:
    artist_norm = file_fields.get("artist_norm") or ""
    title_norm = file_fields.get("title_norm") or ""
    album_norm = file_fields.get("album_norm") or ""
    year_val = int(file_fields.get("year") or 0)

    track_artist = track["canonical_artist_norm"] or ""
    track_title = track["canonical_title_norm"] or ""
    track_album = track["canonical_album_norm"] or ""
    track_year = int(track["canonical_year"] or 0)

    def missing(value: Any) -> bool:
        return value is None or value == "" or value == 0

    matches = 0
    missing_count = 0
    conflict = False

    for left, right in (
        (artist_norm, track_artist),
        (title_norm, track_title),
        (album_norm, track_album),
        (year_val, track_year),
    ):
        if missing(left) or missing(right):
            missing_count += 1
        elif left == right:
            matches += 1
        else:
            conflict = True

    if conflict:
        return 0
    if matches == 4:
        return 4
    if matches == 3 and missing_count == 1:
        return 3
    artist_match = artist_norm and artist_norm == track_artist
    title_match = title_norm and title_norm == track_title
    if matches == 2 and missing_count == 2 and artist_match and title_match:
        return 2
    return 0


def find_track_match(
    con: sqlite3.Connection,
    file_fields: Dict[str, Any],
    logfp,
    file_id: int,
    rel_path: Path,
) -> Optional[Dict[str, Any]]:
    title_norm = file_fields.get("title_norm") or ""
    if not title_norm:
        return None
    artist_norm = file_fields.get("artist_norm") or ""
    if artist_norm:
        rows = con.execute(
            """
            SELECT * FROM tracks
            WHERE canonical_title_norm=? AND canonical_artist_norm=?
            """,
            (title_norm, artist_norm),
        ).fetchall()
    else:
        rows = con.execute(
            "SELECT * FROM tracks WHERE canonical_title_norm=?",
            (title_norm,),
        ).fetchall()

    best_tier = 0
    best_matches: List[sqlite3.Row] = []
    for row in rows:
        tier = match_tier(file_fields, row)
        if tier == 0:
            continue
        if tier > best_tier:
            best_tier = tier
            best_matches = [row]
        elif tier == best_tier:
            best_matches.append(row)

    if best_tier == 0:
        return None
    if len(best_matches) > 1:
        jlog(
            logfp,
            {
                "match_ambiguous": {
                    "file_id": file_id,
                    "path": str(rel_path),
                    "tier": best_tier,
                    "candidates": [int(r["track_id"]) for r in best_matches],
                }
            },
        )
        return None
    return {"track": best_matches[0], "tier": best_tier}


def codec_rank(codec: Optional[str]) -> int:
    if not codec:
        return 40
    codec = codec.lower()
    ranks = {
        "flac": 90,
        "alac": 88,
        "wav": 85,
        "aiff": 85,
        "aif": 85,
        "ape": 80,
        "mp4a": 70,
        "aac": 70,
        "mp3": 65,
        "vorbis": 60,
        "ogg": 60,
    }
    return ranks.get(codec, 50)


def quality_score(codec: Optional[str], bitrate: Optional[int], sample_rate: Optional[int], compilation: int, duration_sec: Optional[float]) -> float:
    base = float(codec_rank(codec))
    kbps = (bitrate or 0) / 1000.0
    sr = (sample_rate or 0) / 1000.0
    score = base + min(kbps * 0.03, 20.0) + min(sr * 2.0, 10.0)
    if compilation:
        score -= 8.0
    if not duration_sec:
        score -= 5.0
    return round(score, 2)


def safe_filename(value: str) -> str:
    s = value.strip()
    s = re.sub(r"[\x00-\x1f\x7f]+", "", s)
    s = re.sub(r"\s*&\s*", " and ", s)
    s = re.sub(r"[\\/:*?\"<>|!]+", "_", s)
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"_+", "_", s)
    s = unicodedata.normalize("NFKD", s)
    s = s.encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_()\-]+", "", s)
    s = re.sub(r"_+", "_", s)
    return s.strip("._") or "unknown"


def normalize_filename_for_match(value: str) -> str:
    s = value.casefold()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def filename_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def can_reach_similarity(len_a: int, len_b: int, threshold: float) -> bool:
    if len_a <= 0 or len_b <= 0:
        return False
    min_len = min(len_a, len_b)
    max_len = max(len_a, len_b)
    return (min_len / max_len) >= threshold


def bucket_keys(name_norm: str) -> List[str]:
    if not name_norm:
        return []
    keys = set()
    tokens = name_norm.split()
    prefix = name_norm[:3]
    suffix = name_norm[-3:] if len(name_norm) >= 3 else name_norm
    length_bucket = len(name_norm) // 5
    keys.add(f"l:{length_bucket}")
    if prefix:
        keys.add(f"p:{prefix}")
    if suffix:
        keys.add(f"s:{suffix}")
    if tokens:
        longest = max(tokens, key=len)
        if longest:
            keys.add(f"t:{longest[:4]}")
    return sorted(keys)


class UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        root_a = self.find(a)
        root_b = self.find(b)
        if root_a != root_b:
            self.parent[root_b] = root_a


def is_tag_unknown(value: Optional[str]) -> bool:
    if not value:
        return True
    normalized = normalize_text(value)
    return normalized in {"unknown artist", "unknown title", "unknown"}


def tags_incomplete(tags: Dict[str, Any]) -> bool:
    return is_tag_unknown(tags.get("artist")) or is_tag_unknown(tags.get("title"))


def tags_conflict(tags: Dict[str, Any], acoustid_info: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    conflicts: Dict[str, Dict[str, str]] = {}
    for field, normalizer, key in (
        ("artist", normalize_text, "acoustid_artist"),
        ("title", normalize_title_for_key, "acoustid_title"),
        ("album", normalize_text, "acoustid_album"),
    ):
        tag_val = tags.get(field)
        ac_val = acoustid_info.get(key)
        if not tag_val or not ac_val:
            continue
        tag_norm = normalizer(tag_val)
        ac_norm = normalizer(ac_val)
        if tag_norm and ac_norm and tag_norm != ac_norm:
            conflicts[field] = {"tag": str(tag_val), "acoustid": str(ac_val)}
    return conflicts


def merge_acoustid_tags(tags: Dict[str, Any], acoustid_info: Dict[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {"filled": {}, "corrected": {}, "conflicts": {}}
    score = acoustid_info.get("acoustid_score") or 0.0
    for field, key in (
        ("artist", "acoustid_artist"),
        ("title", "acoustid_title"),
        ("album", "acoustid_album"),
    ):
        ac_val = acoustid_info.get(key)
        if not ac_val:
            continue
        if is_tag_unknown(tags.get(field)):
            tags[field] = ac_val
            result["filled"][field] = str(ac_val)
    conflicts = tags_conflict(tags, acoustid_info)
    if conflicts:
        if score >= 0.85:
            for field, values in conflicts.items():
                tags[field] = values["acoustid"]
                result["corrected"][field] = values
        else:
            result["conflicts"] = conflicts
    return result


def fpcalc(path: Path) -> Optional[Dict[str, Any]]:
    cmd = ["fpcalc", "-json", str(path)]
    pr = run_capture(cmd)
    if pr.returncode != 0:
        return None
    try:
        return json.loads(pr.stdout)
    except Exception:
        return None


def acoustid_lookup(api_key: str, duration: float, fingerprint: str) -> Optional[Dict[str, Any]]:
    time.sleep(0.6)
    params = {
        "client": api_key,
        "duration": str(int(round(duration))),
        "fingerprint": fingerprint,
        "meta": "recordings+releasegroups+compress",
    }
    url = "https://api.acoustid.org/v2/lookup?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        return json.loads(body)
    except Exception:
        return None


def parse_acoustid_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    results = payload.get("results") or []
    if not results:
        return {}
    best = results[0]
    recordings = best.get("recordings") or []
    rec = recordings[0] if recordings else {}
    titles = rec.get("title")
    artists = rec.get("artists") or []
    artist_name = None
    if artists:
        artist_name = artists[0].get("name")
    releases = rec.get("releasegroups") or []
    album_name = releases[0].get("title") if releases else None
    mb_artist_ids = []
    if artists:
        mb_artist_ids = [artist.get("id") for artist in artists if artist.get("id")]
    mb_recording_ids = []
    if rec.get("id"):
        mb_recording_ids = [rec.get("id")]
    mb_release_group_ids = [rg.get("id") for rg in releases if rg.get("id")]

    return {
        "acoustid_id": best.get("id"),
        "acoustid_score": best.get("score"),
        "acoustid_artist": artist_name,
        "acoustid_title": titles,
        "acoustid_album": album_name,
        "acoustid_json": payload,
        "mb_artist_id": mb_artist_ids[0] if mb_artist_ids else None,
        "mb_recording_id": mb_recording_ids[0] if mb_recording_ids else None,
        "mb_release_group_id": mb_release_group_ids[0] if mb_release_group_ids else None,
        "mb_artist_ids": mb_artist_ids,
        "mb_recording_ids": mb_recording_ids,
        "mb_release_group_ids": mb_release_group_ids,
    }


def load_acoustid_cache(con: sqlite3.Connection, fingerprint: str) -> Optional[Dict[str, Any]]:
    row = con.execute(
        """
        SELECT duration, acoustid_id, acoustid_score, acoustid_artist, acoustid_title, acoustid_album,
               acoustid_json, mb_artist_id, mb_recording_id, mb_release_group_id,
               mb_artist_ids, mb_recording_ids, mb_release_group_ids
        FROM acoustid_cache
        WHERE fingerprint=?
        """,
        (fingerprint,),
    ).fetchone()
    if not row:
        return None

    def safe_get(key: str):
        return row[key] if key in row.keys() else None

    return {
        "fp_duration": row["duration"],
        "fp_fingerprint": fingerprint,
        "acoustid_id": row["acoustid_id"],
        "acoustid_score": row["acoustid_score"],
        "acoustid_artist": row["acoustid_artist"],
        "acoustid_title": row["acoustid_title"],
        "acoustid_album": row["acoustid_album"],
        "acoustid_json": json.loads(row["acoustid_json"]) if row["acoustid_json"] else {},
        "mb_artist_id": safe_get("mb_artist_id"),
        "mb_recording_id": safe_get("mb_recording_id"),
        "mb_release_group_id": safe_get("mb_release_group_id"),
        "mb_artist_ids": json.loads(safe_get("mb_artist_ids") or "[]"),
        "mb_recording_ids": json.loads(safe_get("mb_recording_ids") or "[]"),
        "mb_release_group_ids": json.loads(safe_get("mb_release_group_ids") or "[]"),
    }


def store_acoustid_cache(con: sqlite3.Connection, fp_duration: float, fingerprint: str, acoustid_info: Dict[str, Any]) -> None:
    con.execute(
        """
        INSERT INTO acoustid_cache(
          fingerprint, duration, acoustid_id, acoustid_score, acoustid_artist, acoustid_title, acoustid_album, acoustid_json,
          mb_artist_id, mb_recording_id, mb_release_group_id, mb_artist_ids, mb_recording_ids, mb_release_group_ids, last_lookup_utc
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(fingerprint) DO UPDATE SET
          duration=excluded.duration,
          acoustid_id=excluded.acoustid_id,
          acoustid_score=excluded.acoustid_score,
          acoustid_artist=excluded.acoustid_artist,
          acoustid_title=excluded.acoustid_title,
          acoustid_album=excluded.acoustid_album,
          acoustid_json=excluded.acoustid_json,
          mb_artist_id=excluded.mb_artist_id,
          mb_recording_id=excluded.mb_recording_id,
          mb_release_group_id=excluded.mb_release_group_id,
          mb_artist_ids=excluded.mb_artist_ids,
          mb_recording_ids=excluded.mb_recording_ids,
          mb_release_group_ids=excluded.mb_release_group_ids,
          last_lookup_utc=excluded.last_lookup_utc
        """,
        (
            fingerprint,
            fp_duration,
            acoustid_info.get("acoustid_id"),
            acoustid_info.get("acoustid_score"),
            acoustid_info.get("acoustid_artist"),
            acoustid_info.get("acoustid_title"),
            acoustid_info.get("acoustid_album"),
            json.dumps(acoustid_info.get("acoustid_json") or {}, ensure_ascii=True),
            acoustid_info.get("mb_artist_id"),
            acoustid_info.get("mb_recording_id"),
            acoustid_info.get("mb_release_group_id"),
            json.dumps(acoustid_info.get("mb_artist_ids") or [], ensure_ascii=True),
            json.dumps(acoustid_info.get("mb_recording_ids") or [], ensure_ascii=True),
            json.dumps(acoustid_info.get("mb_release_group_ids") or [], ensure_ascii=True),
            utc_now(),
        ),
    )

# ----------------------------
# Commands
# ----------------------------

def cmd_scan(con: sqlite3.Connection, root_id: int, music_root: Path, run_id: str, logfp, limit: int) -> int:
    jlog(logfp, {"scan_start": {"started_utc": utc_now(), "root_id": root_id}})
    total = limit if limit else None
    reporter = ProgressReporter("scan", "seen", logfp, total=total)
    count = 0
    for p in music_root.rglob("*"):
        if limit and count >= limit:
            break
        if not is_audio(p):
            continue
        rel = str(p.relative_to(music_root))
        st = p.stat()
        con.execute(
            """
            INSERT INTO files(root_id, path, original_path, partial_sig, size, mtime_ns, ctime_ns, status,
                              first_seen_utc, last_seen_utc, last_seen_run_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(root_id, path) DO UPDATE SET
              size=excluded.size,
              mtime_ns=excluded.mtime_ns,
              ctime_ns=excluded.ctime_ns,
              status='active',
              last_seen_utc=excluded.last_seen_utc,
              last_seen_run_id=excluded.last_seen_run_id
            """,
            (
                root_id,
                rel,
                None,
                "pending",
                st.st_size,
                getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)),
                getattr(st, "st_ctime_ns", None),
                "active",
                utc_now(),
                utc_now(),
                run_id,
            ),
        )
        count += 1
        if count % 500 == 0:
            con.commit()
        reporter.update(count, Path(rel))
    con.commit()

    con.execute(
        """
        UPDATE files
        SET status='missing'
        WHERE root_id=? AND last_seen_run_id != ? AND status!='quarantine'
        """,
        (root_id, run_id),
    )
    con.commit()
    reporter.finish(count)
    return 0


def cmd_probe(con: sqlite3.Connection, root_id: int, music_root: Path, logfp, limit: int) -> int:
    jlog(logfp, {"probe_start": {"started_utc": utc_now(), "root_id": root_id}})
    rows = con.execute(
        """
        SELECT file_id, path, size
        FROM files
        WHERE root_id=? AND status='active'
        ORDER BY file_id ASC
        """,
        (root_id,),
    ).fetchall()

    total = min(len(rows), limit) if limit else len(rows)
    reporter = ProgressReporter("probe", "probed", logfp, total=total)
    n = 0
    for r in rows:
        if limit and n >= limit:
            break
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        path = music_root / rel
        if not path.exists():
            con.execute("UPDATE files SET status='missing' WHERE file_id=?", (file_id,))
            con.commit()
            continue

        out, err = ffprobe(path)
        con.execute(
            """
            INSERT INTO probes(file_id, ffprobe_utc, ffprobe_stderr, ffprobe_json)
            VALUES(?,?,?,?)
            ON CONFLICT(file_id) DO UPDATE SET
              ffprobe_utc=excluded.ffprobe_utc,
              ffprobe_stderr=excluded.ffprobe_stderr,
              ffprobe_json=excluded.ffprobe_json
            """,
            (file_id, utc_now(), err, out),
        )

        mins = parse_probe_min(out)
        sig = partial_sig(path, r["size"], mins.get("duration_sec"), mins.get("codec"), mins.get("sample_rate"))
        con.execute(
            """
            UPDATE files
            SET duration_sec=?, codec=?, bitrate=?, sample_rate=?, partial_sig=?
            WHERE file_id=?
            """,
            (
                mins.get("duration_sec"),
                mins.get("codec"),
                mins.get("bitrate"),
                mins.get("sample_rate"),
                sig,
                file_id,
            ),
        )
        n += 1
        if n % 200 == 0:
            con.commit()
        reporter.update(n, rel)
    con.commit()
    reporter.finish(n)
    return 0


def cmd_tags(con: sqlite3.Connection, root_id: int, music_root: Path, logfp, limit: int) -> int:
    jlog(logfp, {"tags_start": {"started_utc": utc_now(), "root_id": root_id}})
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.duration_sec
        FROM files f
        WHERE f.root_id=? AND f.status='active'
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    total = min(len(rows), limit) if limit else len(rows)
    reporter = ProgressReporter("tags", "tagged", logfp, total=total)
    api_key = os.environ.get("ACOUSTID_API_KEY") or ""

    n = 0
    for r in rows:
        if limit and n >= limit:
            break
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        path = music_root / rel
        if not path.exists():
            con.execute("UPDATE files SET status='missing' WHERE file_id=?", (file_id,))
            con.commit()
            continue

        tags = read_tags(path)
        if tags is None:
            jlog(logfp, {"tags_skip": {"file_id": file_id, "path": str(rel), "reason": "mutagen_read_error", "error": "unknown"}})
            continue
        if tags.get("_error"):
            jlog(logfp, {"tags_skip": {"file_id": file_id, "path": str(rel), "reason": "mutagen_read_error", "error": tags.get("_error")}})
            continue
        fp_info = None
        acoustid_info: Dict[str, Any] = {}
        duration = r["duration_sec"]
        use_acoustid = bool(api_key and duration)
        if use_acoustid:
            fp_info = fpcalc(path)
            if fp_info and fp_info.get("fingerprint") and fp_info.get("duration"):
                cached = load_acoustid_cache(con, str(fp_info["fingerprint"]))
                if cached:
                    acoustid_info = cached
                else:
                    payload = acoustid_lookup(api_key, float(fp_info["duration"]), str(fp_info["fingerprint"]))
                    if payload:
                        acoustid_info = parse_acoustid_result(payload)
                        acoustid_info["fp_duration"] = fp_info.get("duration")
                        acoustid_info["fp_fingerprint"] = fp_info.get("fingerprint")
                        store_acoustid_cache(con, float(fp_info["duration"]), str(fp_info["fingerprint"]), acoustid_info)

        validation: Dict[str, Any] = {}
        if acoustid_info:
            validation = merge_acoustid_tags(tags, acoustid_info)
            tags.update(acoustid_info)
            if validation.get("filled") or validation.get("corrected") or validation.get("conflicts"):
                jlog(
                    logfp,
                    {
                        "tags_validation": {
                            "file_id": file_id,
                            "path": str(rel),
                            "validation": validation,
                            "acoustid_score": acoustid_info.get("acoustid_score"),
                        }
                    },
                )

        con.execute(
            """
            INSERT INTO file_tags(file_id, artist, title, album, album_artist, track_no, disc_no,
                                  year, genre, compilation, tag_json, fp_duration, fp_fingerprint,
                                  acoustid_id, acoustid_score, acoustid_artist, acoustid_title,
                                  acoustid_album, acoustid_json, mb_artist_id, mb_recording_id,
                                  mb_release_group_id, mb_artist_ids, mb_recording_ids, mb_release_group_ids)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(file_id) DO UPDATE SET
              artist=excluded.artist,
              title=excluded.title,
              album=excluded.album,
              album_artist=excluded.album_artist,
              track_no=excluded.track_no,
              disc_no=excluded.disc_no,
              year=excluded.year,
              genre=excluded.genre,
              compilation=excluded.compilation,
              tag_json=excluded.tag_json,
              fp_duration=excluded.fp_duration,
              fp_fingerprint=excluded.fp_fingerprint,
              acoustid_id=excluded.acoustid_id,
              acoustid_score=excluded.acoustid_score,
              acoustid_artist=excluded.acoustid_artist,
              acoustid_title=excluded.acoustid_title,
              acoustid_album=excluded.acoustid_album,
              acoustid_json=excluded.acoustid_json,
              mb_artist_id=excluded.mb_artist_id,
              mb_recording_id=excluded.mb_recording_id,
              mb_release_group_id=excluded.mb_release_group_id,
              mb_artist_ids=excluded.mb_artist_ids,
              mb_recording_ids=excluded.mb_recording_ids,
              mb_release_group_ids=excluded.mb_release_group_ids
            """,
            (
                file_id,
                tags.get("artist"),
                tags.get("title"),
                tags.get("album"),
                tags.get("album_artist"),
                tags.get("track_no"),
                tags.get("disc_no"),
                tags.get("year"),
                tags.get("genre"),
                tags.get("compilation"),
                json.dumps(tags.get("tag_json") or {}, ensure_ascii=True),
                tags.get("fp_duration"),
                tags.get("fp_fingerprint"),
                tags.get("acoustid_id"),
                tags.get("acoustid_score"),
                tags.get("acoustid_artist"),
                tags.get("acoustid_title"),
                tags.get("acoustid_album"),
                json.dumps(tags.get("acoustid_json") or {}, ensure_ascii=True),
                tags.get("mb_artist_id"),
                tags.get("mb_recording_id"),
                tags.get("mb_release_group_id"),
                json.dumps(tags.get("mb_artist_ids") or [], ensure_ascii=True),
                json.dumps(tags.get("mb_recording_ids") or [], ensure_ascii=True),
                json.dumps(tags.get("mb_release_group_ids") or [], ensure_ascii=True),
            ),
        )
        n += 1
        if n % 200 == 0:
            con.commit()
        reporter.update(n, rel)
    con.commit()
    reporter.finish(n)
    return 0


def cmd_analyze(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    logfp,
    limit: int,
    commit_every: int,
) -> int:
    jlog(logfp, {"analysis_start": {"started_utc": utc_now(), "root_id": root_id}})
    rows = con.execute(
        """
        SELECT file_id, path
        FROM files
        WHERE root_id=? AND status='active'
        ORDER BY file_id ASC
        """,
        (root_id,),
    ).fetchall()

    total = min(len(rows), limit) if limit else len(rows)
    reporter = ProgressReporter("analysis", "analyzed", logfp, total=total)

    n = 0
    for r in rows:
        if limit and n >= limit:
            break
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        path = music_root / rel
        if not path.exists():
            con.execute("UPDATE files SET status='missing' WHERE file_id=?", (file_id,))
            con.commit()
            continue

        key_text = keyfinder_key(path)
        camelot = camelot_from_key(key_text)
        essentia_info = essentia_analyze(path)

        con.execute(
            """
            INSERT INTO analysis(file_id, analyze_utc, bpm, bpm_conf, key_text, camelot, key_conf,
                                 energy, energy_conf, tool_id, tool_version)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(file_id) DO UPDATE SET
              analyze_utc=excluded.analyze_utc,
              bpm=excluded.bpm,
              bpm_conf=excluded.bpm_conf,
              key_text=excluded.key_text,
              camelot=excluded.camelot,
              key_conf=excluded.key_conf,
              energy=excluded.energy,
              energy_conf=excluded.energy_conf,
              tool_id=excluded.tool_id,
              tool_version=excluded.tool_version
            """,
            (
                file_id,
                utc_now(),
                essentia_info.get("bpm"),
                essentia_info.get("bpm_conf"),
                key_text,
                camelot,
                None,
                essentia_info.get("energy"),
                essentia_info.get("energy_conf"),
                essentia_info.get("tool_id") or ("keyfinder" if key_text else None),
                None,
            ),
        )

        n += 1
        if commit_every and n % commit_every == 0:
            con.commit()
        reporter.update(n, Path(rel))

    con.commit()
    reporter.finish(n)
    return 0


def cmd_dedupe(con: sqlite3.Connection, root_id: int, music_root: Path, logfp) -> int:
    jlog(logfp, {"dedupe_start": {"started_utc": utc_now(), "root_id": root_id}})
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.codec, f.bitrate, f.sample_rate, f.duration_sec, f.status,
               t.artist, t.title, t.album, t.album_artist, t.track_no, t.disc_no, t.year, t.genre, t.compilation,
               t.acoustid_id, t.acoustid_score
        FROM files f
        LEFT JOIN file_tags t ON t.file_id=f.file_id
        WHERE f.root_id=? AND f.status='active'
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    reporter = ProgressReporter("dedupe", "files", logfp, total=len(rows))
    n = 0
    for r in rows:
        tags = {
            "artist": r["artist"],
            "title": r["title"],
            "album": r["album"],
            "album_artist": r["album_artist"],
            "track_no": r["track_no"],
            "disc_no": r["disc_no"],
            "year": r["year"],
            "genre": r["genre"],
            "compilation": r["compilation"] or 0,
            "acoustid_id": r["acoustid_id"],
            "acoustid_score": r["acoustid_score"],
        }
        alias_info = resolve_artist_alias(con, tags.get("artist"))
        if alias_info.get("artist"):
            tags["artist"] = alias_info["artist"]
        if alias_info.get("alias_used"):
            jlog(
                logfp,
                {
                    "alias_match": {
                        "file_id": int(r["file_id"]),
                        "path": str(r["path"]),
                        "alias_artist": alias_info.get("alias_source"),
                        "canonical_artist": alias_info.get("artist"),
                    }
                },
            )

        file_fields = normalize_match_fields(tags)
        track_row = None
        match_tier = 0
        if tags.get("acoustid_id"):
            track_row = con.execute(
                "SELECT * FROM tracks WHERE acoustid_id=?",
                (tags.get("acoustid_id"),),
            ).fetchone()
            if track_row:
                match_tier = 5

        if not track_row:
            match = find_track_match(con, file_fields, logfp, int(r["file_id"]), Path(r["path"]))
            if match:
                track_row = match["track"]
                match_tier = int(match["tier"])

        if not track_row:
            work_key = work_key_from_tags(tags, Path(r["path"]).stem)
            artist_norm = file_fields["artist_norm"] or normalize_text(tags.get("artist") or "Unknown Artist")
            title_norm = file_fields["title_norm"] or normalize_title_for_key(tags.get("title") or "Unknown Title")
            album_norm = file_fields["album_norm"] or normalize_text(tags.get("album"))
            con.execute(
                """
                INSERT OR IGNORE INTO tracks(work_key, canonical_artist, canonical_artist_norm, canonical_title,
                                             canonical_title_norm, canonical_album, canonical_album_norm,
                                             canonical_album_artist, canonical_year, canonical_track_no,
                                             canonical_disc_no, canonical_genre, acoustid_id, acoustid_score,
                                             confidence, last_update_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    work_key,
                    tags.get("artist") or "Unknown Artist",
                    artist_norm,
                    tags.get("title") or "Unknown Title",
                    title_norm,
                    tags.get("album"),
                    album_norm,
                    tags.get("album_artist"),
                    tags.get("year"),
                    tags.get("track_no"),
                    tags.get("disc_no"),
                    tags.get("genre"),
                    tags.get("acoustid_id"),
                    tags.get("acoustid_score"),
                    0.5,
                    utc_now(),
                ),
            )
            track_row = con.execute("SELECT * FROM tracks WHERE work_key=?", (work_key,)).fetchone()
            match_tier = 0

        track_id = int(track_row["track_id"])
        if tags.get("acoustid_id") and not track_row["acoustid_id"]:
            con.execute(
                "UPDATE tracks SET acoustid_id=?, acoustid_score=?, last_update_utc=? WHERE track_id=?",
                (tags.get("acoustid_id"), tags.get("acoustid_score"), utc_now(), track_id),
            )
        con.execute("UPDATE files SET track_id=? WHERE file_id=?", (track_id, r["file_id"]))
        n += 1
        reporter.update(n)
    con.commit()

    track_rows = con.execute(
        """
        SELECT track_id FROM tracks
        ORDER BY track_id ASC
        """
    ).fetchall()

    for tr in track_rows:
        track_id = int(tr["track_id"])
        files = con.execute(
            """
            SELECT f.file_id, f.codec, f.bitrate, f.sample_rate, f.duration_sec,
                   t.artist, t.title, t.album, t.album_artist, t.track_no, t.disc_no, t.year, t.genre, t.compilation
            FROM files f
            LEFT JOIN file_tags t ON t.file_id=f.file_id
            WHERE f.track_id=? AND f.status='active'
            ORDER BY f.file_id ASC
            """,
            (track_id,),
        ).fetchall()
        if not files:
            continue

        scored: List[Tuple[int, float, int, int, Optional[int]]] = []
        for f in files:
            comp = int(f["compilation"] or 0)
            score = quality_score(f["codec"], f["bitrate"], f["sample_rate"], comp, f["duration_sec"])
            year = f["year"]
            scored.append((int(f["file_id"]), score, comp, year or 9999, year))

        scored.sort(key=lambda x: (-x[1], x[2], x[3]))
        winner_id = scored[0][0]

        con.execute("DELETE FROM duplicates WHERE track_id=?", (track_id,))
        for f in scored:
            con.execute(
                """
                INSERT INTO duplicates(track_id, file_id, reason, score, primary_flag)
                VALUES(?,?,?,?,?)
                """,
                (track_id, f[0], "work_key", f[1], 1 if f[0] == winner_id else 0),
            )
            con.execute(
                "UPDATE files SET keep_flag=?, quality_score=? WHERE file_id=?",
                (1 if f[0] == winner_id else 0, f[1], f[0]),
            )

        winner = con.execute(
            """
            SELECT f.file_id, t.artist, t.title, t.album, t.album_artist, t.track_no, t.disc_no, t.year, t.genre
            FROM files f
            LEFT JOIN file_tags t ON t.file_id=f.file_id
            WHERE f.file_id=?
            """,
            (winner_id,),
        ).fetchone()
        track = con.execute("SELECT * FROM tracks WHERE track_id=?", (track_id,)).fetchone()
        conflicts: Dict[str, Dict[str, Any]] = {}

        def choose_value(field: str, current: Any, candidate: Any) -> Any:
            if current in (None, 0) or is_tag_unknown(str(current)):
                return candidate if candidate not in (None, "", 0) else current
            if candidate is None or candidate == "":
                return current
            if isinstance(current, str) and isinstance(candidate, str):
                if normalize_text(current) == normalize_text(candidate):
                    return current
                conflicts[field] = {"current": current, "candidate": candidate}
                return current
            if current == candidate:
                return current
            conflicts[field] = {"current": current, "candidate": candidate}
            return current

        final_artist = choose_value("artist", track["canonical_artist"], winner["artist"] or "Unknown Artist")
        final_title = choose_value("title", track["canonical_title"], winner["title"] or "Unknown Title")
        final_album = choose_value("album", track["canonical_album"], winner["album"])
        final_album_artist = choose_value("album_artist", track["canonical_album_artist"], winner["album_artist"])
        final_year = choose_value("year", track["canonical_year"], winner["year"])
        final_track_no = choose_value("track_no", track["canonical_track_no"], winner["track_no"])
        final_disc_no = choose_value("disc_no", track["canonical_disc_no"], winner["disc_no"])
        final_genre = choose_value("genre", track["canonical_genre"], winner["genre"])

        con.execute(
            """
            UPDATE tracks
            SET canonical_artist=?, canonical_artist_norm=?, canonical_title=?, canonical_title_norm=?,
                canonical_album=?, canonical_album_norm=?, canonical_album_artist=?, canonical_year=?,
                canonical_track_no=?, canonical_disc_no=?, canonical_genre=?, confidence=?, last_update_utc=?
            WHERE track_id=?
            """,
            (
                final_artist,
                normalize_text(final_artist),
                final_title,
                normalize_title_for_key(final_title),
                final_album,
                normalize_text(final_album),
                final_album_artist,
                final_year,
                final_track_no,
                final_disc_no,
                final_genre,
                0.8,
                utc_now(),
                track_id,
            ),
        )
        if conflicts:
            jlog(
                logfp,
                {"track_conflict": {"track_id": track_id, "conflicts": conflicts}},
            )
    con.commit()
    reporter.finish(len(rows), {"tracks": len(track_rows)})
    return 0


def quality_rank(entry: Dict[str, Any]) -> Tuple[int, int, int, int]:
    codec = (entry.get("codec") or "").lower()
    ext = (entry.get("ext") or "").lower()
    lossless_exts = {".flac", ".wav", ".aiff", ".aif", ".alac"}
    lossless = 1 if codec in {"flac", "alac", "wav", "aiff", "aif"} or ext in lossless_exts else 0
    bitrate = int(entry.get("bitrate") or 0)
    sample_rate = int(entry.get("sample_rate") or 0)
    size = int(entry.get("size") or 0)
    return (lossless, bitrate, sample_rate, size)


def unique_quarantine_path(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    for i in range(1, 1000):
        candidate = parent / f"{stem}__{i}{suffix}"
        if not candidate.exists():
            return candidate
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    return parent / f"{stem}__{timestamp}{suffix}"


def cmd_dedupe_filenames(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    run_path: Path,
    logfp,
    apply: bool,
    threshold: float = 0.95,
    quarantine_root: Path = DEFAULT_QUARANTINE_ROOT,
) -> int:
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.size, f.codec, f.bitrate, f.sample_rate,
               t.artist, t.title
        FROM files f
        JOIN file_tags t ON t.file_id=f.file_id
        WHERE f.root_id=? AND f.status='active'
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    entries: List[Dict[str, Any]] = []
    for r in rows:
        rel = Path(r["path"])
        src = music_root / rel
        if not src.exists():
            continue
        artist_norm = normalize_text(r["artist"])
        title_norm = normalize_title_for_key(r["title"])
        if not artist_norm or not title_norm:
            continue
        name_norm = normalize_filename_for_match(rel.stem)
        if not name_norm:
            continue
        entries.append(
            {
                "file_id": int(r["file_id"]),
                "rel": rel,
                "src": src,
                "name_norm": name_norm,
                "artist_norm": artist_norm,
                "title_norm": title_norm,
                "codec": r["codec"],
                "bitrate": r["bitrate"],
                "sample_rate": r["sample_rate"],
                "size": r["size"],
                "ext": rel.suffix,
            }
        )

    reporter = ProgressReporter("dedupe_filenames", "scanned", logfp, total=len(entries))
    for idx, entry in enumerate(entries, start=1):
        reporter.update(idx)

    buckets: Dict[str, List[int]] = defaultdict(list)
    for idx, entry in enumerate(entries):
        for key in bucket_keys(entry["name_norm"]):
            buckets[key].append(idx)

    compared: set = set()
    uf = UnionFind(len(entries))
    for bucket in buckets.values():
        for i in range(len(bucket)):
            idx_i = bucket[i]
            entry_i = entries[idx_i]
            for j in range(i + 1, len(bucket)):
                idx_j = bucket[j]
                pair = (idx_i, idx_j) if idx_i < idx_j else (idx_j, idx_i)
                if pair in compared:
                    continue
                compared.add(pair)
                entry_j = entries[idx_j]
                if not can_reach_similarity(len(entry_i["name_norm"]), len(entry_j["name_norm"]), threshold):
                    continue
                tag_match = False
                if entry_i["artist_norm"] == entry_j["artist_norm"]:
                    tag_match = True
                elif entry_i["title_norm"] == entry_j["title_norm"]:
                    tag_match = True
                if not tag_match:
                    continue
                similarity = filename_similarity(entry_i["name_norm"], entry_j["name_norm"])
                if similarity < threshold:
                    continue
                uf.union(idx_i, idx_j)

    groups: Dict[int, List[int]] = defaultdict(list)
    for idx in range(len(entries)):
        groups[uf.find(idx)].append(idx)

    report_path = dedupe_filenames_report_path(run_path)
    report_fp = report_path.open("a", encoding="utf-8")
    moved = 0
    processed_groups = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        processed_groups += 1
        candidates = [entries[idx] for idx in group]
        keeper = max(candidates, key=quality_rank)
        duplicates = [entry for entry in candidates if entry is not keeper]

        group_payload = {
            "dedupe_filenames": {
                "keeper": {
                    "file_id": keeper["file_id"],
                    "path": str(keeper["rel"]),
                },
                "duplicates": [],
                "threshold": threshold,
            }
        }

        for dup in duplicates:
            similarity = filename_similarity(keeper["name_norm"], dup["name_norm"])
            match_basis = "artist" if dup["artist_norm"] == keeper["artist_norm"] else "title"
            group_payload["dedupe_filenames"]["duplicates"].append(
                {
                    "file_id": dup["file_id"],
                    "path": str(dup["rel"]),
                    "similarity": round(similarity, 4),
                    "match_basis": match_basis,
                }
            )

            if not apply:
                jlog(logfp, {"would_quarantine": {"file_id": dup["file_id"], "path": str(dup["rel"])}})
                continue
            dest = unique_quarantine_path(quarantine_root / dup["rel"])
            ensure_dir(dest.parent)
            shutil.move(str(dup["src"]), str(dest))
            con.execute(
                """
                UPDATE files
                SET status='quarantine', quarantine_path=?, original_path=COALESCE(original_path, path)
                WHERE file_id=?
                """,
                (str(dest), dup["file_id"]),
            )
            moved += 1

        jlog(report_fp, group_payload)

    report_fp.close()
    con.commit()
    reporter.finish(processed_groups, {"moved": moved, "apply": apply})
    return 0



def minimal_tag_values(track: sqlite3.Row) -> Dict[str, Any]:
    payload = canonical_tag_payload(track, minimal_only=True)
    track_no = payload.get("track_no")
    try:
        track_no_val = int(track_no) if track_no not in (None, "", 0) else None
    except Exception:
        track_no_val = None
    return {
        "artist": payload.get("artist") or "Unknown Artist",
        "title": payload.get("title") or "Unknown Title",
        "album": payload.get("album") or None,
        "track_no": track_no_val,
        "genre": payload.get("genre") or None,
    }


def populate_id3_minimal(tags: ID3, payload: Dict[str, Any]) -> None:
    tags.clear()
    tags.add(TPE1(encoding=1, text=[payload["artist"]]))
    tags.add(TIT2(encoding=1, text=[payload["title"]]))
    if payload.get("album"):
        tags.add(TALB(encoding=1, text=[payload["album"]]))
    if payload.get("track_no"):
        tags.add(TRCK(encoding=1, text=[str(payload["track_no"]) ]))
    if payload.get("genre"):
        tags.add(TCON(encoding=1, text=[payload["genre"]]))


def write_tags_mp3(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    populate_id3_minimal(tags, payload)
    tags.save(path, v2_version=3, v1=0)


def write_tags_wave(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = WAVE(path)
    try:
        if audio.tags is None:
            audio.add_tags()
    except Exception:
        pass
    if audio.tags is None:
        tags = ID3()
        populate_id3_minimal(tags, payload)
        tags.save(path, v2_version=3, v1=0)
        return
    populate_id3_minimal(audio.tags, payload)
    audio.save(v2_version=3, v1=0)


def write_tags_aiff(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = AIFF(path)
    try:
        if audio.tags is None:
            audio.add_tags()
    except Exception:
        pass
    if audio.tags is None:
        tags = ID3()
        populate_id3_minimal(tags, payload)
        tags.save(path, v2_version=3, v1=0)
        return
    populate_id3_minimal(audio.tags, payload)
    audio.save(v2_version=3, v1=0)


def write_tags_mp4(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    if tags is None:
        return
    tags.clear()
    tags["\xa9ART"] = [payload["artist"]]
    tags["\xa9nam"] = [payload["title"]]
    if payload.get("album"):
        tags["\xa9alb"] = [payload["album"]]
    if payload.get("genre"):
        tags["\xa9gen"] = [payload["genre"]]
    if payload.get("track_no"):
        tags["trkn"] = [(payload["track_no"], 0)]
    audio.save()


def write_tags_flac(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = FLAC(path)
    audio.clear()
    audio.clear_pictures()
    audio["artist"] = [payload["artist"]]
    audio["title"] = [payload["title"]]
    if payload.get("album"):
        audio["album"] = [payload["album"]]
    if payload.get("track_no"):
        audio["tracknumber"] = [str(payload["track_no"]) ]
    if payload.get("genre"):
        audio["genre"] = [payload["genre"]]
    audio.save()


def write_tags_ogg(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = OggVorbis(path)
    audio.clear()
    audio["artist"] = [payload["artist"]]
    audio["title"] = [payload["title"]]
    if payload.get("album"):
        audio["album"] = [payload["album"]]
    if payload.get("track_no"):
        audio["tracknumber"] = [str(payload["track_no"]) ]
    if payload.get("genre"):
        audio["genre"] = [payload["genre"]]
    audio.save()


def write_tags_generic(path: Path, track: sqlite3.Row) -> None:
    payload = minimal_tag_values(track)
    audio = MutagenFile(path, easy=True)
    if not audio:
        return
    try:
        audio.clear()
    except Exception:
        if audio.tags is not None:
            audio.tags.clear()
    audio["artist"] = [payload["artist"]]
    audio["title"] = [payload["title"]]
    if payload.get("album"):
        audio["album"] = [payload["album"]]
    if payload.get("track_no"):
        audio["tracknumber"] = [str(payload["track_no"]) ]
    if payload.get("genre"):
        audio["genre"] = [payload["genre"]]
    audio.save()


def write_tags_minimal(path: Path, track: sqlite3.Row) -> None:
    suffix = path.suffix.lower()
    if suffix == ".mp3":
        write_tags_mp3(path, track)
    elif suffix in {".m4a", ".mp4"}:
        write_tags_mp4(path, track)
    elif suffix == ".flac":
        write_tags_flac(path, track)
    elif suffix == ".ogg":
        write_tags_ogg(path, track)
    elif suffix == ".wav":
        write_tags_wave(path, track)
    elif suffix in {".aiff", ".aif"}:
        write_tags_aiff(path, track)
    else:
        write_tags_generic(path, track)


def canonical_tag_payload(track: sqlite3.Row, minimal_only: bool = False) -> Dict[str, Any]:
    artist = normalize_repeated_tokens(track["canonical_artist"], allow_pair=False)
    title = track["canonical_title"]
    payload = {
        "artist": artist,
        "title": title,
        "album": track["canonical_album"],
        "album_artist": track["canonical_album_artist"],
        "year": track["canonical_year"],
        "track_no": track["canonical_track_no"],
        "disc_no": track["canonical_disc_no"],
        "genre": track["canonical_genre"],
    }
    if minimal_only:
        return {
            "artist": payload["artist"],
            "title": payload["title"],
            "album": payload["album"],
            "track_no": payload["track_no"],
            "genre": payload["genre"],
        }
    return payload


def diff_tag_payload(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    changes: Dict[str, Dict[str, Any]] = {}
    for key, value in after.items():
        before_val = before.get(key)
        if before_val is None and value in (None, "", 0):
            continue
        if before_val != value:
            changes[key] = {"before": before_val, "after": value}
    return changes


def cmd_normalize_tags(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    run_path: Path,
    logfp,
    apply: bool,
    include_all: bool = False,
) -> int:
    if include_all:
        rows = con.execute(
            """
            SELECT f.file_id, f.path, f.keep_flag, f.track_id, f.status, f.codec,
                   p.ffprobe_stderr
            FROM files f
            LEFT JOIN probes p ON p.file_id=f.file_id
            WHERE f.root_id=? AND f.status='active'
            ORDER BY f.file_id ASC
            """,
            (root_id,),
        ).fetchall()
    else:
        rows = con.execute(
            """
            SELECT f.file_id, f.path, f.keep_flag, f.track_id, f.status, f.codec,
                   p.ffprobe_stderr
            FROM files f
            LEFT JOIN probes p ON p.file_id=f.file_id
            WHERE f.root_id=? AND f.keep_flag=1 AND f.status='active'
            ORDER BY f.file_id ASC
            """,
            (root_id,),
        ).fetchall()

    reporter = ProgressReporter("normalize_tags", "processed", logfp, total=len(rows))
    processed = 0
    updated = 0
    change_log = tag_change_log_path(run_path)
    change_fp = change_log.open("a", encoding="utf-8")
    for r in rows:
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        path = music_root / rel
        track = con.execute("SELECT * FROM tracks WHERE track_id=?", (r["track_id"],)).fetchone()
        processed += 1
        if not track or not path.exists():
            reporter.update(processed, rel)
            continue
        probe_err_raw = r["ffprobe_stderr"]
        probe_err = (probe_err_raw or "").strip() if probe_err_raw is not None else ""
        if probe_err_raw is None:
            try:
                probe_err, _mins = probe_and_update(con, file_id, path)
                probe_err = (probe_err or "").strip()
            except Exception as exc:
                probe_err = f"probe_failed:{repr(exc)}"

        remuxed = False
        remux_backup = None
        if probe_err:
            jlog(
                logfp,
                {"probe_error": {"file_id": file_id, "path": str(rel), "ffprobe_stderr": probe_err}},
            )
            if apply:
                ok, backup_path, detail = remux_audio(path, rel, run_path)
                if ok:
                    remuxed = True
                    remux_backup = str(backup_path) if backup_path else None
                    jlog(
                        logfp,
                        {
                            "remux_audio": {
                                "file_id": file_id,
                                "path": str(rel),
                                "backup_path": remux_backup,
                            }
                        },
                    )
                    try:
                        probe_err_after, _mins = probe_and_update(con, file_id, path)
                        probe_err_after = (probe_err_after or "").strip()
                        if probe_err_after:
                            jlog(
                                logfp,
                                {
                                    "probe_error_after_remux": {
                                        "file_id": file_id,
                                        "path": str(rel),
                                        "ffprobe_stderr": probe_err_after,
                                    }
                                },
                            )
                    except Exception as exc:
                        jlog(
                            logfp,
                            {
                                "probe_error_after_remux": {
                                    "file_id": file_id,
                                    "path": str(rel),
                                    "ffprobe_stderr": f"probe_failed:{repr(exc)}",
                                }
                            },
                        )
                else:
                    jlog(
                        logfp,
                        {
                            "remux_failed": {
                                "file_id": file_id,
                                "path": str(rel),
                                "detail": detail,
                            }
                        },
                    )
            else:
                jlog(logfp, {"would_remux": {"file_id": file_id, "path": str(rel)}})

        before_tags = read_tags(path) or {}
        if before_tags.get("_error"):
            before_tags = {}
        desired = canonical_tag_payload(track, minimal_only=True)
        changes = diff_tag_payload(before_tags, desired)
        if changes:
            jlog(
                change_fp,
                {
                    "tag_change": {
                        "file_id": file_id,
                        "path": str(rel),
                        "changes": changes,
                        "apply": apply,
                    }
                },
            )
        if not apply:
            jlog(logfp, {"would_normalize_tags": {"file_id": file_id, "path": str(rel)}})
            reporter.update(processed, rel)
            continue
        try:
            write_tags_minimal(path, track)
            con.execute(
                "INSERT INTO tag_writes(file_id, write_utc, tag_version, wrote_ok, detail) VALUES(?,?,?,?,?)",
                (
                    file_id,
                    utc_now(),
                    "normalized-minimal",
                    1,
                    json.dumps(
                        {
                            "ok": True,
                            "minimal": True,
                            "remuxed": remuxed,
                            "remux_backup": remux_backup,
                            "probe_error": probe_err or None,
                        }
                    ),
                ),
            )
            updated += 1
        except Exception as e:
            con.execute(
                "INSERT INTO tag_writes(file_id, write_utc, tag_version, wrote_ok, detail) VALUES(?,?,?,?,?)",
                (
                    file_id,
                    utc_now(),
                    "normalized-minimal",
                    0,
                    json.dumps(
                        {
                            "error": repr(e),
                            "minimal": True,
                            "remuxed": remuxed,
                            "remux_backup": remux_backup,
                            "probe_error": probe_err or None,
                        }
                    ),
                ),
            )
        reporter.update(processed, rel)
    change_fp.close()
    con.commit()
    reporter.finish(processed, {"updated": updated, "apply": apply})
    return 0


def cmd_quarantine(con: sqlite3.Connection, root_id: int, music_root: Path, workspace: Path, logfp, apply: bool) -> int:
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.track_id
        FROM files f
        WHERE f.root_id=? AND f.status='active' AND f.keep_flag=0 AND f.track_id IS NOT NULL
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    reporter = ProgressReporter("quarantine", "processed", logfp, total=len(rows))
    processed = 0
    moved = 0
    for r in rows:
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        path = music_root / rel
        processed += 1
        if not path.exists():
            con.execute("UPDATE files SET status='missing' WHERE file_id=?", (file_id,))
            reporter.update(processed, rel)
            continue
        quarantine_root = ensure_dir(workspace / "quarantine" / "duplicates" / str(r["track_id"]))
        target = quarantine_root / safe_filename(path.name)
        if not apply:
            jlog(logfp, {"would_quarantine": {"file_id": file_id, "path": str(rel), "target": str(target)}})
            reporter.update(processed, rel)
            continue
        ensure_dir(target.parent)
        shutil.move(str(path), str(target))
        con.execute(
            """
            UPDATE files
            SET status='quarantine', quarantine_path=?, original_path=COALESCE(original_path, path)
            WHERE file_id=?
            """,
            (str(target), file_id),
        )
        moved += 1
        reporter.update(processed, rel)
    con.commit()
    reporter.finish(processed, {"moved": moved, "apply": apply})
    return 0


def cmd_dedupe_titles(con: sqlite3.Connection, root_id: int, music_root: Path, workspace: Path, logfp, apply: bool) -> int:
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.codec, f.bitrate, f.sample_rate, f.duration_sec,
               t.artist, t.album, t.album_artist, t.title, t.year, t.compilation
        FROM files f
        LEFT JOIN file_tags t ON t.file_id=f.file_id
        WHERE f.root_id=? AND f.status='active'
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    groups: Dict[str, List[sqlite3.Row]] = {}
    for r in rows:
        artist_source = r["album_artist"] or r["artist"] or ""
        artist_key = normalize_text(primary_artist(artist_source))
        title_key = normalize_title_for_key(r["title"])
        if not artist_key or not title_key:
            fallback = normalize_text(Path(r["path"]).stem)
            if fallback:
                key = fallback
            else:
                continue
        else:
            key = f"{artist_key}|{title_key}"
        groups.setdefault(key, []).append(r)

    reporter = ProgressReporter("dedupe_titles", "processed", logfp, total=len(groups))
    processed = 0
    moved = 0

    for key, items in groups.items():
        processed += 1
        if len(items) == 1:
            reporter.update(processed)
            continue

        def sort_key(row: sqlite3.Row) -> Tuple[int, int, int, float]:
            compilation = int(row["compilation"] or 0)
            artist_source = row["album_artist"] or row["artist"] or ""
            artist_match = 1 if normalize_text(primary_artist(artist_source)) == key.split("|", 1)[0] else 0
            year = row["year"] or 9999
            score = quality_score(row["codec"], row["bitrate"], row["sample_rate"], compilation, row["duration_sec"])
            return (compilation, -artist_match, year, -score)

        items_sorted = sorted(items, key=sort_key)
        winner = items_sorted[0]
        for r in items_sorted[1:]:
            rel = Path(r["path"])
            src = music_root / rel
            if not src.exists():
                con.execute("UPDATE files SET status='missing' WHERE file_id=?", (int(r["file_id"]),))
                continue
            quarantine_root = ensure_dir(workspace / "quarantine" / "title_dupes" / safe_filename(key)[:120])
            target = quarantine_root / safe_filename(src.name)
            if not apply:
                jlog(logfp, {"would_quarantine": {"file_id": int(r["file_id"]), "path": str(rel), "target": str(target)}})
                continue
            ensure_dir(target.parent)
            shutil.move(str(src), str(target))
            con.execute(
                """
                UPDATE files
                SET status='quarantine', quarantine_path=?, original_path=COALESCE(original_path, path)
                WHERE file_id=?
                """,
                (str(target), int(r["file_id"])),
            )
            moved += 1
        reporter.update(processed)

    con.commit()
    reporter.finish(processed, {"moved": moved, "apply": apply})
    return 0


def cmd_normalize_filenames(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    run_path: Path,
    logfp,
    apply: bool,
) -> int:
    rows = con.execute(
        """
        SELECT f.file_id, f.path, f.track_id
        FROM files f
        WHERE f.root_id=? AND f.status='active'
        ORDER BY f.file_id ASC
        """,
        (root_id,),
    ).fetchall()

    reporter = ProgressReporter("normalize_filenames", "processed", logfp, total=len(rows))
    processed = 0
    moved = 0

    session_meta = load_session_meta(run_path) or {}
    session_folder = session_meta.get("session_folder")
    run_id = run_id_from_dir(run_path) or run_id_default()
    if not session_folder:
        sessions = list_normalized_sessions(music_root)
        if sessions:
            choice = prompt_choice(
                f"Detected an existing normalized session: {sessions[0].name}",
                {
                    "r": "Resume using existing session",
                    "a": "Archive existing sessions and start new",
                },
            )
            if choice == "r":
                session_folder = sessions[0].name
            else:
                history_dir = history_run_dir(run_id)
                for session in sessions:
                    archive_path(session, history_dir)
        if not session_folder:
            run_prefix = "_".join(run_id.split("_")[:2])
            base_name = safe_filename(f"normalized_{run_prefix}")
            session_folder = base_name
            counter = 1
            while (music_root / session_folder).exists():
                session_folder = f"{base_name}_{counter}"
                counter += 1
            session_meta = {
                "run_id": run_id,
                "session_folder": session_folder,
                "created_utc": utc_now(),
            }
            save_session_meta(run_path, session_meta)
            con.execute(
                "UPDATE runs SET session_folder=? WHERE run_id=?",
                (session_folder, run_id),
            )
    if session_folder and not session_meta.get("session_folder"):
        session_meta = {
            "run_id": run_id,
            "session_folder": session_folder,
            "created_utc": utc_now(),
        }
        save_session_meta(run_path, session_meta)
        con.execute(
            "UPDATE runs SET session_folder=? WHERE run_id=?",
            (session_folder, run_id),
        )

    def truncate_component(value: str, max_len: int) -> str:
        if len(value) <= max_len:
            return value
        if max_len <= 1:
            return value[:max_len]
        trimmed = value[: max_len - 1].rstrip("._-=")
        if not trimmed:
            trimmed = value[: max_len - 1]
        return f"{trimmed}_"

    def is_path_available(candidate_rel: Path, file_id: int, src: Path) -> bool:
        row = con.execute(
            "SELECT file_id FROM files WHERE root_id=? AND path=?",
            (root_id, str(candidate_rel)),
        ).fetchone()
        if row and int(row["file_id"]) != file_id:
            return False
        candidate_abs = music_root / candidate_rel
        try:
            if candidate_abs.exists() and candidate_abs != src:
                return False
        except OSError as exc:
            if exc.errno == 36:
                return False
            raise
        return True

    def unique_dest_path(dest_rel: Path, file_id: int, src: Path) -> Path:
        if is_path_available(dest_rel, file_id, src):
            return dest_rel
        stem = dest_rel.stem
        suffix = dest_rel.suffix
        parent = dest_rel.parent
        for i in range(1, 1000):
            candidate_rel = parent / f"{stem}_{i}{suffix}"
            if is_path_available(candidate_rel, file_id, src):
                return candidate_rel
        fallback_stem = truncate_component(f"{stem}_{file_id}", 180)
        candidate_rel = parent / f"{fallback_stem}{suffix}"
        if is_path_available(candidate_rel, file_id, src):
            return candidate_rel
        raise RuntimeError(f"Unable to resolve unique filename for {dest_rel}")

    for r in rows:
        file_id = int(r["file_id"])
        rel = Path(r["path"])
        src = music_root / rel
        processed += 1
        if not src.exists():
            reporter.update(processed, rel)
            continue
        track = None
        if r["track_id"] is not None:
            track = con.execute("SELECT * FROM tracks WHERE track_id=?", (r["track_id"],)).fetchone()

        tags = None
        if track:
            tags = read_tags(src)
            if tags and not tags.get("_error"):
                tag_artist = tags.get("artist")
                tag_title = tags.get("title")
                if tag_artist and tag_title:
                    track_artist = track["canonical_artist"]
                    track_title = track["canonical_title"]
                    artist_match = normalize_text(tag_artist) == normalize_text(track_artist)
                    title_match = normalize_title_full(tag_title) == normalize_title_full(track_title)
                    if not (artist_match and title_match):
                        jlog(
                            logfp,
                            {
                                "normalize_filenames_tag_override": {
                                    "file_id": file_id,
                                    "path": str(rel),
                                    "track_artist": track_artist,
                                    "track_title": track_title,
                                    "tag_artist": tag_artist,
                                    "tag_title": tag_title,
                                }
                            },
                        )
                        artist = choose_track_artist(tag_artist)
                        raw_title = tag_title
                    else:
                        artist = choose_track_artist(track_artist)
                        raw_title = track_title
                else:
                    artist = choose_track_artist(track["canonical_artist"])
                    raw_title = track["canonical_title"]
            else:
                artist = choose_track_artist(track["canonical_artist"])
                raw_title = track["canonical_title"]
        else:
            tags = read_tags(src)
            if tags is None:
                reporter.update(processed, rel)
                continue
            if tags.get("_error"):
                reporter.update(processed, rel)
                continue
            artist = choose_track_artist(tags.get("artist"))
            raw_title = tags.get("title")

        title_base, qualifier = split_title_qualifier(raw_title, src.stem)

        artist = truncate_component(safe_filename(artist), 80)
        title = truncate_component(safe_filename(title_base), 120)
        ext = src.suffix.lower()

        stem = f"{artist}-{title}"
        if qualifier:
            stem = f"{stem}_({safe_filename(qualifier)})"

        dest_rel = Path(session_folder) / f"{stem}{ext}"
        dest_rel = unique_dest_path(dest_rel, file_id, src)
        if len(str(dest_rel)) > 230:
            overflow = len(str(dest_rel)) - 230
            title = truncate_component(title, max(30, len(title) - overflow))
            stem = f"{artist}-{title}"
            if qualifier:
                stem = f"{stem}_({safe_filename(qualifier)})"
            dest_rel = Path(session_folder) / f"{stem}{ext}"
            dest_rel = unique_dest_path(dest_rel, file_id, src)
        dest = music_root / dest_rel
        if dest == src:
            reporter.update(processed, rel)
            continue
        if not apply:
            jlog(logfp, {"would_rename": {"file_id": file_id, "from": str(rel), "to": str(dest_rel)}})
            reporter.update(processed, rel)
            continue
        ensure_dir(dest.parent)
        shutil.move(str(src), str(dest))
        con.execute(
            "UPDATE files SET path=?, original_path=COALESCE(original_path, ?) WHERE file_id=?",
            (str(dest_rel), str(rel), file_id),
        )
        moved += 1
        reporter.update(processed, rel)
    con.commit()
    reporter.finish(processed, {"moved": moved, "apply": apply})
    return 0


def cmd_cleanup(con: sqlite3.Connection, root_id: int, music_root: Path, logfp, apply: bool) -> int:
    reporter = ProgressReporter("cleanup", "scanned", logfp, total=None)
    scanned = 0
    removed = 0

    for root, dirs, files in os.walk(music_root):
        base = Path(root)
        for name in files:
            path = base / name
            scanned += 1
            suffix = path.suffix.lower()
            lname = name.lower()
            if suffix not in JUNK_EXTS and lname not in JUNK_NAMES:
                reporter.update(scanned, path.relative_to(music_root))
                continue
            if not apply:
                jlog(logfp, {"would_delete": {"path": str(path.relative_to(music_root))}})
                reporter.update(scanned, path.relative_to(music_root))
                continue
            try:
                path.unlink()
                removed += 1
            except Exception:
                reporter.update(scanned, path.relative_to(music_root))
                continue
            reporter.update(scanned, path.relative_to(music_root))

    removed_dirs = 0
    for root, dirs, files in os.walk(music_root, topdown=False):
        path = Path(root)
        if path == music_root:
            continue
        try:
            if any(path.iterdir()):
                continue
        except Exception:
            continue
        if not apply:
            jlog(logfp, {"would_rmdir": {"path": str(path.relative_to(music_root))}})
            continue
        try:
            path.rmdir()
            removed_dirs += 1
        except Exception:
            continue

    reporter.finish(scanned, {"removed": removed, "removed_dirs": removed_dirs, "apply": apply})
    return 0


def cmd_summary(con: sqlite3.Connection, root_id: int) -> Dict[str, Any]:
    total = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=?", (root_id,)).fetchone()["n"]
    active = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=? AND status='active'", (root_id,)).fetchone()["n"]
    missing = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=? AND status='missing'", (root_id,)).fetchone()["n"]
    quarantine = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=? AND status='quarantine'", (root_id,)).fetchone()["n"]
    keepers = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=? AND keep_flag=1", (root_id,)).fetchone()["n"]
    return {
        "files": {"total": total, "active": active, "missing": missing, "quarantine": quarantine},
        "dedupe": {"keepers": keepers},
    }


def latest_log_line(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("rb") as fp:
            fp.seek(0, os.SEEK_END)
            size = fp.tell()
            fp.seek(max(0, size - 8192))
            data = fp.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    lines = [line for line in data.splitlines() if line.strip()]
    for line in reversed(lines):
        try:
            return json.loads(line)
        except Exception:
            continue
    return None


def latest_log_entry(path: Path, keys: Tuple[str, ...]) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("rb") as fp:
            fp.seek(0, os.SEEK_END)
            size = fp.tell()
            fp.seek(max(0, size - 65536))
            data = fp.read().decode("utf-8", errors="replace")
    except Exception:
        return None
    lines = [line for line in data.splitlines() if line.strip()]
    for line in reversed(lines):
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if any(k in obj for k in keys):
            return obj
    return None


def latest_log_path(workspace: Path, cmd: str, run_path: Optional[Path] = None) -> Optional[Path]:
    if run_path:
        candidate = run_path / "logs" / f"{cmd}.jsonl"
        return candidate if candidate.exists() else None
    for run_dir in list_run_dirs(workspace):
        candidate = run_dir / "logs" / f"{cmd}.jsonl"
        if candidate.exists():
            return candidate
    return None


def archive_log(path: Path, archive_dir: Path) -> Optional[Path]:
    if not path.exists():
        return None
    ensure_dir(archive_dir)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    target = archive_dir / f"{path.stem}_{timestamp}.jsonl"
    shutil.move(str(path), str(target))
    return target


def history_run_dir(run_id: str) -> Path:
    return ensure_dir(history_root() / f"djlib_{run_id}")


def archive_path(path: Path, history_dir: Path) -> Optional[Path]:
    if not path.exists():
        return None
    ensure_dir(history_dir)
    target = history_dir / path.name
    if target.exists():
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        target = history_dir / f"{path.name}_{timestamp}"
    shutil.move(str(path), str(target))
    return target


def archive_run_dirs(workspace: Path, history_dir: Path, keep_latest: int = 1) -> None:
    run_dirs = list_run_dirs(workspace)
    for old in run_dirs[keep_latest:]:
        archive_path(old, history_dir)


def archive_legacy_logs(workspace: Path, history_dir: Path) -> None:
    legacy_logs = workspace / "logs"
    if legacy_logs.exists():
        archive_path(legacy_logs, history_dir)


def archive_residuals(workspace: Path, music_root: Path, run_id: str, keep_latest: int = 1) -> None:
    history_dir = history_run_dir(run_id)
    archive_run_dirs(workspace, history_dir, keep_latest=keep_latest)
    archive_legacy_logs(workspace, history_dir)
    for legacy in (workspace / "checkpoints", workspace / "output"):
        if legacy.exists() and legacy.is_dir():
            archive_path(legacy, history_dir)


def list_normalized_sessions(music_root: Path) -> List[Path]:
    return sorted(
        (p for p in music_root.glob("normalized_*") if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def is_log_done_for(path: Path, done_key: str) -> bool:
    if not path.exists():
        return False
    needle = f"\"{done_key}\""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fp:
            for line in fp:
                if needle in line:
                    return True
    except Exception:
        return False
    return False


def maybe_prompt_interrupted(log_path: Path, done_key: str, prompt: bool, archive_dir: Path, label: str) -> None:
    if not prompt:
        return
    if log_path.exists() and not is_log_done_for(log_path, done_key):
        choice = prompt_choice(
            f"Detected an interrupted {label} log.",
            {
                "r": "Resume using existing log",
                "n": "Start a new run (archive old log)",
            },
        )
        if choice == "n":
            archive_log(log_path, archive_dir)


def prompt_choice(prompt: str, choices: Dict[str, str]) -> str:
    while True:
        print(prompt, file=sys.stderr)
        for key, label in choices.items():
            print(f"  [{key}] {label}", file=sys.stderr)
        resp = input("Choice: ").strip().lower()
        if resp in choices:
            return resp
        print("Invalid choice. Try again.", file=sys.stderr)


def _format_duration(seconds: Optional[float]) -> Optional[str]:
    if seconds is None or seconds < 0:
        return None
    seconds = int(seconds)
    mins, sec = divmod(seconds, 60)
    hrs, mins = divmod(mins, 60)
    if hrs:
        return f"{hrs:d}h{mins:02d}m{sec:02d}s"
    return f"{mins:d}m{sec:02d}s"


def _estimate_progress(con: sqlite3.Connection, root_id: int, cmd: str, last: Dict[str, Any]) -> Dict[str, Any]:
    progress_map = {
        "scan": ("files", "scan_progress", "scan"),
        "probe": ("files", "probe_progress", "probe"),
        "tags": ("files", "tags_progress", "tags"),
    }
    if cmd not in progress_map:
        return {}
    total = con.execute("SELECT COUNT(*) AS n FROM files WHERE root_id=?", (root_id,)).fetchone()["n"]
    _, prog_key, done_key = progress_map[cmd]
    if prog_key in last:
        done = last[prog_key].get("seen") or last[prog_key].get("probed") or last[prog_key].get("tagged")
    elif done_key in last:
        done = last[done_key].get("seen") or last[done_key].get("probed") or last[done_key].get("tagged")
    else:
        return {"total": total}
    return {"total": total, "done": done}


def cmd_progress(workspace: Path, cmd: Optional[str], follow: bool, db_path: Optional[Path] = None) -> Dict[str, Any]:
    cmds = [cmd] if cmd else ["scan", "probe", "tags", "run"]
    if follow:
        if not cmd:
            die("progress --follow requires a command scope (scan/probe/tags/run)")
        cmd_name = str(cmd)
        path = latest_log_path(workspace, cmd_name)
        if not path:
            return {cmd_name: {"error": "no log found"}}
        payload = latest_log_line(path)
        if payload is not None:
            print(json.dumps(payload, ensure_ascii=True))
        with path.open("r", encoding="utf-8", errors="replace") as fp:
            fp.seek(0, os.SEEK_END)
            while True:
                line = fp.readline()
                if line:
                    print(line.rstrip())
                    continue
                time.sleep(0.5)
        return {}
    out: Dict[str, Any] = {}
    con = None
    if db_path and cmd in {"scan", "probe", "tags"}:
        try:
            con = connect_db_readonly(db_path)
        except sqlite3.OperationalError:
            con = None
    try:
        for name in cmds:
            path = latest_log_path(workspace, name)
            log_source = name
            if not path and name in {"scan", "probe", "tags"}:
                path = latest_log_path(workspace, "run")
                log_source = "run"
            if not path:
                out[name] = {"error": "no log found"}
                continue
            if name in {"scan", "probe", "tags"}:
                payload = latest_log_entry(path, (f"{name}_progress", name))
            else:
                payload = latest_log_line(path)
            record = {
                "log": str(path),
                "log_source": log_source,
                "last": payload if payload is not None else {"error": "no parseable log line"},
            }
            if con and payload is not None and name in {"scan", "probe", "tags"}:
                try:
                    root_row = con.execute("SELECT root_id FROM roots ORDER BY root_id DESC LIMIT 1").fetchone()
                    if root_row:
                        progress = _estimate_progress(con, int(root_row["root_id"]), name, payload)
                        if progress.get("total") and progress.get("done") is not None:
                            record["progress"] = progress
                            record["progress"]["remaining"] = max(0, progress["total"] - int(progress.get("done") or 0))
                except sqlite3.OperationalError:
                    pass
            if name in {"scan", "probe", "tags"}:
                start = latest_log_entry(path, (f"{name}_start",))
                if start:
                    started_utc = start.get(f"{name}_start", {}).get("started_utc")
                    if started_utc:
                        elapsed = utc_now() - int(started_utc)
                        record["elapsed"] = _format_duration(elapsed)
                        progress = record.get("progress")
                        if progress and progress.get("done") and elapsed > 0:
                            rate = float(progress["done"]) / float(elapsed)
                            remaining = progress.get("remaining")
                            if remaining is not None and rate > 0:
                                record["eta"] = _format_duration(float(remaining) / rate)
            out[name] = record
        return out
    finally:
        if con:
            con.close()


def cmd_logs(workspace: Path, limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for run_path in list_run_dirs(workspace):
        log_dir = run_path / "logs"
        if not log_dir.exists():
            continue
        for path in sorted(log_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
            last = latest_log_line(path)
            out.append(
                {
                    "log": str(path),
                    "run_dir": str(run_path),
                    "run_id": run_id_from_dir(run_path),
                    "mtime_utc": int(path.stat().st_mtime),
                    "last": last if last is not None else {"error": "no parseable log line"},
                }
            )
    out.sort(key=lambda item: item["mtime_utc"], reverse=True)
    return out[:limit]


def cmd_explain(con: sqlite3.Connection, file_id: int) -> Dict[str, Any]:
    f = con.execute("SELECT * FROM files WHERE file_id=?", (file_id,)).fetchone()
    if not f:
        return {"error": f"file_id {file_id} not found"}
    t = con.execute("SELECT * FROM file_tags WHERE file_id=?", (file_id,)).fetchone()
    p = con.execute("SELECT * FROM probes WHERE file_id=?", (file_id,)).fetchone()
    track = con.execute("SELECT * FROM tracks WHERE track_id=?", (f["track_id"],)).fetchone() if f["track_id"] else None
    return {
        "file": dict(f),
        "tags": dict(t) if t else None,
        "probe": dict(p) if p else None,
        "track": dict(track) if track else None,
    }


def runbook_log_path(workspace: Path) -> Path:
    return workspace / "runbook_history.jsonl"


def append_runbook_history(workspace: Path, entry: Dict[str, Any]) -> None:
    path = runbook_log_path(workspace)
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as fp:
        jlog(fp, entry)


def record_runbook_entry(con: sqlite3.Connection, entry: Dict[str, Any]) -> None:
    con.execute(
        """
        INSERT INTO runbooks(
            run_id,
            created_utc,
            operator,
            problem_json,
            theories_json,
            tests_json,
            plan,
            rollback_plan,
            verification_json,
            resolution,
            category,
            escalation_level,
            escalation_notes
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            entry.get("run_id"),
            entry.get("created_utc"),
            entry.get("operator"),
            json.dumps(entry.get("problem") or {}, ensure_ascii=True),
            json.dumps(entry.get("theories") or [], ensure_ascii=True),
            json.dumps(entry.get("tests") or [], ensure_ascii=True),
            entry.get("plan"),
            entry.get("rollback_plan"),
            json.dumps(entry.get("verification") or {}, ensure_ascii=True),
            entry.get("resolution"),
            entry.get("category"),
            entry.get("escalation_level"),
            entry.get("escalation_notes"),
        ),
    )
    con.commit()


def collect_diagnostics(con: sqlite3.Connection, music_root: Path, root_id: int) -> Dict[str, Any]:
    diagnostics: List[Dict[str, Any]] = []
    root_exists = music_root.exists()
    diagnostics.append({"name": "music_root_exists", "ok": root_exists, "detail": str(music_root)})

    disk_info = {}
    if root_exists:
        usage = shutil.disk_usage(music_root)
        disk_info = {
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
        }
    diagnostics.append(
        {
            "name": "disk_space_ok",
            "ok": bool(disk_info and disk_info.get("free_gb", 0) >= 1.0),
            "detail": disk_info,
        }
    )

    db_ok = True
    try:
        con.execute("CREATE TEMP TABLE IF NOT EXISTS _djlib_tmp(x INTEGER)")
        con.execute("DELETE FROM _djlib_tmp")
    except Exception as exc:
        db_ok = False
        diagnostics.append({"name": "db_writable", "ok": False, "detail": repr(exc)})
    else:
        diagnostics.append({"name": "db_writable", "ok": True, "detail": "ok"})

    summary = cmd_summary(con, root_id)
    diagnostics.append(
        {
            "name": "files_total",
            "ok": summary["files"]["total"] > 0,
            "detail": summary["files"],
        }
    )
    diagnostics.append(
        {
            "name": "files_missing",
            "ok": summary["files"]["missing"] == 0,
            "detail": summary["files"]["missing"],
        }
    )
    diagnostics.append(
        {
            "name": "files_quarantine",
            "ok": True,
            "detail": summary["files"]["quarantine"],
        }
    )

    missing_tags = con.execute(
        """
        SELECT COUNT(*) AS n
        FROM files f
        LEFT JOIN file_tags t ON t.file_id=f.file_id
        WHERE f.root_id=? AND f.status='active' AND (t.artist IS NULL OR t.title IS NULL)
        """,
        (root_id,),
    ).fetchone()["n"]
    diagnostics.append({"name": "missing_tags", "ok": missing_tags == 0, "detail": missing_tags})

    tag_errors = con.execute(
        """
        SELECT COUNT(*) AS n
        FROM tag_writes w
        JOIN files f ON f.file_id=w.file_id
        WHERE f.root_id=? AND w.wrote_ok=0
        """,
        (root_id,),
    ).fetchone()["n"]
    diagnostics.append({"name": "tag_write_errors", "ok": tag_errors == 0, "detail": tag_errors})

    diagnostics.append(
        {"name": "exiftool_available", "ok": shutil.which("exiftool") is not None, "detail": None}
    )
    diagnostics.append(
        {"name": "fpcalc_available", "ok": shutil.which("fpcalc") is not None, "detail": None}
    )

    return {"summary": summary, "diagnostics": diagnostics}


def build_theories(diagnostics: List[Dict[str, Any]]) -> List[str]:
    theories: List[str] = []
    diag_map = {d["name"]: d for d in diagnostics}

    if not diag_map.get("music_root_exists", {}).get("ok"):
        theories.append("Music root is unavailable (drive not mounted or path incorrect).")
    if not diag_map.get("disk_space_ok", {}).get("ok"):
        theories.append("Insufficient disk space is preventing file operations.")
    if not diag_map.get("db_writable", {}).get("ok"):
        theories.append("Database is not writable (permissions or lock issue).")
    if diag_map.get("files_total", {}).get("detail", {}).get("total", 0) == 0:
        theories.append("No files registered for this root (scan not run or wrong root).")
    if diag_map.get("files_missing", {}).get("detail", 0) > 0:
        theories.append("Files missing from disk (drive offline or files moved).")
    if diag_map.get("missing_tags", {}).get("detail", 0) > 0:
        theories.append("Tags missing or unreadable (unsupported format or corrupt tags).")
    if diag_map.get("tag_write_errors", {}).get("detail", 0) > 0:
        theories.append("Tag writes failing (permissions, locks, or file corruption).")
    if not diag_map.get("exiftool_available", {}).get("ok"):
        theories.append("ExifTool missing; metadata fallback may be incomplete.")
    if not diag_map.get("fpcalc_available", {}).get("ok"):
        theories.append("fpcalc missing; AcoustID validation disabled.")
    if not theories:
        theories.append("No obvious faults detected; investigate recent changes or metadata inconsistencies.")
    if len(theories) > 8:
        theories = theories[:8]
    return theories


def summarize_tests(diagnostics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    tests = []
    for diag in diagnostics[:8]:
        tests.append({"test": diag["name"], "ok": diag["ok"], "detail": diag.get("detail")})
    return tests


def needs_escalation(diagnostics: List[Dict[str, Any]]) -> Optional[str]:
    critical = {"music_root_exists", "disk_space_ok", "db_writable"}
    for diag in diagnostics:
        if diag["name"] in critical and not diag["ok"]:
            return "L2"
    return None


def verify_functionality(con: sqlite3.Connection, root_id: int) -> Dict[str, Any]:
    summary = cmd_summary(con, root_id)
    verification = {
        "summary": summary,
        "full_ok": summary["files"]["active"] > 0 and summary["files"]["missing"] == 0,
    }
    return verification


def parse_search_terms(query: Optional[str]) -> List[str]:
    if not query:
        return []
    return [normalize_text(term) for term in re.split(r"\s+", query.strip()) if term.strip()]


def match_terms(value: Optional[str], terms: List[str]) -> bool:
    if not terms:
        return True
    norm = normalize_text(value or "")
    return all(term in norm for term in terms)


def match_artist_terms(artist: str, aliases: List[str], terms: List[str]) -> bool:
    if not terms:
        return True
    candidates = [artist] + aliases
    norms = [normalize_text(c) for c in candidates if c]
    return all(any(term in norm for norm in norms) for term in terms)


def load_artist_aliases(con: sqlite3.Connection) -> Dict[str, List[str]]:
    rows = con.execute(
        "SELECT canonical_artist_norm, alias_artist FROM artist_aliases ORDER BY alias_artist"
    ).fetchall()
    alias_map: Dict[str, List[str]] = {}
    for row in rows:
        canonical_norm = row["canonical_artist_norm"]
        alias_map.setdefault(canonical_norm, []).append(row["alias_artist"])
    return alias_map


def build_artist_alias_groups(
    con: sqlite3.Connection,
    search_field: str,
    terms: List[str],
) -> List[Dict[str, Any]]:
    alias_map = load_artist_aliases(con)
    tracks = con.execute(
        """
        SELECT track_id, canonical_artist, canonical_title, canonical_album, canonical_year
        FROM tracks
        ORDER BY canonical_artist, canonical_title
        """
    ).fetchall()
    groups: Dict[str, Dict[str, Any]] = {}

    for track in tracks:
        artist = track["canonical_artist"]
        artist_norm = normalize_text(artist)
        aliases = alias_map.get(artist_norm, [])

        if search_field == "artist":
            if not match_artist_terms(artist, aliases, terms):
                continue
            key = artist
        elif search_field == "title":
            if not match_terms(track["canonical_title"], terms):
                continue
            key = track["canonical_title"] or "Unknown Title"
        elif search_field == "album":
            if not match_terms(track["canonical_album"], terms):
                continue
            key = track["canonical_album"] or "Unknown Album"
        elif search_field == "year":
            if not match_terms(str(track["canonical_year"] or ""), terms):
                continue
            key = str(track["canonical_year"] or "Unknown Year")
        else:
            continue

        group = groups.setdefault(key, {"key": key, "tracks": [], "artists": {}})
        group["tracks"].append(track)
        if artist not in group["artists"]:
            group["artists"][artist] = {"aliases": list(aliases)}

    return sorted(groups.values(), key=lambda g: str(g["key"]).casefold())


def prompt_yes_no(prompt: str, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    while True:
        resp = input(f"{prompt} [{suffix}]: ").strip().lower()
        if not resp:
            return default
        if resp in {"y", "yes"}:
            return True
        if resp in {"n", "no"}:
            return False


def render_sop(playscript: bool = False) -> str:
    lines: List[str] = []
    meta = SOP_METADATA
    if not playscript:
        lines.append(f"Title: {meta['title']}")
        lines.append(f"Version: {meta['version']}")
        lines.append(f"Author: {meta['author']}")
        lines.append(f"Last Updated: {meta['last_updated']}")
        abstract = meta["abstract"]
        lines.append("Problem Abstract:")
        lines.append(f"  Goal: {abstract['goal']}")
        lines.append(f"  Stakes: {abstract['stakes']}")
        lines.append(f"  Primary Risk: {abstract['risk']}")
        lines.append("Scope:")
        for item in meta["scope"]:
            lines.append(f"  - {item}")
        lines.append("Prerequisites:")
        for item in meta["prerequisites"]:
            lines.append(f"  - {item}")
        lines.append("SOP Modules:")
        for module in SOP_MODULES:
            lines.append(f"  {module['name']} ({module['actor']})")
            for step in module["steps"]:
                lines.append(f"    Step {step['step']}: {step['action']}")
                lines.append(f"      Symptom: {step['symptom']}")
                lines.append(f"      Decision: {step['decision']}")
                lines.append(f"      Fault Path: {step['fault_path']}")
                lines.append(f"      Rollback: {step['rollback']}")
                lines.append(f"      Evidence: {step['evidence']}")
                lines.append(f"      Escalation: {step['escalation']}")
        return "\n".join(lines)

    lines.append("Actor | Action | Evidence | Decision | Fault Path")
    lines.append("-" * 80)
    for module in SOP_MODULES:
        for step in module["steps"]:
            lines.append(
                f"{module['actor']} | {step['action']} | {step['evidence']} | {step['decision']} | {step['fault_path']}"
            )
    return "\n".join(lines)


def compliance_report() -> Dict[str, Any]:
    issues: List[str] = []
    doc = (__doc__ or "").strip()
    required_doc = ["Title:", "Version:", "Author:", "Last Updated:", "Problem Abstract:", "Scope:", "Prerequisites:"]
    for token in required_doc:
        if token not in doc:
            issues.append(f"Front matter missing: {token}")

    for module in SOP_MODULES:
        steps = module.get("steps", [])
        if len(steps) > 8:
            issues.append(f"Module {module['name']} exceeds 8 steps")
        for step in steps:
            for key in ("symptom", "action", "decision", "fault_path", "rollback", "evidence", "escalation"):
                if not step.get(key):
                    issues.append(f"{module['name']} step {step.get('step')} missing {key}")
            for key in ("decision", "fault_path"):
                value = step.get(key, "")
                if "IF" not in value.upper() or "THEN" not in value.upper():
                    issues.append(f"{module['name']} step {step.get('step')} lacks IF/THEN in {key}")

    return {
        "compliant": len(issues) == 0,
        "issues": issues,
        "module_count": len(SOP_MODULES),
    }


def choose_artist(artists: List[str]) -> Optional[str]:
    if not artists:
        return None
    if len(artists) == 1:
        return artists[0]
    for idx, name in enumerate(artists, start=1):
        print(f"  [{idx}] {name}", file=sys.stderr)
    while True:
        resp = input("Select artist number: ").strip()
        if not resp.isdigit():
            print("Invalid selection.", file=sys.stderr)
            continue
        index = int(resp)
        if 1 <= index <= len(artists):
            return artists[index - 1]
        print("Invalid selection.", file=sys.stderr)


def apply_artist_alias_changes(
    con: sqlite3.Connection,
    adds: List[Tuple[str, str]],
    removes: List[Tuple[str, str]],
    operator: str,
) -> None:
    utc = utc_now()
    for canonical_artist, alias_artist in adds:
        con.execute(
            """
            INSERT OR IGNORE INTO artist_aliases(
                canonical_artist, canonical_artist_norm, alias_artist, alias_artist_norm,
                approved_by, approved_utc
            )
            VALUES(?,?,?,?,?,?)
            """,
            (
                canonical_artist,
                normalize_text(canonical_artist),
                alias_artist,
                normalize_text(alias_artist),
                operator,
                utc,
            ),
        )
    for canonical_artist, alias_artist in removes:
        con.execute(
            """
            DELETE FROM artist_aliases
            WHERE canonical_artist_norm=? AND alias_artist_norm=?
            """,
            (normalize_text(canonical_artist), normalize_text(alias_artist)),
        )
    con.commit()


def cmd_artist_aliases(
    con: sqlite3.Connection,
    operator: str,
    search_field: str,
    search_terms: List[str],
    file_edit: bool,
) -> int:
    groups = build_artist_alias_groups(con, search_field, search_terms)
    if not groups:
        print("No matches found.", file=sys.stderr)
        return 0

    if file_edit:
        artist_map: Dict[str, List[str]] = {}
        for group in groups:
            for artist, meta in group["artists"].items():
                artist_map.setdefault(artist, []).extend(meta.get("aliases", []))
        payload = {
            "operator": operator,
            "search_field": search_field,
            "search_terms": search_terms,
            "artists": [
                {"canonical_artist": artist, "aliases": sorted(set(aliases))}
                for artist, aliases in sorted(artist_map.items())
            ],
        }
        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".json") as fp:
            json.dump(payload, fp, indent=2, ensure_ascii=True)
            fp.flush()
            editor = os.environ.get("EDITOR", "nano")
            subprocess.run([editor, fp.name], check=False)
            fp.seek(0)
            updated = json.load(fp)
            temp_path = Path(fp.name)
        if temp_path.exists():
            temp_path.unlink()
        original_aliases = {
            item["canonical_artist"]: set(normalize_text(a) for a in item.get("aliases", []))
            for item in payload.get("artists", [])
        }
        new_aliases = {
            item.get("canonical_artist"): set(normalize_text(a) for a in item.get("aliases", []))
            for item in updated.get("artists", [])
            if item.get("canonical_artist")
        }
        adds: List[Tuple[str, str]] = []
        removes: List[Tuple[str, str]] = []
        for artist, original in original_aliases.items():
            incoming = new_aliases.get(artist, original)
            for alias_norm in incoming - original:
                alias_value = next((a for a in updated.get("artists", []) if a.get("canonical_artist") == artist), None)
                if alias_value:
                    for alias in alias_value.get("aliases", []):
                        if normalize_text(alias) == alias_norm:
                            adds.append((artist, alias))
            for alias_norm in original - incoming:
                alias_value = next((a for a in payload.get("artists", []) if a.get("canonical_artist") == artist), None)
                if alias_value:
                    for alias in alias_value.get("aliases", []):
                        if normalize_text(alias) == alias_norm:
                            removes.append((artist, alias))
        if not adds and not removes:
            print("No alias changes detected.", file=sys.stderr)
            return 0
        if prompt_yes_no("Save alias changes?", default=False):
            apply_artist_alias_changes(con, adds, removes, operator)
        return 0

    index = 0
    adds: List[Tuple[str, str]] = []
    removes: List[Tuple[str, str]] = []
    total = len(groups)
    while True:
        group = groups[index]
        print(f"[{index + 1}/{total}] {search_field}: {group['key']}", file=sys.stderr)
        for artist, meta in group["artists"].items():
            alias_list = meta.get("aliases", [])
            alias_text = ", ".join(alias_list) if alias_list else "(none)"
            print(f"  Artist: {artist}", file=sys.stderr)
            print(f"    Aliases: {alias_text}", file=sys.stderr)

        choice = prompt_choice(
            "Alias action",
            {
                "a": "Add alias",
                "r": "Remove alias",
                "n": "Next",
                "p": "Previous",
                "q": "Quit",
            },
        )
        if choice == "n":
            index = (index + 1) % total
            continue
        if choice == "p":
            index = (index - 1) % total
            continue
        if choice == "q":
            break
        artists = sorted(group["artists"].keys())
        selected = choose_artist(artists)
        if not selected:
            continue
        if choice == "a":
            alias = input("Alias artist name: ").strip()
            if not alias:
                continue
            alias_norm = normalize_text(alias)
            existing_aliases = group["artists"][selected]["aliases"]
            existing_norms = {normalize_text(a) for a in existing_aliases}
            if alias_norm in existing_norms or alias_norm == normalize_text(selected):
                print("Alias already exists or matches canonical artist.", file=sys.stderr)
                continue
            existing_aliases.append(alias)
            adds.append((selected, alias))
        if choice == "r":
            existing_aliases = group["artists"][selected]["aliases"]
            if not existing_aliases:
                print("No aliases to remove.", file=sys.stderr)
                continue
            for idx, alias in enumerate(existing_aliases, start=1):
                print(f"  [{idx}] {alias}", file=sys.stderr)
            resp = input("Alias number to remove: ").strip()
            if not resp.isdigit():
                continue
            alias_index = int(resp)
            if not (1 <= alias_index <= len(existing_aliases)):
                continue
            alias_value = existing_aliases.pop(alias_index - 1)
            removes.append((selected, alias_value))

    if not adds and not removes:
        return 0
    if prompt_yes_no("Save alias changes?", default=False):
        apply_artist_alias_changes(con, adds, removes, operator)
    return 0


def cmd_archive_residuals(
    workspace: Path,
    music_root: Path,
    run_id: str,
    keep_latest: int,
    prompt: bool,
) -> int:
    sessions = list_normalized_sessions(music_root)
    archive_sessions = sessions[1:] if sessions else []
    if archive_sessions and prompt:
        choice = prompt_choice(
            "Archive older normalized sessions?",
            {"y": "Archive older", "n": "Skip"},
        )
        if choice == "n":
            archive_sessions = []
    history_dir = history_run_dir(run_id)
    for session in archive_sessions:
        archive_path(session, history_dir)
    archive_residuals(workspace, music_root, run_id, keep_latest=keep_latest)
    return 0


def cmd_runbook(
    con: sqlite3.Connection,
    music_root: Path,
    workspace: Path,
    root_id: int,
    run_id: str,
    operator: str,
    prompt: bool,
) -> int:
    if not prompt:
        die("runbook requires interactive prompts")

    problem = {
        "symptoms": input("Step 1 - Symptoms: ").strip(),
        "error_codes": input("Step 1 - Error codes: ").strip(),
        "impact": input("Step 1 - User impact: ").strip(),
        "changes": input("Step 1 - What changed: ").strip(),
    }

    diag_payload = collect_diagnostics(con, music_root, root_id)
    diagnostics = diag_payload["diagnostics"]
    suggested_theories = build_theories(diagnostics)

    print("Step 2 - Suggested theories:", file=sys.stderr)
    for idx, theory in enumerate(suggested_theories, start=1):
        print(f"  [{idx}] {theory}", file=sys.stderr)
    selection = input("Select theory numbers (comma) or type a custom theory: ").strip()
    theories: List[str] = []
    if selection:
        for part in [p.strip() for p in selection.split(",") if p.strip()]:
            if part.isdigit() and 1 <= int(part) <= len(suggested_theories):
                theories.append(suggested_theories[int(part) - 1])
            else:
                theories.append(part)
    manual_theory = input("Additional theory (optional): ").strip()
    if manual_theory:
        theories.append(manual_theory)
    if not theories:
        theories = suggested_theories[:]

    tests = summarize_tests(diagnostics)
    print("Step 3 - Tests:", file=sys.stderr)
    for test in tests:
        status = "PASS" if test["ok"] else "FAIL"
        print(f"  {test['test']}: {status} ({test.get('detail')})", file=sys.stderr)
    test_notes = input("Step 3 - Test notes / variable isolation: ").strip()

    escalation = needs_escalation(diagnostics)
    escalation_notes = ""
    if escalation:
        print("Escalation required based on critical test failure.", file=sys.stderr)
        escalation_notes = input("Escalation notes: ").strip()
        entry = {
            "run_id": run_id,
            "created_utc": utc_now(),
            "operator": operator,
            "problem": problem,
            "theories": theories,
            "tests": [{**t, "notes": test_notes} for t in tests],
            "plan": "",
            "rollback_plan": "",
            "verification": {},
            "resolution": "",
            "category": "Escalated",
            "escalation_level": escalation,
            "escalation_notes": escalation_notes,
        }
        record_runbook_entry(con, entry)
        append_runbook_history(workspace, entry)
        return 1

    plan = input("Step 4 - Plan to resolve: ").strip()
    rollback_plan = input("Step 4 - Rollback plan: ").strip()

    verification = verify_functionality(con, root_id)
    print(f"Step 5 - Verification summary: {verification}", file=sys.stderr)
    verification["evidence"] = input("Step 5 - Verification evidence/notes: ").strip()
    verification["confirmed"] = prompt_yes_no("Step 5 - Full functionality verified?", default=False)
    if not verification["confirmed"]:
        escalation_notes = input("Verification failed - escalation notes: ").strip()
        entry = {
            "run_id": run_id,
            "created_utc": utc_now(),
            "operator": operator,
            "problem": problem,
            "theories": theories,
            "tests": [{**t, "notes": test_notes} for t in tests],
            "plan": plan,
            "rollback_plan": rollback_plan,
            "verification": verification,
            "resolution": "Verification failed - not complete",
            "category": "Escalated",
            "escalation_level": "L2",
            "escalation_notes": escalation_notes,
        }
        record_runbook_entry(con, entry)
        append_runbook_history(workspace, entry)
        return 1

    print("Step 6 - Documentation", file=sys.stderr)
    category_choice = prompt_choice(
        "Issue category",
        {
            "b": "Bug",
            "u": "User Error",
            "c": "Config Drift",
            "h": "Hardware",
            "s": "Software",
            "o": "Other/Unknown",
        },
    )
    category_map = {
        "b": "Bug",
        "u": "User Error",
        "c": "Config Drift",
        "h": "Hardware",
        "s": "Software",
        "o": "Other/Unknown",
    }
    category = category_map.get(category_choice, "Other/Unknown")
    resolution = input("Resolution summary: ").strip()
    prevention = input("Anti-recurrence / prevention: ").strip()

    entry = {
        "run_id": run_id,
        "created_utc": utc_now(),
        "operator": operator,
        "problem": problem,
        "theories": theories,
        "tests": [{**t, "notes": test_notes} for t in tests],
        "plan": plan,
        "rollback_plan": rollback_plan,
        "verification": verification,
        "resolution": f"{resolution}\nPrevention: {prevention}".strip(),
        "category": category,
        "escalation_level": None,
        "escalation_notes": escalation_notes,
    }
    record_runbook_entry(con, entry)
    append_runbook_history(workspace, entry)
    return 0


def cmd_sop(playscript: bool) -> int:
    output = render_sop(playscript=playscript)
    print(output)
    return 0


def cmd_compliance_check(json_output: bool) -> int:
    report = compliance_report()
    if json_output:
        print(json.dumps(report, indent=2, ensure_ascii=True))
    else:
        status = "PASS" if report["compliant"] else "FAIL"
        print(f"Compliance: {status}")
        if report["issues"]:
            for issue in report["issues"]:
                print(f"- {issue}")
    return 0 if report["compliant"] else 1

# ----------------------------
# Orchestrator
# ----------------------------

def _run_steps(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    workspace: Path,
    run_id: str,
    run_path: Path,
    logfp,
    apply: bool,
    limit: int,
    steps: List[str],
    analyze_commit_every: int,
) -> int:
    for step in steps:
        if step == "scan":
            cmd_scan(con, root_id, music_root, run_id, logfp, limit=limit)
        elif step == "probe":
            cmd_probe(con, root_id, music_root, logfp, limit=limit)
        elif step == "tags":
            cmd_tags(con, root_id, music_root, logfp, limit=limit)
        elif step == "analysis":
            cmd_analyze(con, root_id, music_root, logfp, limit=limit, commit_every=analyze_commit_every)
        elif step == "dedupe-filenames":
            cmd_dedupe_filenames(con, root_id, music_root, run_path, logfp, apply=apply)
        elif step == "dedupe":
            cmd_dedupe(con, root_id, music_root, logfp)
        elif step == "quarantine":
            cmd_quarantine(con, root_id, music_root, workspace, logfp, apply=apply)
        elif step == "normalize-tags":
            cmd_normalize_tags(con, root_id, music_root, run_path, logfp, apply=apply, include_all=False)
        elif step == "normalize-filenames":
            cmd_normalize_filenames(con, root_id, music_root, run_path, logfp, apply=apply)
        else:
            die(f"Unknown resume step: {step}")
    return 0


def detect_resume_step(run_log: Path, steps: Optional[List[str]] = None) -> Optional[str]:
    if not run_log.exists():
        return "scan"
    steps = steps or [
        "scan",
        "probe",
        "tags",
        "analysis",
        "dedupe",
        "quarantine",
        "normalize-tags",
        "normalize-filenames",
    ]
    done = {step: False for step in steps}
    try:
        with run_log.open("r", encoding="utf-8", errors="replace") as fp:
            for line in fp:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if "scan" in obj:
                    done["scan"] = True
                if "probe" in obj:
                    done["probe"] = True
                if "tags" in obj:
                    done["tags"] = True
                if "analysis" in obj:
                    done["analysis"] = True
                if "dedupe_filenames" in obj and "dedupe-filenames" in done:
                    done["dedupe-filenames"] = True
                if "dedupe" in obj:
                    done["dedupe"] = True
                if "quarantine" in obj:
                    done["quarantine"] = True
                if "normalize_tags" in obj:
                    done["normalize-tags"] = True
                if "normalize_filenames" in obj:
                    done["normalize-filenames"] = True
                if "run_done" in obj:
                    return None
    except Exception:
        return "scan"

    for step in steps:
        if not done.get(step, True):
            return step
    return None


def cmd_run(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    workspace: Path,
    run_id: str,
    apply: bool,
    limit: int,
    analyze: bool,
    analyze_commit_every: int,
    prompt: bool = True,
) -> int:
    run_path = run_dir(workspace, run_id)
    log_path = default_log_path(workspace, "run", run_id)
    sessions = list_normalized_sessions(music_root)
    if sessions and prompt:
        choice = prompt_choice(
            f"Detected an existing normalized session: {sessions[0].name}",
            {
                "r": "Resume the previous session",
                "a": "Archive the previous session and start new",
            },
        )
        if choice == "r":
            latest_run = latest_run_dir(workspace)
            if latest_run:
                resume_run_id = run_id_from_dir(latest_run) or run_id
                resume_log = latest_log_path(workspace, "run", latest_run)
                return cmd_resume(
                    con,
                    root_id,
                    music_root,
                    workspace,
                    resume_run_id,
                    apply,
                    limit,
                    resume_log=resume_log,
                    resume_from=None,
                    analyze=analyze,
                    analyze_commit_every=analyze_commit_every,
                )
        history_dir = history_run_dir(run_id)
        for session in sessions:
            archive_path(session, history_dir)
    if sessions and not prompt:
        history_dir = history_run_dir(run_id)
        for session in sessions:
            archive_path(session, history_dir)
    archive_residuals(workspace, music_root, run_id, keep_latest=2)
    if prompt and log_path.exists() and not is_log_done_for(log_path, "run_done"):
        choice = prompt_choice(
            "Detected an interrupted run log.",
            {
                "r": "Resume from the last log",
                "n": "Start a new run (archive old log)",
            },
        )
        if choice == "r":
            return cmd_resume(
                con,
                root_id,
                music_root,
                workspace,
                run_id,
                apply,
                limit,
                resume_log=log_path,
                resume_from=None,
                analyze=analyze,
                analyze_commit_every=analyze_commit_every,
            )
        archive_path(run_path, history_run_dir(run_id))
        run_path = run_dir(workspace, run_id)
        log_path = default_log_path(workspace, "run", run_id)
    dedupe_filenames = False
    if prompt:
        choice = prompt_choice(
            "Run filename dedupe (95% similarity + tag match)?",
            {"y": "Yes", "n": "No"},
        )
        dedupe_filenames = choice == "y"
    update_session_meta(run_path, {"dedupe_filenames": dedupe_filenames})

    steps = [
        "scan",
        "probe",
        "tags",
    ]
    if analyze:
        steps.append("analysis")
    if dedupe_filenames:
        steps.append("dedupe-filenames")
    steps.extend(["dedupe", "quarantine", "normalize-tags", "normalize-filenames"])

    with log_path.open("a", encoding="utf-8") as logfp:
        jlog(logfp, {"run_start": {"run_id": run_id, "music_root": str(music_root), "tool_version": TOOL_VERSION, "started_utc": utc_now()}})
        _run_steps(
            con,
            root_id,
            music_root,
            workspace,
            run_id,
            run_path,
            logfp,
            apply,
            limit,
            steps,
            analyze_commit_every,
        )
        jlog(logfp, {"run_done": cmd_summary(con, root_id)})
    con.execute("UPDATE runs SET status=?, completed_utc=? WHERE run_id=?", ("completed", utc_now(), run_id))
    con.commit()
    return 0


def cmd_resume(
    con: sqlite3.Connection,
    root_id: int,
    music_root: Path,
    workspace: Path,
    run_id: str,
    apply: bool,
    limit: int,
    resume_log: Optional[Path],
    resume_from: Optional[str],
    analyze: bool,
    analyze_commit_every: int,
) -> int:
    if resume_log:
        run_path = resume_log.parent.parent
    else:
        run_path = latest_run_dir(workspace) or run_dir(workspace, run_id)
    resolved_run_id = run_id_from_dir(run_path) or run_id
    session_meta = load_session_meta(run_path) or {}
    analyze = analyze or resume_from == "analysis"
    steps = ["scan", "probe", "tags"]
    if analyze:
        steps.append("analysis")
    if session_meta.get("dedupe_filenames"):
        steps.append("dedupe-filenames")
    steps.extend(["dedupe", "quarantine", "normalize-tags", "normalize-filenames"])
    last_run = resume_log if resume_log else latest_log_path(workspace, "run", run_path)
    if resume_from:
        resume_step = resume_from
    else:
        resume_step = detect_resume_step(last_run, steps=steps) if last_run else "scan"
    if resume_step is None:
        return 0
    start_index = steps.index(resume_step)
    log_path = run_path / "logs" / "run.jsonl"
    ensure_dir(log_path.parent)
    con.execute("UPDATE runs SET status=? WHERE run_id=?", ("running", resolved_run_id))
    con.commit()
    with log_path.open("a", encoding="utf-8") as logfp:
        jlog(
            logfp,
            {
                "resume_start": {
                    "run_id": resolved_run_id,
                    "music_root": str(music_root),
                    "tool_version": TOOL_VERSION,
                    "started_utc": utc_now(),
                    "resume_from": resume_step,
                    "previous_log": str(last_run) if last_run else None,
                }
            },
        )
        _run_steps(
            con,
            root_id,
            music_root,
            workspace,
            resolved_run_id,
            run_path,
            logfp,
            apply,
            limit,
            steps[start_index:],
            analyze_commit_every,
        )
        jlog(logfp, {"run_done": cmd_summary(con, root_id)})
    con.execute("UPDATE runs SET status=?, completed_utc=? WHERE run_id=?", ("completed", utc_now(), resolved_run_id))
    con.commit()
    return 0

# ----------------------------
# CLI
# ----------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="djlib", add_help=True)
    p.add_argument("--music-root", required=True, help="Music directory root to manage")
    p.add_argument("--workspace", help="Override workspace (state/logs/checkpoints/quarantine). Default: XDG_STATE_HOME/djlib")
    p.add_argument("--db", help="Override SQLite db path. Default: XDG_DATA_HOME/djlib/manifest.sqlite")
    p.add_argument("--run-id", help="Override run id (default auto-generated)")
    p.add_argument("--label", help="Optional label for root registration")
    p.add_argument("--json", action="store_true", help="Print JSON output for summary/explain")
    p.add_argument("--limit", default=0, type=int, help="Limit items processed per command (0=unlimited)")
    p.add_argument("--apply", action="store_true", help="Apply changes (quarantine/tag writes/renames) when supported")
    p.add_argument("--no-analysis", action="store_true", help="Skip BPM/key analysis in run/resume")
    p.add_argument("--analysis-commit-every", type=int, default=200, help="Commit analysis every N files")
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose progress output")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress progress output")
    p.add_argument("--progress-every", type=int, default=500, help="Emit progress every N items")
    p.add_argument("--progress-seconds", type=float, default=10.0, help="Emit progress every N seconds")
    p.add_argument("--no-prompt", action="store_true", help="Skip prompt on interrupted runs")
    p.add_argument("--examples", nargs="?", const="all", help="Show example commands and exit")

    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("scan", help="Discover files")
    sub.add_parser("probe", help="Run ffprobe and compute partial signatures")
    sub.add_parser("tags", help="Read tags into the database")
    sub.add_parser("analysis", help="Analyze BPM/energy/key (essentia/keyfinder)")
    sub.add_parser("dedupe", help="Group by work and select keepers")
    dedupe_names = sub.add_parser("dedupe-filenames", help="Dedupe by filename similarity (requires --apply)")
    dedupe_names.add_argument("--threshold", type=float, default=0.95, help="Similarity threshold (default 0.95)")
    dedupe_names.add_argument(
        "--quarantine",
        default=str(DEFAULT_QUARANTINE_ROOT),
        help="Quarantine root for moved files",
    )
    sub.add_parser("quarantine", help="Move non-keepers to quarantine (requires --apply)")
    normalize_tags_cmd = sub.add_parser("normalize-tags", help="Write canonical tags to keepers (requires --apply)")
    normalize_tags_cmd.add_argument("--all", action="store_true", help="Normalize tags for all active files")
    sub.add_parser("normalize-filenames", help="Rename keepers to canonical filenames (requires --apply)")
    sub.add_parser("dedupe-titles", help="Quarantine duplicates by title (requires --apply)")
    sub.add_parser("summary", help="Dashboard summary from SQLite")
    sub.add_parser("cleanup", help="Remove junk files and empty directories")

    prog = sub.add_parser("progress", help="Show latest log progress")
    prog.add_argument(
        "scope",
        nargs="?",
        choices=["scan", "probe", "tags", "analysis", "run"],
        help="Optional command scope",
    )
    prog.add_argument("--follow", action="store_true", help="Stream log lines for the selected scope")

    logs = sub.add_parser("logs", help="List recent log files")
    logs.add_argument("--limit", type=int, default=10, help="Max log files to show")

    ex = sub.add_parser("explain", help="Print DB record for a file_id")
    ex.add_argument("file_id", type=int)

    sub.add_parser(
        "run",
        help="Scan -> probe -> tags -> analysis -> dedupe -> quarantine -> normalize tags -> normalize filenames",
    )
    resume = sub.add_parser("resume", help="Resume the last run from the next unfinished phase")
    resume.add_argument("--resume-log", help="Path to a specific run_*.jsonl log to resume from")
    resume.add_argument(
        "--resume-from",
        choices=["scan", "probe", "tags", "analysis", "dedupe", "quarantine", "normalize-tags", "normalize-filenames"],
        help="Force resume from a specific phase",
    )

    alias_cmd = sub.add_parser("artist-aliases", help="Search and manage artist aliases")
    alias_cmd.add_argument("--operator", help="Operator name for alias approvals")
    alias_cmd.add_argument("--search", help="Search query (multi-word AND match)")
    alias_cmd.add_argument(
        "--search-field",
        choices=["artist", "title", "album", "year"],
        default="artist",
        help="Field to search (default: artist)",
    )
    alias_cmd.add_argument("--file-edit", action="store_true", help="Edit aliases in a temp file")

    archive_cmd = sub.add_parser("archive-residuals", help="Archive prior run artifacts and sessions")
    archive_cmd.add_argument("--keep-latest", type=int, default=1, help="Run folders to keep in workspace")

    runbook_cmd = sub.add_parser("runbook", help="Interactive troubleshooting runbook")
    runbook_cmd.add_argument("--operator", help="Operator name for documentation")

    sop_cmd = sub.add_parser("sop", help="Display SOP (optionally playscript format)")
    sop_cmd.add_argument("--playscript", action="store_true", help="Render actor-action format")

    sub.add_parser("compliance-check", help="Check SOP compliance against standards")

    return p


def _extract_examples_arg(args: List[str]) -> Optional[str]:
    if "--examples" not in args:
        return None
    idx = args.index("--examples")
    if idx + 1 < len(args) and not args[idx + 1].startswith("-"):
        return args[idx + 1]
    return "all"


def _print_examples(section: str) -> None:
    examples = {
        "summary": ["python scripts/djlib.py --music-root \"/path/to/music_root\" summary"],
        "scan": ["python scripts/djlib.py --music-root \"/path/to/music_root\" scan"],
        "probe": ["python scripts/djlib.py --music-root \"/path/to/music_root\" probe"],
        "tags": ["python scripts/djlib.py --music-root \"/path/to/music_root\" tags"],
        "analysis": ["python scripts/djlib.py --music-root \"/path/to/music_root\" analysis"],
        "dedupe": ["python scripts/djlib.py --music-root \"/path/to/music_root\" dedupe"],
        "dedupe-filenames": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" --apply dedupe-filenames",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" --apply dedupe-filenames --threshold 0.97",
        ],
        "quarantine": ["python scripts/djlib.py --music-root \"/path/to/music_root\" --apply quarantine"],
        "normalize-tags": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" --apply normalize-tags",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" --apply normalize-tags --all",
        ],
        "normalize-filenames": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" --apply normalize-filenames"
        ],
        "dedupe-titles": ["python scripts/djlib.py --music-root \"/path/to/music_root\" --apply dedupe-titles"],
        "run": ["python scripts/djlib.py --music-root \"/path/to/music_root\" run"],
        "resume": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" resume",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" resume --resume-from dedupe",
        ],
        "progress": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" progress",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" progress --follow",
        ],
        "logs": ["python scripts/djlib.py --music-root \"/path/to/music_root\" logs --limit 20"],
        "explain": ["python scripts/djlib.py --music-root \"/path/to/music_root\" explain 12345"],
        "artist-aliases": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" artist-aliases --search \"artist name\"",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" artist-aliases --file-edit",
        ],
        "runbook": ["python scripts/djlib.py --music-root \"/path/to/music_root\" runbook --operator \"chris\""],
        "sop": [
            "python scripts/djlib.py --music-root \"/path/to/music_root\" sop",
            "python scripts/djlib.py --music-root \"/path/to/music_root\" sop --playscript",
        ],
        "compliance": ["python scripts/djlib.py --music-root \"/path/to/music_root\" compliance-check"],
        "cleanup": ["python scripts/djlib.py --music-root \"/path/to/music_root\" cleanup"],
    }

    if section == "all":
        header = "DJLIB Main Workflow Examples"
        sections = [
            "summary",
            "scan",
            "probe",
            "tags",
            "analysis",
            "run",
            "resume",
            "dedupe-filenames",
            "progress",
        ]
    else:
        header = f"DJLIB Examples: {section}"
        sections = [section]

    lines = [header, ""]
    for name in sections:
        entries = examples.get(name)
        if not entries:
            continue
        title = name.replace("-", " ").title()
        lines.append(f"{title}:")
        for entry in entries:
            lines.append(f"  {entry}")
        lines.append("")

    if len(lines) == 2:
        lines.append("No examples found. Available sections:")
        lines.append("  " + ", ".join(sorted(examples.keys())))

    print("\n".join(lines).strip())


def main(argv: Optional[List[str]] = None) -> int:
    raw_args = argv if argv is not None else sys.argv[1:]
    example_section = _extract_examples_arg(raw_args)
    if example_section is not None:
        _print_examples(example_section)
        return 0
    parser = build_parser()
    args = parser.parse_args(argv)

    LOG.verbose = bool(args.verbose)
    LOG.quiet = bool(args.quiet)
    LOG.progress_every = int(args.progress_every)
    LOG.progress_seconds = float(args.progress_seconds)
    no_prompt = bool(args.no_prompt)

    paths = resolve_paths(args)
    global resolve
    resolve = dataclasses.make_dataclass("R", [("workspace", Path), ("db", Path)])(paths["workspace"], paths["db"])

    music_root = Path(args.music_root).expanduser().resolve()
    if not music_root.exists():
        die(f"--music-root does not exist: {music_root}")

    if args.cmd == "progress":
        obj = cmd_progress(resolve.workspace, args.scope, bool(args.follow), resolve.db)
        if obj:
            print(json.dumps(obj, indent=2, ensure_ascii=True) if args.json else obj)
        return 0

    run_id = args.run_id or run_id_default()
    if args.cmd == "resume" and not args.run_id:
        resume_log = Path(args.resume_log).expanduser().resolve() if args.resume_log else None
        if resume_log and resume_log.exists():
            resume_run = run_id_from_dir(resume_log.parent.parent)
            if resume_run:
                run_id = resume_run
        else:
            latest_run = latest_run_dir(resolve.workspace)
            if latest_run:
                run_id = run_id_from_dir(latest_run) or run_id
    run_path = run_dir(resolve.workspace, run_id)

    con = connect_db(resolve.db)
    try:
        root = get_or_create_root(con, music_root, args.label)
        root_id = int(root["root_id"])
        status = "running" if args.cmd in {"run", "resume"} else args.cmd
        if table_exists(con, "runs") and has_column(con, "runs", "music_root"):
            con.execute(
                """
                INSERT OR REPLACE INTO runs(run_id, started_utc, music_root, root_id, workspace, run_dir,
                                            status, tool_version, host)
                VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    run_id,
                    utc_now(),
                    str(music_root),
                    root_id,
                    str(resolve.workspace),
                    str(run_path),
                    status,
                    TOOL_VERSION,
                    socket.gethostname(),
                ),
            )
        else:
            con.execute(
                """
                INSERT OR REPLACE INTO runs(run_id, started_utc, root_id, workspace, run_dir,
                                            status, tool_version, host)
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    run_id,
                    utc_now(),
                    root_id,
                    str(resolve.workspace),
                    str(run_path),
                    status,
                    TOOL_VERSION,
                    socket.gethostname(),
                ),
            )
        con.commit()

        if args.cmd == "scan":
            log_path = default_log_path(resolve.workspace, "scan", run_id)
            maybe_prompt_interrupted(log_path, "scan", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="scan")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_scan(con, root_id, music_root, run_id, logfp, limit=int(args.limit))

        if args.cmd == "probe":
            log_path = default_log_path(resolve.workspace, "probe", run_id)
            maybe_prompt_interrupted(log_path, "probe", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="probe")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_probe(con, root_id, music_root, logfp, limit=int(args.limit))

        if args.cmd == "tags":
            log_path = default_log_path(resolve.workspace, "tags", run_id)
            maybe_prompt_interrupted(log_path, "tags", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="tags")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_tags(con, root_id, music_root, logfp, limit=int(args.limit))

        if args.cmd == "analysis":
            log_path = default_log_path(resolve.workspace, "analysis", run_id)
            maybe_prompt_interrupted(log_path, "analysis", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="analysis")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_analyze(
                    con,
                    root_id,
                    music_root,
                    logfp,
                    limit=int(args.limit),
                    commit_every=int(args.analysis_commit_every),
                )

        if args.cmd == "dedupe":
            log_path = default_log_path(resolve.workspace, "dedupe", run_id)
            maybe_prompt_interrupted(log_path, "dedupe", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="dedupe")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_dedupe(con, root_id, music_root, logfp)

        if args.cmd == "dedupe-filenames":
            log_path = default_log_path(resolve.workspace, "dedupe_filenames", run_id)
            maybe_prompt_interrupted(
                log_path,
                "dedupe_filenames",
                prompt=not no_prompt,
                archive_dir=resolve.workspace / "quarantine" / "logs",
                label="dedupe-filenames",
            )
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_dedupe_filenames(
                    con,
                    root_id,
                    music_root,
                    run_path,
                    logfp,
                    apply=bool(args.apply),
                    threshold=float(args.threshold),
                    quarantine_root=Path(args.quarantine).expanduser().resolve(),
                )

        if args.cmd == "quarantine":
            log_path = default_log_path(resolve.workspace, "quarantine", run_id)
            maybe_prompt_interrupted(log_path, "quarantine", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="quarantine")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_quarantine(con, root_id, music_root, resolve.workspace, logfp, apply=bool(args.apply))

        if args.cmd == "normalize-tags":
            log_path = default_log_path(resolve.workspace, "normalize_tags", run_id)
            maybe_prompt_interrupted(log_path, "normalize_tags", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="normalize-tags")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_normalize_tags(
                    con,
                    root_id,
                    music_root,
                    run_path,
                    logfp,
                    apply=bool(args.apply),
                    include_all=bool(getattr(args, "all", False)),
                )

        if args.cmd == "normalize-filenames":
            log_path = default_log_path(resolve.workspace, "normalize_filenames", run_id)
            maybe_prompt_interrupted(log_path, "normalize_filenames", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="normalize-filenames")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_normalize_filenames(con, root_id, music_root, run_path, logfp, apply=bool(args.apply))

        if args.cmd == "dedupe-titles":
            log_path = default_log_path(resolve.workspace, "dedupe_titles", run_id)
            maybe_prompt_interrupted(log_path, "dedupe_titles", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="dedupe-titles")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_dedupe_titles(con, root_id, music_root, resolve.workspace, logfp, apply=bool(args.apply))

        if args.cmd == "artist-aliases":
            operator = args.operator or input("Operator name: ").strip()
            if not operator:
                operator = "operator"
            search_query = args.search or input("Search terms: ").strip()
            terms = parse_search_terms(search_query)
            return cmd_artist_aliases(con, operator, args.search_field, terms, bool(args.file_edit))

        if args.cmd == "archive-residuals":
            return cmd_archive_residuals(
                resolve.workspace,
                music_root,
                run_id,
                int(args.keep_latest),
                prompt=not no_prompt,
            )

        if args.cmd == "runbook":
            operator = args.operator or input("Operator name: ").strip()
            if not operator:
                operator = "operator"
            return cmd_runbook(
                con,
                music_root,
                resolve.workspace,
                root_id,
                run_id,
                operator,
                prompt=not no_prompt,
            )

        if args.cmd == "sop":
            return cmd_sop(bool(args.playscript))

        if args.cmd == "compliance-check":
            return cmd_compliance_check(bool(args.json))

        if args.cmd == "summary":
            s = cmd_summary(con, root_id)
            print(json.dumps(s, indent=2, ensure_ascii=True) if args.json else s)
            return 0

        if args.cmd == "cleanup":
            log_path = default_log_path(resolve.workspace, "cleanup", run_id)
            maybe_prompt_interrupted(log_path, "cleanup", prompt=not no_prompt, archive_dir=resolve.workspace / "quarantine" / "logs", label="cleanup")
            with log_path.open("a", encoding="utf-8") as logfp:
                return cmd_cleanup(con, root_id, music_root, logfp, apply=bool(args.apply))

        if args.cmd == "logs":
            obj = cmd_logs(resolve.workspace, int(args.limit))
            print(json.dumps(obj, indent=2, ensure_ascii=True) if args.json else obj)
            return 0

        if args.cmd == "explain":
            obj = cmd_explain(con, int(args.file_id))
            print(json.dumps(obj, indent=2, ensure_ascii=True))
            return 0

        if args.cmd == "run":
            return cmd_run(
                con,
                root_id,
                music_root,
                resolve.workspace,
                run_id,
                apply=bool(args.apply),
                limit=int(args.limit),
                analyze=not bool(args.no_analysis),
                analyze_commit_every=int(args.analysis_commit_every),
                prompt=not no_prompt,
            )

        if args.cmd == "resume":
            resume_log = Path(args.resume_log).expanduser().resolve() if args.resume_log else None
            if not resume_log:
                return cmd_run(
                    con,
                    root_id,
                    music_root,
                    resolve.workspace,
                    run_id,
                    apply=bool(args.apply),
                    limit=int(args.limit),
                    analyze=not bool(args.no_analysis),
                    analyze_commit_every=int(args.analysis_commit_every),
                    prompt=not no_prompt,
                )
            return cmd_resume(
                con,
                root_id,
                music_root,
                resolve.workspace,
                run_id,
                apply=bool(args.apply),
                limit=int(args.limit),
                resume_log=resume_log,
                resume_from=args.resume_from,
                analyze=not bool(args.no_analysis),
                analyze_commit_every=int(args.analysis_commit_every),
            )

        die(f"Unknown command: {args.cmd}")
        return 2

    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
