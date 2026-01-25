from __future__ import annotations

import os
import subprocess
import sys
import time

from redis import Redis


def _redis_ready() -> bool:
    url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    try:
        client = Redis.from_url(url)
        return client.ping()
    except Exception:
        return False


def launch_webui(background: bool = False) -> None:
    if not _redis_ready():
        raise RuntimeError("Redis is not reachable. Start redis-server first.")

    worker = None
    autostart = os.environ.get("DJLIB_WEBUI_AUTOSTART_WORKER", "true").lower() != "false"
    if autostart:
        worker = subprocess.Popen([sys.executable, "-m", "rq", "worker", "djlib"])
        time.sleep(0.5)

    host = os.environ.get("DJLIB_WEBUI_HOST", "0.0.0.0")
    port = int(os.environ.get("DJLIB_WEBUI_PORT", "8000"))
    if background:
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "scripts.file_organizer.web_ui:app", "--host", host, "--port", str(port)],
        )
        return

    try:
        import uvicorn

        uvicorn.run("scripts.file_organizer.web_ui:app", host=host, port=port, reload=True)
    finally:
        if worker:
            worker.terminate()


def main() -> None:
    try:
        launch_webui()
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
