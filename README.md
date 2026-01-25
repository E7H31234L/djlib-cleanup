# DJLIB Cleanup Toolkit

DJLIB cleanup utilities for scanning, dedupe, normalization, and safe
organization of DJ libraries. The toolkit includes a main workflow CLI,
preflight validation, and a file organizer for normalized batches.

## Features

- End-to-end DJ library workflow: scan → probe → tags → dedupe → normalize
- Preflight validation for tools and environment readiness
- Normalized batch organizer with quality ranking and quarantine
- Metadata stripping with configurable tag preservation (default: artist, track)
- Dynamic path resolution with workspace overrides
- Progress tracking, dry-run support, and detailed reporting

## Requirements

- Python 3.10+
- Tools: `ffmpeg`, `ffprobe`, `sqlite3`, `fpcalc`
- Python: `mutagen`

## Project Modules

- `scripts/djlib.py`: main DJLIB workflow CLI
- `scripts/preFlight_djlib_check.py`: environment validation
- `scripts/file_organizer`: normalized file organizer
- `COMMAND_CHEATSHEET_ALL.md`: full execution cheat sheet

## Quick Start

Run a preflight check:

```
python scripts/preFlight_djlib_check.py --music-root "/path/to/Music_2"
```

Run the file organizer in dry-run mode:

```
python -m scripts.file_organizer.main \
  --source "/path/to/normalized_20260124_140444" \
  --target "/path/to/Music_2" \
  --quarantine "/path/to/Music_2/quarantine" \
  --backup-root "/path/to/Music_2/backups" \
  --dry-run
```

## Workflow Safety

- Use `--dry-run` before applying changes
- Use `--prompt-backup` to control backup-on-overwrite
- Review quarantine contents before removal

## Architecture

- `djlib.py`: main orchestration CLI (scan → probe → tags → dedupe → normalize)
- `preFlight_djlib_check.py`: dependency and environment validation
- `file_organizer`: normalized batch organizer with dynamic paths
- `COMMAND_CHEATSHEET_ALL.md`: complete CLI usage and examples

## Troubleshooting

- Preflight errors: install missing binaries or Python modules, then rerun
- `--music-root` errors: verify path exists and is not `/` or `$HOME`
- Unexpected quarantines: review duplicate rules and quality ranking
- Slow runs: use `--limit` for smaller batches and validate disk throughput

## Documentation

For full command coverage and examples, see `COMMAND_CHEATSHEET_ALL.md`.
