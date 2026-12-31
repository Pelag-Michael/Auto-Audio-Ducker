# Auto Audio Ducker — Agent & Contributor Rules

## Scoped Workflow Rules

### Starting or Changing Scope

1. Identify the target module before editing. Read this root `AGENTS.md` first, check [CONTEXT.md](CONTEXT.md) when resuming work or reviewing verified status, and consult [ARCHITECTURE.md](ARCHITECTURE.md) before changing module boundaries, IPC ports, configuration keys, or OS launcher filenames.
2. Keep this repository flat and cohesive. Place new runtime helpers beside the module that owns them, and place automated tests in `test_*.py` at the project root so `unittest` discovery picks them up automatically. Never commit runtime logs (`error.log`), `__pycache__/`, or personal `config.json` files.

### OS Binding & Runtime Safety Invariants

- **Preserve Launcher & Entrypoint Filenames**: Never rename or move `gui.py`, `cli.py`, `run.bat`, `run_silent.vbs`, or `app_icon.ico`. External Windows Start Menu shortcuts target `gui.py` and `app_icon.ico` directly.
- **Protect Live Background Sessions**: Do not terminate running `pythonw.exe` processes during development or testing. Unit tests and headless Tkinter tests must avoid binding the production IPC port (`52984`) and must not overwrite the user's live `config.json` or mutate active user audio sessions (`Spotify.exe`).
- **Backward-Compatible Configuration**: Preserve all existing keys and types in [config.py](config.py) and [config.example.json](config.example.json) (`anchor_app`, `trigger_app`, `ducked_volume`, `normal_volume`, `hold_time`, `fade_duration`, `audio_threshold`, `minimize_to_tray`, `auto_start`).

### UI, Branding, and Documentation Standards

- **100% English Surface**: Keep every window title, label, status pill, dialog, tray menu item, CLI flag/output, and documentation file in concise, natural English.
- **Zero Emojis & Monochrome Vector Iconography**: Never introduce emojis or raw ASCII symbol hacks into UI controls or logs. Render all UI, tray, and brand icons deterministically through [icons.py](icons.py) using 4x supersampling + `LANCZOS` downscaling.
- **Custom Studio Controls & Motion**: Use custom dark canvas controls (`MinimalSlider`, `AnimatedToggleSwitch`, `SignalMeterBar`, `ProcessSelector`, and `MinimalScrollContainer` `6px` scroller), fixed-width tabular monospace readouts (`Cascadia Mono` / `Consolas`), `160ms` cubic ease-out micro-motion with Windows `prefers-reduced-motion` (`SPI_GETCLIENTAREAANIMATION`) compliance, and Windows 10/11 Immersive Dark Titlebar + High-DPI awareness.

### Before Finishing a Unit of Work

Review the diff across modified files, run the automated test suite, and synchronize [ARCHITECTURE.md](ARCHITECTURE.md) or [CONTEXT.md](CONTEXT.md) whenever entrypoints, module contracts, verification results, or next steps change:

| What Changed | Required Update |
| --- | --- |
| Read-only inspection, minor internal formatting, or local scratch checks | Do not add noise or date-only churn to `CONTEXT.md` |
| Milestone reached, verification completed, blocker found, or handoff needed | Update [CONTEXT.md](CONTEXT.md) with verified outcome, active scope, commands run, and next steps (keep concise, ~1 screen) |
| Entrypoints, module dependencies, `config.json` schema, IPC protocol, or audio loop invariants changed | Update [ARCHITECTURE.md](ARCHITECTURE.md) and [config.example.json](config.example.json) in the same change |
| Test commands, file layout conventions, or new sub-areas introduced | Update this `AGENTS.md` and register any new subdirectory area in [ARCHITECTURE.md](ARCHITECTURE.md) |

## Verification Commands

- Automated unit & headless UI tests:
  `python -m unittest discover -s . -p "test_*.py"`
- CLI smoke check:
  `python cli.py --help`
- Deterministic brand asset regeneration (`app_icon.ico`, `icon.png`):
  `python icons.py`
