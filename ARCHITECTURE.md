# Current Architecture

Auto Audio Ducker is a single-area Windows desktop audio utility that performs real-time WASAPI sidechain attenuation on a chosen background audio process whenever secondary applications output sound above a threshold. It ships both a dark studio Tkinter/Canvas GUI with system tray integration and a headless CLI, without requiring external audio drivers or virtual cables.

## Responsibility Map

This project uses a flat root module layout governed by [AGENTS.md](AGENTS.md):

- **WASAPI Sidechain Engine** ([engine.py](engine.py)) — Enumerates Windows Core Audio sessions via `pycaw` / `comtypes`, polls `IAudioMeterInformation` peak levels at ~33 Hz (`30 ms` interval), runs the sidechain envelope state machine (`IDLE` → `NORMAL` → `DUCKING` / `DUCKED` → `HOLDING` → `RESTORING`), and interpolates `ISimpleAudioVolume` master gain on the anchor process. Depends only on Windows COM (`comtypes`, `pycaw`) and the Python standard library.
- **Dark Studio GUI & Tray Controller** ([gui.py](gui.py)) — Entrypoint for desktop and Start Menu launches (also invoked via [run.bat](run.bat) and [run_silent.vbs](run_silent.vbs)). Enables Per-Monitor V2 DPI awareness and DWM Immersive Dark Titlebar, renders custom canvas controls (`MinimalSlider`, `AnimatedToggleSwitch`, `SignalMeterBar`, `ProcessSelector`, `MinimalScrollContainer`), consumes engine telemetry asynchronously through a thread-safe `queue.Queue`, and manages `pystray` background execution. Depends on [engine.py](engine.py), [config.py](config.py), [icons.py](icons.py), and [single_instance.py](single_instance.py).
- **Vector Icon & Brand Asset Renderer** ([icons.py](icons.py)) — Deterministic 4x-supersampled `PIL.ImageDraw` + `LANCZOS` vector renderer producing `14px–18px` monochrome UI icons, anti-aliased slider/toggle sprites, state-reactive tray icons, and multi-size brand assets (`app_icon.ico` across 16–256 px and `icon.png`). Standalone module depending only on `Pillow`.
- **Command-Line Interface** ([cli.py](cli.py)) — Terminal entrypoint wrapping [engine.py](engine.py) for headless monitoring and active audio session listing (`--list-apps`).
- **Configuration Persistence** ([config.py](config.py)) — Loads and writes user settings to git-ignored `config.json` with safe fallback to `DEFAULT_CONFIG` (mirrored in [config.example.json](config.example.json)).
- **Single-Instance IPC** ([single_instance.py](single_instance.py)) — Localhost TCP listener (`127.0.0.1:52984`) ensuring duplicate shortcut launches wake the existing GUI window (`SHOW\n`) and exit cleanly.
- **Verification Suite** ([test_engine.py](test_engine.py), [test_ui.py](test_ui.py)) — Automated `unittest` coverage for WASAPI session discovery, engine state/config invariants, IPC wakeup on isolated ports, deterministic icon rendering, English/no-emoji compliance, and headless withdrawn-`tk.Tk()` UI widget interactions.

## Primary Runtime Flow

1. **Startup & Single-Instance Gate**: User launches [gui.py](gui.py) (directly or via [run.bat](run.bat) / [run_silent.vbs](run_silent.vbs)) → `notify_existing_instance()` probes `127.0.0.1:52984` → if an instance is active, sends `SHOW\n` to focus the running studio window and exits `0`; otherwise initializes High-DPI + Dark Titlebar, loads `config.json` via [config.py](config.py), and starts `SingleInstanceServer`.
2. **Audio Polling & Attenuation Loop**: `AudioDucker.start()` spawns daemon thread `AudioDuckerThread` with thread-local `comtypes.CoInitialize()` → refreshes WASAPI sessions every `1.2 s` (or immediately on routing edits) → samples trigger `GetPeakValue()` against `audio_threshold` → transitions state machine with `hold_time` anti-pumping delay → ramps `current_anchor_vol` smoothly over `fade_duration` via `ISimpleAudioVolume.SetMasterVolume()` → pushes `(state, current_vol, trigger_peak, trigger_source)` to GUI `msg_queue` or CLI callback.
3. **Failure & Recovery**: Terminated processes and stale COM session pointers are caught per-session and cleared on the next refresh cycle. Stopping the engine or exiting the app always calls `_restore_anchor_immediately()` so the anchor application is never stranded at attenuated volume. Uncaught GUI exceptions are logged to `error.log` before alerting the user.

## Contracts and Invariants

- **OS Shortcut Bindings**: `gui.py`, `cli.py`, `run.bat`, `run_silent.vbs`, and `app_icon.ico` are fixed public entrypoints referenced by external Windows shortcuts and must not be renamed.
- **Configuration Schema** ([config.example.json](config.example.json)): `anchor_app` (`str`), `trigger_app` (`str`, `""` = automatic), `ducked_volume` (`int`, `0–85`, strictly `< normal_volume`), `normal_volume` (`int`, `20–100`), `hold_time` (`float`, seconds), `fade_duration` (`float`, seconds), `audio_threshold` (`float`, linear amplitude `0.001–0.5`), `minimize_to_tray` (`bool`), `auto_start` (`bool`).
- **COM Thread Affinity**: Every background thread calling `pycaw` / WASAPI APIs must wrap execution in `comtypes.CoInitialize()` / `comtypes.CoUninitialize()`. Tkinter widgets must only be mutated on the main UI thread.

## Related Decisions

- **Perceptual Square-Root Trigger Meter Scaling**: Both live trigger peaks and the amber threshold hairline marker in [gui.py](gui.py) map linear WASAPI amplitude through `sqrt(peak)` so typical low-amplitude speech thresholds (`1.5%` / `-36.5 dB`) remain clearly visible and mathematically aligned on the meter bar.
- **4x Supersampled LANCZOS Vector Rendering**: Standard Tkinter Canvas primitives lack sub-pixel anti-aliasing on ovals and arcs; rendering brand icons, monochrome UI icons, slider thumbs, and animated toggle pills through [icons.py](icons.py) delivers crisp hardware-grade geometry without heavy external GUI frameworks.
