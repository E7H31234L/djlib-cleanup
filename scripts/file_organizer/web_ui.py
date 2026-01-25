from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from rq.job import Job

from .config import BATCH_SIZE_DEFAULT, Config
from .config_loader import default_config_path, load_file_organizer_config
from .queue_runner import enqueue_run, redis_connection
from .preflight import run_preflight


class AppState:
    def __init__(self) -> None:
        self.status = "idle"
        self.last_error: Optional[str] = None
        self.job_id: Optional[str] = None
        self.rate_limit: Dict[str, list[float]] = {}


STATE = AppState()
app = FastAPI()


def _build_preserve_tags(config: Config, config_preserve: Dict[str, str]) -> Dict[str, str]:
    preserve = dict(config.default_preserved_tags or {})
    for tag, action in config_preserve.items():
        cleaned = str(tag).strip().lower()
        if cleaned:
            preserve[cleaned] = action
    return preserve


def _load_config() -> tuple[Config, Dict[str, str], bool, bool]:
    config_path = default_config_path()
    config_data = load_file_organizer_config(config_path)
    settings = config_data.get("settings", {})
    preserve_from_config = config_data.get("preserve_tags", {})

    config = Config(
        batch_size=settings.get("batch_size", BATCH_SIZE_DEFAULT),
        source_dir=settings.get("source_dir"),
        target_root=settings.get("target_root"),
        quarantine_root=settings.get("quarantine_root"),
        report_dir=settings.get("report_dir"),
        progress_file=settings.get("progress_file"),
        backup_root=settings.get("backup_root"),
        source_recursive=bool(settings.get("source_recursive", False)),
        source_filter=settings.get("source_filter"),
        backup_overwrites=settings.get("backup_overwrites", True),
    )
    preserve_tags = _build_preserve_tags(config, preserve_from_config)
    create_archive = settings.get("create_archive", True)
    dry_run = settings.get("dry_run", False)
    return config, preserve_tags, create_archive, dry_run


