# DJLIB Cleanup Toolkit

DJLIB cleanup utilities for scanning, dedupe, normalization, and safe organization
of DJ libraries. This repository includes the primary `djlib.py` workflow, a
preflight checker, and a file organizer for normalized batches.

## Requirements

- Python 3.10+
- Tools: `ffmpeg`, `ffprobe`, `sqlite3`, `fpcalc`
- Python: `mutagen`

## Key Modules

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

For full command coverage, see `COMMAND_CHEATSHEET_ALL.md`.
