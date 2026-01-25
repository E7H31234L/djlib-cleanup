#!/usr/bin/env python3
import argparse, shutil, sys, os, sqlite3, json, platform, time
from pathlib import Path

REQUIRED_BINS = ["ffmpeg", "ffprobe", "sqlite3", "fpcalc"]
OPTIONAL_BINS = ["essentia_streaming_extractor_music", "essentia_streaming_extractor", "keyfinder-cli"]
REQUIRED_PY = ["mutagen"]

def which(name):
    return shutil.which(name)

def die(msg, code=2):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)

def check_sqlite():
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA foreign_keys=ON;")
    con.close()

def main():
    if "--examples" in sys.argv:
        print(
            "\n".join(
                [
                    "DJLIB Preflight Examples",
                    "",
                    "Basic check:",
                    "  python scripts/preFlight_djlib_check.py --music-root \"/path/to/music_root\"",
                    "",
                    "JSON output:",
                    "  python scripts/preFlight_djlib_check.py --music-root \"/path/to/music_root\" --json",
                ]
            )
        )
        sys.exit(0)
    ap = argparse.ArgumentParser("djlib-preflight")
    ap.add_argument("--music-root", required=True)
    ap.add_argument("--install-missing", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--examples", action="store_true", help="Show example commands and exit")
    args = ap.parse_args()

    result = {"warnings": [], "errors": []}

    music_root = Path(args.music_root).expanduser().resolve()
    if not music_root.is_dir():
        die("Music root does not exist", 5)

    for bad in [Path("/"), Path.home()]:
        if music_root == bad:
            die("Unsafe music root", 5)

    for b in REQUIRED_BINS:
        if not which(b):
            result["errors"].append(f"missing:{b}")

    for b in OPTIONAL_BINS:
        if not which(b):
            result["warnings"].append(f"missing_optional:{b}")

    for mod in REQUIRED_PY:
        try:
            __import__(mod)
        except Exception:
            result["errors"].append(f"missing_python:{mod}")

    try:
        check_sqlite()
    except Exception as e:
        result["errors"].append(f"sqlite:{e}")

    ws = Path.home() / ".local/share/djlib"
    ws.mkdir(parents=True, exist_ok=True)

    if result["errors"]:
        if args.json:
            print(json.dumps(result, indent=2))
        sys.exit(2)

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print("Preflight OK")

    sys.exit(0 if not result["warnings"] else 1)

if __name__ == "__main__":
    main()
