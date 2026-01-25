# DJLIB Main Workflow Commands

Run all commands from the project root:

```
cd ~/.local/share/projects/djlib-cleanup
```

## Required

- `--music-root` is mandatory and must be a valid directory.

## Common Options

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

## Global Flag Examples

All global flags should appear **before** the subcommand.

Template:

```
python scripts/djlib.py --music-root "/path/to/music_root" [global flags...] <subcommand> [subcommand options...]
```

```
python scripts/djlib.py --music-root "/path/to/music_root" --json summary
python scripts/djlib.py --music-root "/path/to/music_root" --limit 100 scan
python scripts/djlib.py --music-root "/path/to/music_root" --apply quarantine
python scripts/djlib.py --music-root "/path/to/music_root" --verbose scan
python scripts/djlib.py --music-root "/path/to/music_root" --quiet scan
python scripts/djlib.py --music-root "/path/to/music_root" --progress-every 250 scan
python scripts/djlib.py --music-root "/path/to/music_root" --progress-seconds 5 scan
python scripts/djlib.py --music-root "/path/to/music_root" --no-prompt resume
python scripts/djlib.py --music-root "/path/to/music_root" --workspace "/path/to/workspace" scan
python scripts/djlib.py --music-root "/path/to/music_root" --db "/path/to/manifest.sqlite" scan
python scripts/djlib.py --music-root "/path/to/music_root" --run-id "custom_run" scan
python scripts/djlib.py --music-root "/path/to/music_root" --label "Primary USB" scan
python scripts/djlib.py --music-root "/path/to/music_root" --no-analysis run
python scripts/djlib.py --music-root "/path/to/music_root" --analysis-commit-every 100 analysis
```

## Core Commands

```
python scripts/djlib.py --music-root "/path/to/music_root" scan
python scripts/djlib.py --music-root "/path/to/music_root" probe
python scripts/djlib.py --music-root "/path/to/music_root" tags
python scripts/djlib.py --music-root "/path/to/music_root" analysis
python scripts/djlib.py --music-root "/path/to/music_root" dedupe
```

## Full Pipeline Run

```
python scripts/djlib.py --music-root "/path/to/music_root" run
```

## Resume Pipeline

```
python scripts/djlib.py --music-root "/path/to/music_root" resume
python scripts/djlib.py --music-root "/path/to/music_root" resume --resume-from dedupe
python scripts/djlib.py --music-root "/path/to/music_root" resume --resume-log "/path/to/run_*.jsonl"
```

## Dedupe by Filename Similarity

```
python scripts/djlib.py --music-root "/path/to/music_root" --apply dedupe-filenames
python scripts/djlib.py --music-root "/path/to/music_root" --apply dedupe-filenames --threshold 0.97 --quarantine "/path/to/quarantine"
```

## Quarantine, Normalize, Cleanup

Note: `--apply` is a global option and should appear **before** the subcommand.

```
python scripts/djlib.py --music-root "/path/to/music_root" --apply quarantine
python scripts/djlib.py --music-root "/path/to/music_root" --apply normalize-tags
python scripts/djlib.py --music-root "/path/to/music_root" --apply normalize-tags --all
python scripts/djlib.py --music-root "/path/to/music_root" --apply normalize-filenames
python scripts/djlib.py --music-root "/path/to/music_root" --apply dedupe-titles
python scripts/djlib.py --music-root "/path/to/music_root" cleanup
```

## Progress and Logs

```
python scripts/djlib.py --music-root "/path/to/music_root" progress
python scripts/djlib.py --music-root "/path/to/music_root" progress --follow
python scripts/djlib.py --music-root "/path/to/music_root" logs --limit 20
```

## Explain a File Record

```
python scripts/djlib.py --music-root "/path/to/music_root" explain 12345
```

## Aliases, Runbook, SOP, Compliance

```
python scripts/djlib.py --music-root "/path/to/music_root" artist-aliases --search "artist name"
python scripts/djlib.py --music-root "/path/to/music_root" artist-aliases --file-edit
python scripts/djlib.py --music-root "/path/to/music_root" runbook --operator "chris"
python scripts/djlib.py --music-root "/path/to/music_root" sop
python scripts/djlib.py --music-root "/path/to/music_root" sop --playscript
python scripts/djlib.py --music-root "/path/to/music_root" compliance-check
```

## Show Examples

```
python scripts/djlib.py --examples
python scripts/djlib.py --examples scan
python scripts/djlib.py --examples resume
```
