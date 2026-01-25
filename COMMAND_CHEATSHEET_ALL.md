# DJLIB Project Command Execution Cheat Sheet

This cheat sheet covers all executable modules in this repository:

- `scripts/djlib.py` (main DJLIB workflow)
- `scripts/preFlight_djlib_check.py` (environment validation)
- `scripts/file_organizer` (normalized file organizer)

Run all commands from the project root:

```
cd ~/.local/share/projects/djlib-cleanup
```

## 1) DJLIB Main Workflow (`scripts/djlib.py`)

### Required

- `--music-root` is mandatory and must be a valid directory.

### Common Options

```
--music-root <path>          Required. Music directory root to manage.
--workspace <path>           Override workspace (state/logs/checkpoints/quarantine).
--db <path>                  Override SQLite db path.
--run-id <id>                Override run id.
--label <label>              Optional label for root registration.
--json                        Emit JSON for summary/explain.
--limit <n>                  Limit items processed per command (0=unlimited).
--apply                       Apply changes (quarantine/tag writes/renames).
-v / --verbose                Verbose progress output.
-q / --quiet                  Suppress progress output.
--progress-every <n>         Emit progress every N items.
--progress-seconds <secs>    Emit progress every N seconds.
--no-prompt                  Skip prompt on interrupted runs.
```

### Global Flag Examples

All global flags should appear **before** the subcommand.

Template:

```
python scripts/djlib.py --music-root "/path/to/Music_2" [global flags...] <subcommand> [subcommand options...]
```

```
python scripts/djlib.py --music-root "/path/to/Music_2" --json summary
python scripts/djlib.py --music-root "/path/to/Music_2" --limit 100 scan
python scripts/djlib.py --music-root "/path/to/Music_2" --apply quarantine
python scripts/djlib.py --music-root "/path/to/Music_2" --verbose scan
python scripts/djlib.py --music-root "/path/to/Music_2" --quiet scan
python scripts/djlib.py --music-root "/path/to/Music_2" --progress-every 250 scan
python scripts/djlib.py --music-root "/path/to/Music_2" --progress-seconds 5 scan
python scripts/djlib.py --music-root "/path/to/Music_2" --no-prompt resume
python scripts/djlib.py --music-root "/path/to/Music_2" --workspace "/path/to/workspace" scan
python scripts/djlib.py --music-root "/path/to/Music_2" --db "/path/to/manifest.sqlite" scan
python scripts/djlib.py --music-root "/path/to/Music_2" --run-id "custom_run" scan
python scripts/djlib.py --music-root "/path/to/Music_2" --label "Primary USB" scan
python scripts/djlib.py --music-root "/path/to/Music_2" --no-analysis run
python scripts/djlib.py --music-root "/path/to/Music_2" --analysis-commit-every 100 analysis
```

### Core Commands

```
python scripts/djlib.py --music-root "/path/to/Music_2" scan
python scripts/djlib.py --music-root "/path/to/Music_2" probe
python scripts/djlib.py --music-root "/path/to/Music_2" tags
python scripts/djlib.py --music-root "/path/to/Music_2" analysis
python scripts/djlib.py --music-root "/path/to/Music_2" dedupe
```

### Full Pipeline Run

```
python scripts/djlib.py --music-root "/path/to/Music_2" run
```

### Resume Pipeline

```
python scripts/djlib.py --music-root "/path/to/Music_2" resume
python scripts/djlib.py --music-root "/path/to/Music_2" resume --resume-from dedupe
python scripts/djlib.py --music-root "/path/to/Music_2" resume --resume-log "/path/to/run_*.jsonl"
```

### Dedupe by Filename Similarity

```
python scripts/djlib.py --music-root "/path/to/Music_2" --apply dedupe-filenames
python scripts/djlib.py --music-root "/path/to/Music_2" --apply dedupe-filenames --threshold 0.97 --quarantine "/path/to/quarantine"
```

### Quarantine, Normalize, Cleanup

Note: `--apply` is a global option and should appear **before** the subcommand.

```
python scripts/djlib.py --music-root "/path/to/Music_2" --apply quarantine
python scripts/djlib.py --music-root "/path/to/Music_2" --apply normalize-tags
python scripts/djlib.py --music-root "/path/to/Music_2" --apply normalize-tags --all
python scripts/djlib.py --music-root "/path/to/Music_2" --apply normalize-filenames
python scripts/djlib.py --music-root "/path/to/Music_2" --apply dedupe-titles
python scripts/djlib.py --music-root "/path/to/Music_2" cleanup
```

