# DJLIB Preflight Check Commands

Run all commands from the project root:

```
cd ~/.local/share/projects/djlib-cleanup
```

Validates system dependencies and music root safety.

## Options

```
--music-root <path>     Required.
--install-missing       Reserved for future use (flag only).
--strict                Reserved for future use (flag only).
--json                  Emit JSON output.
```

## Examples

```
python scripts/preFlight_djlib_check.py --music-root "/path/to/music_root"
python scripts/preFlight_djlib_check.py --music-root "/path/to/music_root" --json
```

## Show Examples

```
python scripts/preFlight_djlib_check.py --examples
```

Exit codes:

- `0`: OK (no warnings)
- `1`: OK with warnings
- `2`: Errors detected
- `5`: Unsafe or missing music root
