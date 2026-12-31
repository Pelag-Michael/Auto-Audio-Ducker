# Auto Audio Ducker

Real-time WASAPI sidechain audio attenuation utility for Windows 10 and Windows 11.

Auto Audio Ducker monitors live audio output levels across Windows processes and smoothly lowers your background music or media player (**Anchor**, such as `Spotify.exe`) whenever another application (**Trigger**, such as a browser video, voice call, media player, or game) produces sound above a configurable threshold. When secondary audio stops, the anchor volume holds briefly to prevent speech pumping and fades smoothly back to its normal level.

---

## Key Capabilities

- **Automatic WASAPI Sidechain Detection** — Monitors real-time Windows Core Audio peak meters (`IAudioMeterInformation`) rather than window focus. Background music attenuates only when another process actively outputs sound above the trigger threshold.
- **Flexible Audio Routing** — Target any background audio process as the Anchor (default `Spotify.exe`) and either monitor all other active audio sessions automatically or lock sidechain detection to a single Trigger executable.
- **Calibrated Envelope Controls** — Independent control over Normal Volume (`20%–100%`), Ducked Volume (`0%–85%`), Trigger Threshold (`0.2%–15.0%`), anti-pumping Hold Time (`0.20–10.00 s`), and smooth Fade Duration (`50–2000 ms`) with live decibel readouts.
- **Minimalist Dark Studio Interface** — High-DPI Per-Monitor V2 rendering, Windows 10/11 Immersive Dark Titlebar, 4x-supersampled monochrome vector iconography, custom `4px` canvas sliders, `160ms` cubic ease-out toggle switches, a minimal `6px` dark canvas scroller, and dual peak-hold signal meters with live threshold markers.
- **Background Tray & Single-Instance Operation** — Runs silently in the Windows notification area with state-reactive tray icons (`Monitoring`, `Ducking Active`, `Paused`) and localhost IPC wakeup so launching the shortcut focuses the active studio window instead of spawning duplicates.
- **Headless CLI Mode** — Full command-line interface for terminal workflows, scripts, and audio session inspection.

---

## Requirements

- **OS**: Windows 10 or Windows 11
- **Python**: 3.10+ (with standard `tkinter`)
- **Dependencies**: listed in [requirements.txt](requirements.txt) (`pycaw`, `comtypes`, `Pillow`, `pystray`)

Install dependencies inside your Python environment:

```powershell
pip install -r requirements.txt
```

---

## Quick Start

### Desktop Studio GUI

- **Interactive launch**:
  ```powershell
  python gui.py
  ```
- **Background / shortcut launch (no console window)**:
  Double-click [run.bat](run.bat) or [run_silent.vbs](run_silent.vbs).

Inside the studio window:
1. **Audio Routing** — Select or type your **Anchor Application** (for example `Spotify.exe`). Keep **Trigger Source** set to `Any other active app (Automatic)` or choose a specific process.
2. **Attenuation Parameters** — Adjust **Ducked Volume**, **Trigger Threshold** (visualized directly as an amber marker on the **Trigger Signal** meter), **Hold Time**, and **Fade Duration**. Click or drag any slider, or hover and use the mousewheel / arrow keys for fine adjustments.
3. **Monitoring & System Tray** — Click **Start Monitoring** (or enable automatic startup under **Preferences**) and **Minimize to Tray** for silent background operation.

### Command-Line Interface (CLI)

List all processes currently holding active Windows audio sessions:

```powershell
python cli.py --list-apps
```

Run automatic sidechain ducking on `Spotify.exe` (attenuate to `20%`, `1.0 s` hold window, `250 ms` fade):

```powershell
python cli.py --anchor Spotify.exe --ducked-volume 20 --hold 1.0 --fade 0.25
```

Attenuate `Spotify.exe` only when `chrome.exe` crosses a `2.0%` peak threshold:

```powershell
python cli.py --anchor Spotify.exe --trigger chrome.exe --ducked-volume 15 --threshold 2.0
```

---

## Configuration

User preferences persist automatically to `config.json` (git-ignored so personal settings remain local). Copy [config.example.json](config.example.json) if you want to seed defaults manually:

```json
{
  "anchor_app": "Spotify.exe",
  "trigger_app": "",
  "ducked_volume": 20,
  "normal_volume": 100,
  "hold_time": 1.0,
  "fade_duration": 0.25,
  "audio_threshold": 0.015,
  "minimize_to_tray": true,
  "auto_start": true
}
```

---

## Project Layout

- [gui.py](gui.py) — Dark studio desktop interface, custom canvas controls, minimal `6px` scroller, and system tray integration.
- [engine.py](engine.py) — Multi-threaded WASAPI session scanner, peak meter sidechain detector, and smooth gain interpolator.
- [icons.py](icons.py) — Deterministic 4x-supersampled LANCZOS monochrome vector icon renderer and `.ico` / `.png` asset generator.
- [cli.py](cli.py) — Terminal interface with live state transition logging and session enumeration.
- [config.py](config.py) — Backward-compatible JSON configuration loader and saver.
- [single_instance.py](single_instance.py) — Localhost TCP single-instance lock and window wakeup IPC server.
- [run.bat](run.bat) / [run_silent.vbs](run_silent.vbs) — Windowless `pythonw` desktop launchers.
- [test_engine.py](test_engine.py) / [test_ui.py](test_ui.py) — Automated unit and headless UI verification suite.

---

## Verification

Run the automated unit and headless UI test suite:

```powershell
python -m unittest discover -s . -p "test_*.py"
```

Regenerate deterministic brand icon assets (`app_icon.ico` and `icon.png`):

```powershell
python icons.py
```