### Progress and Logs

```
python scripts/djlib.py --music-root "/path/to/Music_2" progress
python scripts/djlib.py --music-root "/path/to/Music_2" progress --follow
python scripts/djlib.py --music-root "/path/to/Music_2" logs --limit 20
```

### Explain a File Record

```
python scripts/djlib.py --music-root "/path/to/Music_2" explain 12345
```

### Aliases, Runbook, SOP, Compliance

```
python scripts/djlib.py --music-root "/path/to/Music_2" artist-aliases --search "artist name"
python scripts/djlib.py --music-root "/path/to/Music_2" artist-aliases --file-edit
python scripts/djlib.py --music-root "/path/to/Music_2" runbook --operator "chris"
python scripts/djlib.py --music-root "/path/to/Music_2" sop
python scripts/djlib.py --music-root "/path/to/Music_2" sop --playscript
python scripts/djlib.py --music-root "/path/to/Music_2" compliance-check
```

## 2) Preflight Check (`scripts/preFlight_djlib_check.py`)

Validates system dependencies and music root safety.

### Options

```
--music-root <path>     Required.
--install-missing       Reserved for future use (flag only).
--strict                Reserved for future use (flag only).
--json                  Emit JSON output.
```

### Examples

```
python scripts/preFlight_djlib_check.py --music-root "/path/to/Music_2"
python scripts/preFlight_djlib_check.py --music-root "/path/to/Music_2" --json
```

Exit codes:

- `0`: OK (no warnings)
- `1`: OK with warnings
- `2`: Errors detected
- `5`: Unsafe or missing music root

## 3) File Organizer (`scripts/file_organizer`)

Organizes normalized files back into bucket roots, selects highest quality, and quarantines duplicates.

### Dynamic Defaults (Recommended)

```
python -m scripts.file_organizer.main --prompt-backup --interactive-tags
```

### Explicit Paths

```
python -m scripts.file_organizer.main \
  --source "/path/to/normalized_20260124_140444" \
  --target "/path/to/Music_2" \
  --quarantine "/path/to/Music_2/quarantine" \
  --backup-root "/path/to/Music_2/backups" \
  --prompt-backup \
  --interactive-tags
```

### Recursive Scan (Normalized Files Nested in Buckets)

```
python -m scripts.file_organizer.main \
  --source "/path/to/music_root" \
  --recursive \
  --source-filter "normalized_20260124_140444" \
  --target "/path/to/music_root" \
  --quarantine "/path/to/music_root/quarantine" \
  --backup-root "/path/to/music_root/backups" \
  --prompt-backup
```

### Dry Run

```
python -m scripts.file_organizer.main --dry-run --prompt-backup --interactive-tags
```

Note: `--prompt-backup` and `--interactive-tags` require an interactive TTY. If you run in
non-interactive mode (CI or tool runner), omit those flags.

### Skip Backup Archive Creation

```
python -m scripts.file_organizer.main --no-archive --prompt-backup
```

### Preserve Additional Tags

Defaults: `artist`, `track`.

```
python -m scripts.file_organizer.main --preserve-tags "album,title" --prompt-backup
```

### Operator Prompts

- Backup-on-overwrite (when `--prompt-backup` is used)
- Metadata tag selection (when `--interactive-tags` is used)
- Tie-breaking when two files are equal quality
- Batch continuation after each batch

### Output Locations

- Quarantine: `<target_root>/quarantine`
- Backups: `<target_root>/backups`
- Archive: `<target_root>/original_backup_stripped_<timestamp>.zip`
- Reports: `<project_root>/scripts/file_organizer/reports/`
- Progress: `<project_root>/scripts/file_organizer/progress.json`

### Environment Variables

These help the file organizer auto-detect paths:

- `PROJECT_ROOT`: project directory (default `~/.local/share/projects/djlib-cleanup`)
- `WORKSPACE_ROOT`: workspace directory (default `~/.local/share/projects`)

Example:

```
PROJECT_ROOT="$HOME/.local/share/projects/djlib-cleanup" \
WORKSPACE_ROOT="$HOME/.local/share/projects" \
python -m scripts.file_organizer.main --prompt-backup
```
