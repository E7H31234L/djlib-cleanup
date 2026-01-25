from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from .config import Config


@dataclass
class PreflightIssue:
    level: str
    message: str


def _is_writable(path: Path) -> bool:
    return os.access(path, os.W_OK)


def _is_readable(path: Path) -> bool:
    return os.access(path, os.R_OK)


def _check_dir(path: Path, purpose: str, create_ok: bool, issues: List[PreflightIssue]) -> None:
    if path.exists():
        if not path.is_dir():
            issues.append(PreflightIssue("error", f"{purpose} is not a directory: {path}"))
            return
        if not _is_readable(path):
            issues.append(PreflightIssue("error", f"{purpose} is not readable: {path}"))
        if not _is_writable(path):
            issues.append(PreflightIssue("error", f"{purpose} is not writable: {path}"))
        return

    if create_ok:
        parent = path.parent
        if not parent.exists():
            issues.append(PreflightIssue("error", f"Parent directory missing for {purpose}: {parent}"))
            return
        if not _is_writable(parent):
            issues.append(PreflightIssue("error", f"Parent directory not writable for {purpose}: {parent}"))
    else:
        issues.append(PreflightIssue("error", f"{purpose} does not exist: {path}"))


def _check_file_parent(path: Path, purpose: str, issues: List[PreflightIssue]) -> None:
    parent = path.parent
    if not parent.exists():
        issues.append(PreflightIssue("error", f"Parent directory missing for {purpose}: {parent}"))
        return
    if not _is_writable(parent):
        issues.append(PreflightIssue("error", f"Parent directory not writable for {purpose}: {parent}"))


def _check_mutagen(issues: List[PreflightIssue]) -> None:
    try:
        import mutagen  # noqa: F401
    except Exception:
        issues.append(PreflightIssue("warning", "mutagen not available; metadata stripping will fail"))


def run_preflight(
    config: Config,
    preserve_tags: Dict[str, str],
    create_archive: bool,
    dry_run: bool,
) -> bool:
    issues: List[PreflightIssue] = []

    if not config.source_dir:
        issues.append(PreflightIssue("error", "Source directory is not configured"))
    if not config.target_root:
        issues.append(PreflightIssue("error", "Target root is not configured"))
    if not config.quarantine_root:
        issues.append(PreflightIssue("error", "Quarantine root is not configured"))
    if not config.backup_root:
        issues.append(PreflightIssue("error", "Backup root is not configured"))
    if not config.report_dir:
        issues.append(PreflightIssue("error", "Report directory is not configured"))
    if not config.progress_file:
        issues.append(PreflightIssue("error", "Progress file is not configured"))

    if config.source_dir:
        _check_dir(config.source_dir, "Source directory", create_ok=False, issues=issues)
    if config.target_root:
        _check_dir(config.target_root, "Target root", create_ok=True, issues=issues)
    if config.quarantine_root:
        _check_dir(config.quarantine_root, "Quarantine root", create_ok=True, issues=issues)
    if config.backup_root:
        _check_dir(config.backup_root, "Backup root", create_ok=True, issues=issues)
    if config.report_dir:
        _check_dir(config.report_dir, "Report directory", create_ok=True, issues=issues)
    if config.progress_file:
        _check_file_parent(config.progress_file, "Progress file", issues)

    if preserve_tags:
        invalid = [k for k in preserve_tags if not k.strip()]
        if invalid:
            issues.append(PreflightIssue("warning", "Empty tag names detected in preserve tags"))

    if create_archive and not dry_run:
        _check_mutagen(issues)

    if issues:
        for issue in issues:
            prefix = "ERROR" if issue.level == "error" else "WARN"
            print(f"{prefix}: {issue.message}")
    else:
        print("Preflight passed.")

    return not any(issue.level == "error" for issue in issues)
