import argparse
from pathlib import Path
from typing import Dict

from .config import BATCH_SIZE_DEFAULT, Config
from .organizer import FileOrganizer


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Organize normalized files into buckets.")
    parser.add_argument("--source", default="", help="Source directory")
    parser.add_argument("--target", default="", help="Target music root")
    parser.add_argument("--quarantine", default="", help="Quarantine directory")
    parser.add_argument("--backup-root", default="", help="Backup directory")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE_DEFAULT)
    parser.add_argument("--no-archive", action="store_true", help="Skip backup archive creation")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without moving files")
    parser.add_argument("--preserve-tags", default="", help="Comma-separated tags to preserve")
    parser.add_argument("--interactive-tags", action="store_true", help="Prompt for tags to preserve")
    parser.add_argument("--prompt-backup", action="store_true", help="Prompt for backup-on-overwrite")
    parser.add_argument("--recursive", action="store_true", help="Scan source recursively")
    parser.add_argument("--source-filter", default="", help="Only include files under this path segment")
    return parser.parse_args()


def _build_preserve_tags(config: Config, extra_tags: str, interactive: bool) -> Dict[str, str]:
    preserve = dict(config.default_preserved_tags or {})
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
    backup_overwrites = True
    if args.prompt_backup:
        response = input("Enable backup before overwrite? [Y/n]: ").strip().lower()
        backup_overwrites = response != "n"

    config = Config(
        batch_size=args.batch_size,
        source_dir=Path(args.source) if args.source else None,
        target_root=Path(args.target) if args.target else None,
        quarantine_root=Path(args.quarantine) if args.quarantine else None,
        backup_root=Path(args.backup_root) if args.backup_root else None,
        source_recursive=args.recursive,
        source_filter=args.source_filter or None,
        backup_overwrites=backup_overwrites,
    )
    preserve_tags = _build_preserve_tags(config, args.preserve_tags, args.interactive_tags)

    organizer = FileOrganizer(
        config,
        preserve_tags=preserve_tags,
        create_archive=not args.no_archive,
        dry_run=args.dry_run,
    )
    organizer.run()


if __name__ == "__main__":
    main()