def _read_progress(progress_file: Path) -> Dict[str, Any]:
    if not progress_file.exists():
        return {"processed": [], "errors": [], "actions": []}
    try:
        with open(progress_file, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {"processed": [], "errors": [], "actions": []}


def _rate_limit(request: Request, limit: int = 30, window: int = 60) -> None:
    client = request.client.host if request.client else "unknown"
    now = time.time()
    history = STATE.rate_limit.setdefault(client, [])
    history[:] = [t for t in history if now - t < window]
    if len(history) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    history.append(now)


def _job_status() -> str:
    if not STATE.job_id:
        return STATE.status
    try:
        job = Job.fetch(STATE.job_id, connection=redis_connection())
        if job.is_finished:
            return "completed"
        if job.is_failed:
            if job.exc_info:
                STATE.last_error = job.exc_info.splitlines()[-1]
            return "error"
        return "running"
    except Exception:
        return STATE.status


@app.get("/")
def home() -> HTMLResponse:
    html = """
<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>DJLIB File Organizer</title>
    <style>
      :root {
        color-scheme: light;
        font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
        background: radial-gradient(circle at top, #f5f0e6, #f7f7f4 45%, #e9eef0);
        color: #1a1f25;
      }
      body { margin: 0; padding: 32px; }
      .container { max-width: 960px; margin: 0 auto; }
      h1 { font-size: 32px; margin-bottom: 8px; }
      p { margin: 0 0 16px; color: #3a4552; }
      .panel { background: #ffffffcc; border-radius: 16px; padding: 20px; box-shadow: 0 10px 30px rgba(0,0,0,0.08); }
      .row { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 16px; }
      button {
        border: none;
        background: #1f5b5c;
        color: white;
        padding: 10px 16px;
        border-radius: 10px;
        font-weight: 600;
        cursor: pointer;
      }
      button.secondary { background: #3c4b5a; }
      button:disabled { opacity: 0.5; cursor: not-allowed; }
      pre { background: #0f1720; color: #f1f5f9; padding: 12px; border-radius: 12px; overflow-x: auto; }
      .status { font-weight: 600; }
      .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; margin-top: 16px; }
    </style>
  </head>
  <body>
    <div class="container">
      <h1>DJLIB File Organizer</h1>
      <p>Run preflight checks, start runs, and monitor progress.</p>
      <div class="panel">
        <div class="grid">
          <div>
            <div>Status: <span class="status" id="status">idle</span></div>
            <div>Last error: <span id="lastError">none</span></div>
          </div>
          <div>
            <div>Processed: <span id="processedCount">0</span></div>
            <div>Errors: <span id="errorCount">0</span></div>
          </div>
        </div>
        <div class="row">
          <button id="preflightBtn">Run Preflight</button>
          <button id="runBtn">Run Organizer</button>
          <button id="dryRunBtn" class="secondary">Dry Run</button>
        </div>
        <h3>Progress</h3>
        <pre id="progress">Loading...</pre>
      </div>
    </div>
    <script>
      async function fetchStatus() {
        const res = await fetch('/api/status');
        const data = await res.json();
        document.getElementById('status').textContent = data.status;
        document.getElementById('lastError').textContent = data.last_error || 'none';
      }

      async function fetchProgress() {
        const res = await fetch('/api/progress');
        const data = await res.json();
        document.getElementById('processedCount').textContent = data.summary.processed;
        document.getElementById('errorCount').textContent = data.summary.errors;
        document.getElementById('progress').textContent = JSON.stringify(data.details, null, 2);
      }

      async function runAction(path, payload) {
        const res = await fetch(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: payload ? JSON.stringify(payload) : '{}',
        });
        if (!res.ok) {
          const message = await res.text();
          alert(message || 'Request failed');
        }
        await refresh();
      }

      async function refresh() {
        await Promise.all([fetchStatus(), fetchProgress()]);
      }

      document.getElementById('preflightBtn').addEventListener('click', () => runAction('/api/preflight'));
      document.getElementById('runBtn').addEventListener('click', () => runAction('/api/run'));
      document.getElementById('dryRunBtn').addEventListener('click', () => runAction('/api/run', { dry_run: true }));

      refresh();

      if (!!window.EventSource) {
        const source = new EventSource('/api/progress/stream');
        source.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data);
            document.getElementById('processedCount').textContent = data.summary.processed;
            document.getElementById('errorCount').textContent = data.summary.errors;
            document.getElementById('progress').textContent = JSON.stringify(data.details, null, 2);
          } catch (err) {
            console.error(err);
          }
        };
      } else {
        setInterval(fetchProgress, 5000);
      }
    </script>
  </body>
</html>
"""
    return HTMLResponse(html)


@app.get("/api/status")
def status(request: Request) -> JSONResponse:
    _rate_limit(request)
    return JSONResponse(
        {
            "status": _job_status(),
            "last_error": STATE.last_error,
            "job_id": STATE.job_id,
        }
    )


@app.get("/healthz")
def healthz() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@app.get("/api/progress")
def progress(request: Request) -> JSONResponse:
    _rate_limit(request)
    try:
        config, _, _, _ = _load_config()
        if not config.progress_file:
            raise HTTPException(status_code=500, detail="Progress file is not configured")
        progress = _read_progress(config.progress_file)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    summary = {
        "processed": len(progress.get("processed", [])),
        "errors": len(progress.get("errors", [])),
        "actions": len(progress.get("actions", [])),
    }
    return JSONResponse({"summary": summary, "details": progress})


@app.get("/api/progress/stream")
async def progress_stream(request: Request) -> StreamingResponse:
    _rate_limit(request)
    async def event_stream():
        while True:
            config, _, _, _ = _load_config()
            if not config.progress_file:
                payload = json.dumps({"error": "Progress file is not configured"})
                yield f"event: error\ndata: {payload}\n\n"
                return
            progress = _read_progress(config.progress_file)
            summary = {
                "processed": len(progress.get("processed", [])),
                "errors": len(progress.get("errors", [])),
                "actions": len(progress.get("actions", [])),
            }
            payload = json.dumps({"summary": summary, "details": progress})
            yield f"data: {payload}\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/api/preflight")
async def preflight(request: Request) -> JSONResponse:
    _rate_limit(request)
    try:
        config, preserve_tags, create_archive, dry_run = _load_config()
        ok = run_preflight(config, preserve_tags, create_archive=create_archive, dry_run=dry_run)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return JSONResponse({"success": ok})


@app.post("/api/run")
async def run(request: Request) -> JSONResponse:
    _rate_limit(request)
    payload: Dict[str, Any] = {}
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    dry_run_override = payload.get("dry_run") if isinstance(payload, dict) else None

    if STATE.job_id and _job_status() == "running":
        raise HTTPException(status_code=409, detail="Organizer already running")

    try:
        job_id = enqueue_run(dry_run_override=dry_run_override)
    except Exception as exc:
        STATE.last_error = str(exc)
        raise HTTPException(status_code=500, detail=str(exc))

    STATE.status = "running"
    STATE.last_error = None
    STATE.job_id = job_id
    return JSONResponse({"status": "queued", "job_id": job_id})
