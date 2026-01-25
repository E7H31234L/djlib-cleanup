import argparse
import os
import urllib.request
from pathlib import Path
from typing import Dict

from .config import BATCH_SIZE_DEFAULT, Config
from .config_loader import default_config_path, load_file_organizer_config
from .organizer import FileOrganizer
from .preflight import run_preflight
from .webui_launcher import launch_webui


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Organize normalized files into buckets.")
    parser.add_argument("--source", default="", help="Source directory")
    parser.add_argument("--target", default="", help="Target music root")
    parser.add_argument("--quarantine", default="", help="Quarantine directory")
    parser.add_argument("--backup-root", default="", help="Backup directory")
    parser.add_argument("--config", default="", help="Path to file organizer config")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE_DEFAULT)
    parser.add_argument("--no-archive", action="store_true", help="Skip backup archive creation")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without moving files")
    parser.add_argument("--preserve-tags", default="", help="Comma-separated tags to preserve")
    parser.add_argument("--interactive-tags", action="store_true", help="Prompt for tags to preserve")
    parser.add_argument("--prompt-backup", action="store_true", help="Prompt for backup-on-overwrite")
    parser.add_argument("--recursive", action="store_true", help="Scan source recursively")
    parser.add_argument("--source-filter", default="", help="Only include files under this path segment")
    parser.add_argument("--preflight", action="store_true", help="Validate configuration and exit")
    parser.add_argument("--no-webui", action="store_true", help="Disable Web UI auto-launch")
    parser.add_argument("--examples", nargs="?", const="all", help="Show example commands and exit")
    return parser.parse_args()


def _build_preserve_tags(
    config: Config,
    extra_tags: str,
    interactive: bool,
    config_preserve: Dict[str, str],
) -> Dict[str, str]:
    preserve = dict(config.default_preserved_tags or {})
    for tag, action in config_preserve.items():
        cleaned = tag.strip().lower()
        if cleaned:
            preserve[cleaned] = action
    if interactive:
        additional = input("Add tags to preserve (comma-separated, blank to skip): ").strip()
        extra_tags = ",".join([extra_tags, additional]).strip(",")
    if extra_tags:
        for tag in extra_tags.split(","):
            cleaned = tag.strip().lower()
            if cleaned:
                preserve[cleaned] = "Keep"
    return preserve


def main() -> None:
    args = _parse_args()
    if args.examples:
        _print_examples(args.examples)
        raise SystemExit(0)
    backup_overwrites = True
    if args.prompt_backup:
        response = input("Enable backup before overwrite? [Y/n]: ").strip().lower()
        backup_overwrites = response != "n"

    config_path = Path(args.config).expanduser() if args.config else default_config_path()
    try:
        config_data = load_file_organizer_config(config_path)
    except ValueError as exc:
        print(f"ERROR: invalid config: {exc}")
        raise SystemExit(2)
    config_settings = config_data.get("settings", {})
    preserve_from_config = config_data.get("preserve_tags", {})

    def pick(value, fallback):
        return value if value not in (None, "") else fallback

    batch_size = pick(
        args.batch_size if args.batch_size != BATCH_SIZE_DEFAULT else None,
        config_settings.get("batch_size"),
    )
    source_dir = pick(Path(args.source) if args.source else None, config_settings.get("source_dir"))
    target_root = pick(Path(args.target) if args.target else None, config_settings.get("target_root"))
    quarantine_root = pick(
        Path(args.quarantine) if args.quarantine else None,
        config_settings.get("quarantine_root"),
    )
    backup_root = pick(Path(args.backup_root) if args.backup_root else None, config_settings.get("backup_root"))
    report_dir = pick(None, config_settings.get("report_dir"))
    progress_file = pick(None, config_settings.get("progress_file"))
    source_recursive = args.recursive or config_settings.get("source_recursive", False)
    source_filter = pick(args.source_filter if args.source_filter else None, config_settings.get("source_filter"))
    backup_overwrites = backup_overwrites and config_settings.get("backup_overwrites", True)
    create_archive = (not args.no_archive) if args.no_archive else config_settings.get("create_archive", True)
    dry_run = args.dry_run or config_settings.get("dry_run", False)

    try:
        config = Config(
            batch_size=batch_size or BATCH_SIZE_DEFAULT,
            source_dir=source_dir,
            target_root=target_root,
            quarantine_root=quarantine_root,
            report_dir=report_dir,
            progress_file=progress_file,
            backup_root=backup_root,
            source_recursive=bool(source_recursive),
            source_filter=source_filter,
            backup_overwrites=backup_overwrites,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(2)
    preserve_tags = _build_preserve_tags(
        config,
        args.preserve_tags,
        args.interactive_tags,
        preserve_from_config,
    )

    if args.preflight:
        success = run_preflight(config, preserve_tags, create_archive=create_archive, dry_run=dry_run)
        raise SystemExit(0 if success else 2)

    if not args.no_webui and _webui_autostart():
        _ensure_webui()

    organizer = FileOrganizer(
        config,
        preserve_tags=preserve_tags,
        create_archive=create_archive,
        dry_run=dry_run,
    )
    organizer.run()


def _webui_autostart() -> bool:
    value = os.environ.get("DJLIB_WEBUI_AUTO", "true").strip().lower()
    return value not in {"0", "false", "no"}


def _ensure_webui() -> None:
    url = os.environ.get("DJLIB_WEBUI_URL", "http://127.0.0.1:8000/healthz")
    try:
        with urllib.request.urlopen(url, timeout=1) as response:
            if response.status == 200:
                return
    except Exception:
        pass

    try:
        launch_webui(background=True)
    except Exception as exc:
        print(f"WARN: Web UI auto-launch failed: {exc}")


def _print_examples(section: str) -> None:
    examples = {
        "basic": [
            "python -m scripts.file_organizer.main --prompt-backup --interactive-tags",
            "python -m scripts.file_organizer.main --dry-run --prompt-backup",
        ],
        "paths": [
            "python -m scripts.file_organizer.main --source \"/path/to/normalized\" --target \"/path/to/music_root\" --quarantine \"/path/to/music_root/quarantine\" --backup-root \"/path/to/music_root/backups\" --prompt-backup",
        ],
        "preflight": ["python -m scripts.file_organizer.main --preflight"],
        "webui": [
            "python -m scripts.file_organizer.main --no-webui",
            "python -m scripts.file_organizer.webui_launcher",
        ],
    }

    if section == "all":
        header = "DJLIB File Organizer Examples"
        sections = ["basic", "paths", "preflight", "webui"]
    else:
        header = f"DJLIB File Organizer Examples: {section}"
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


if __name__ == "__main__":
    main()
