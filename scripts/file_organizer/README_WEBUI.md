# DJLIB File Organizer Web UI

This Web UI provides a lightweight browser interface to run preflight checks,
start organizer runs, and monitor progress. It uses the same configuration and
progress file as the CLI.

## Requirements

```bash
pip install fastapi uvicorn rq redis pydantic
```

## Quick Start

1. Configure paths in `scripts/file_organizer/config.toml`.
2. Start Redis (required for RQ):

```bash
redis-server
```

3. Start an RQ worker (separate terminal):

```bash
rq worker djlib
```

4. Start the server:

```bash
uvicorn scripts.file_organizer.web_ui:app --reload --host 0.0.0.0 --port 8000
```

5. Open `http://localhost:8000`.

### One-Command Launcher (Recommended)

This starts the Web UI and an RQ worker automatically (Redis must already be running):

```bash
python -m scripts.file_organizer.webui_launcher
```

Set `DJLIB_WEBUI_AUTOSTART_WORKER=false` if you want to run the worker separately.

### Auto-Launch On Runs (Default)

When you run the file organizer CLI, the Web UI auto-starts if it is not already
running. Disable this behavior with `--no-webui` or by setting:

```bash
export DJLIB_WEBUI_AUTO=false
```

## Configuration

The Web UI reads `scripts/file_organizer/config.toml` (auto-generated on first
run) and mirrors the CLI defaults. Example:

```toml
[file_organizer]
source_dir = "/path/to/normalized"
target_root = "/path/to/music"
quarantine_root = "/path/to/music/quarantine"
backup_root = "/path/to/music/backups"
batch_size = 200
source_recursive = true
backup_overwrites = true
create_archive = true
dry_run = false

preserve_tags = ["artist", "track", "title"]
```

## UI Controls

- Run Preflight: validates configuration and permissions
- Run Organizer: starts a full run (respects config)
- Dry Run: starts a run with dry-run enabled

## API Endpoints

### GET /
Returns the Web UI HTML page.

### GET /api/status
Returns current state and last error.

Example response:

```json
{
  "status": "running",
  "last_error": null
}
```

### GET /api/progress
Returns progress summary and full details from `progress.json`.

Example response:

```json
{
  "summary": {
    "processed": 12,
    "errors": 0,
    "actions": 18
  },
  "details": {
    "processed": ["track_01", "track_02"],
    "errors": [],
    "actions": []
  }
}
```

### POST /api/preflight
Runs the preflight validation. Returns `success: true` if checks pass.

Example:

```bash
curl -X POST http://localhost:8000/api/preflight
```

### POST /api/run
Starts the organizer in the background. Optionally override dry run.

Examples:

```bash
# Normal run
curl -X POST http://localhost:8000/api/run

# Dry run override
curl -X POST http://localhost:8000/api/run \
  -H "Content-Type: application/json" \
  -d '{"dry_run": true}'
```

## Operational Notes

- The UI is a thin wrapper around the CLI workflow; it does not replace
  configuration or safety checks.
- Only one run can execute at a time. The API returns HTTP 409 if a run is
  already in progress.
- Progress updates read from `scripts/file_organizer/progress.json`.
- Run audit logs are stored in `scripts/file_organizer/reports/run_logs/`.

## Troubleshooting

- If `/api/preflight` fails, verify the paths in `config.toml` and ensure the
  directories exist and are writable.
- If the UI shows `error`, check terminal output for the exception message.
## Environment Variables

```bash
export REDIS_URL="redis://localhost:6379/0"
export DJLIB_OPERATOR="DJ Name"
export DJLIB_WEBUI_AUTOSTART_WORKER=true
export DJLIB_WEBUI_AUTO=true
export DJLIB_WEBUI_URL="http://127.0.0.1:8000/healthz"
export DJLIB_WEBUI_HOST="0.0.0.0"
export DJLIB_WEBUI_PORT="8000"
```

You can store these in `.env` (ignored by git).

Avoid placing secrets in `config.toml`; keep them in environment variables or
`.env`.

### GET /healthz
Simple health check for load balancers/containers.

### GET /api/progress/stream
Server-sent events (SSE) stream for real-time progress updates.

Example:

```bash
curl -N http://localhost:8000/api/progress/stream
```
