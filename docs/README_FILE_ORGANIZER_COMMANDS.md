# DJLIB File Organizer Commands

Run all commands from the project root:

```
cd ~/.local/share/projects/djlib-cleanup
```

Organizes normalized files back into bucket roots, selects highest quality, and
quarantines duplicates.

## Dynamic Defaults (Recommended)

```
python -m scripts.file_organizer.main --prompt-backup --interactive-tags
```

## Explicit Paths

```
python -m scripts.file_organizer.main \
  --source "/path/to/normalized_20260124_140444" \
  --target "/path/to/music_root" \
  --quarantine "/path/to/music_root/quarantine" \
  --backup-root "/path/to/music_root/backups" \
  --prompt-backup \
  --interactive-tags
```

## Recursive Scan (Normalized Files Nested in Buckets)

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

## Dry Run

```
python -m scripts.file_organizer.main --dry-run --prompt-backup --interactive-tags
```

Note: `--prompt-backup` and `--interactive-tags` require an interactive TTY. If you run in
non-interactive mode (CI or tool runner), omit those flags.

## Skip Backup Archive Creation

```
python -m scripts.file_organizer.main --no-archive --prompt-backup
```

## Preflight Validation

```
python -m scripts.file_organizer.main --preflight
```

## Show Examples

```
python -m scripts.file_organizer.main --examples
python -m scripts.file_organizer.main --examples webui
python -m scripts.file_organizer.main --examples paths
```

## Use a Config File

```
python -m scripts.file_organizer.main --config scripts/file_organizer/config.toml
```

## Disable Web UI Auto-Launch

```
python -m scripts.file_organizer.main --no-webui
```

## Web UI

```
pip install fastapi uvicorn rq redis pydantic
redis-server
rq worker djlib
uvicorn scripts.file_organizer.web_ui:app --reload --host 0.0.0.0 --port 8000
```

## Web UI Launcher

```
python -m scripts.file_organizer.webui_launcher
```

## Web UI Health

```
curl http://localhost:8000/healthz
```

## Preserve Additional Tags

Defaults: `artist`, `track`.

```
python -m scripts.file_organizer.main --preserve-tags "album,title" --prompt-backup
```

## Operator Prompts

- Backup-on-overwrite (when `--prompt-backup` is used)
- Metadata tag selection (when `--interactive-tags` is used)
- Tie-breaking when two files are equal quality
- Batch continuation after each batch

## Output Locations

- Quarantine: `<target_root>/quarantine`
- Backups: `<target_root>/backups`
- Archive: `<target_root>/original_backup_stripped_<timestamp>.zip`
- Reports: `<project_root>/scripts/file_organizer/reports/`
- Run logs: `<project_root>/scripts/file_organizer/reports/run_logs/`
- Progress: `<project_root>/scripts/file_organizer/progress.json`

## Environment Variables

These help the file organizer auto-detect paths:

- `PROJECT_ROOT`: project directory (default `~/.local/share/projects/djlib-cleanup`)
- `WORKSPACE_ROOT`: workspace directory (default `~/.local/share/projects`)
- `DJLIB_SOURCE_DIR`: normalized source override
- `DJLIB_MUSIC_ROOT`: target music root override
- `DJLIB_MUSIC_ROOT_NAMES`: auto-detect target folder names (default `Music,music`)
- `DJLIB_OPERATOR`: operator name for run logs
- `REDIS_URL`: web UI job queue (default `redis://localhost:6379/0`)
- `DJLIB_WEBUI_AUTO`: auto-launch web UI on run (default `true`)
- `DJLIB_WEBUI_URL`: health check URL (default `http://127.0.0.1:8000/healthz`)

Example:

```
PROJECT_ROOT="$HOME/.local/share/projects/djlib-cleanup" \
WORKSPACE_ROOT="$HOME/.local/share/projects" \
python -m scripts.file_organizer.main --prompt-backup
```
