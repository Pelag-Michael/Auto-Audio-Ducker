"""Command-Line Interface for Auto Audio Ducker.

Usage:
    python cli.py --anchor Spotify.exe --ducked-volume 20 --hold 1.0
    python cli.py --anchor Spotify.exe --trigger chrome.exe --threshold 2.0
    python cli.py --list-apps
"""
from __future__ import annotations

import argparse
import math
import time

from engine import AudioDucker, get_active_audio_apps


def format_db(ratio: float) -> str:
    """Formats a linear amplitude ratio (0.0 - 1.0) into decibels."""
    if ratio <= 0.0001:
        return "Muted"
    db = 20.0 * math.log10(ratio)
    if abs(db) < 0.05:
        return "0.0 dB"
    return f"{db:+.1f} dB"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Auto Audio Ducker — Real-time Windows WASAPI sidechain audio attenuation."
    )
    parser.add_argument(
        "--anchor",
        default="Spotify.exe",
        help="Target background audio process to attenuate (default: Spotify.exe)",
    )
    parser.add_argument(
        "--trigger",
        default=None,
        help="Specific trigger process to monitor (default: automatic across all other audio apps)",
    )
    parser.add_argument(
        "--normal-volume",
        type=float,
        default=100.0,
        help="Normal unattenuated anchor volume percentage (10 - 100, default: 100)",
    )
    parser.add_argument(
        "--ducked-volume",
        type=float,
        default=20.0,
        help="Attenuated anchor volume percentage while ducked (0 - 95, default: 20)",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=1.5,
        help="Trigger peak detection threshold percentage (0.1 - 50, default: 1.5)",
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=1.0,
        help="Hold delay in seconds before restoring anchor gain (default: 1.0)",
    )
    parser.add_argument(
        "--fade",
        type=float,
        default=0.25,
        help="Smooth gain transition duration in seconds (default: 0.25)",
    )
    parser.add_argument(
        "--list-apps",
        action="store_true",
        help="List all active Windows audio sessions and exit",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_apps:
        apps = get_active_audio_apps()
        print("\nActive Windows Audio Sessions")
        print("-" * 40)
        if not apps:
            print("  No active audio sessions detected.")
        else:
            for idx, app in enumerate(apps, 1):
                print(f"  {idx:2d}. {app}")
        print("-" * 40 + "\n")
        return

    normal_ratio = max(0.1, min(1.0, args.normal_volume / 100.0))
    ducked_ratio = max(0.0, min(max(0.0, normal_ratio - 0.05), args.ducked_volume / 100.0))
    threshold_ratio = max(0.001, min(0.5, args.threshold / 100.0))

    print("\n" + "-" * 62)
    print("  Auto Audio Ducker (CLI)")
    print("-" * 62)
    print(f"  Anchor process    : {args.anchor}")
    print(f"  Trigger source    : {args.trigger or 'Automatic (any other active audio app)'}")
    print(f"  Normal volume     : {int(round(normal_ratio * 100)):3d}%  ({format_db(normal_ratio)})")
    print(f"  Ducked volume     : {int(round(ducked_ratio * 100)):3d}%  ({format_db(ducked_ratio)})")
    print(f"  Trigger threshold : {threshold_ratio * 100:4.1f}% ({format_db(threshold_ratio)})")
    print(f"  Hold time         : {args.hold:.2f} s")
    print(f"  Fade duration     : {int(round(args.fade * 1000))} ms")
    print("-" * 62)
    print("  Monitoring active. Press Ctrl+C to stop and restore volume.\n")

    ducker = AudioDucker(
        anchor_app=args.anchor,
        trigger_app=args.trigger,
        ducked_volume=ducked_ratio,
        normal_volume=normal_ratio,
        hold_time=args.hold,
        fade_duration=args.fade,
        audio_threshold=threshold_ratio,
    )

    last_state = ""

    def on_telemetry(state: str, cur_vol: float, peak: float, trig_src: str) -> None:
        nonlocal last_state
        if state != last_state:
            last_state = state
            ts = time.strftime("%H:%M:%S")
            vol_pct = int(round(cur_vol * 100))
            if state in ("DUCKING", "DUCKED"):
                source = trig_src or "secondary audio session"
                msg = f"[{ts}] [DUCKED]    Anchor {vol_pct:3d}% | Active trigger: {source}"
            elif state == "HOLDING":
                msg = f"[{ts}] [HOLD]      Anchor {vol_pct:3d}% | Holding attenuation window"
            elif state == "RESTORING":
                msg = f"[{ts}] [RESTORING] Anchor {vol_pct:3d}% | Fading back to normal level"
            elif state == "NORMAL":
                msg = f"[{ts}] [MONITOR]   Anchor {vol_pct:3d}% | Standing by"
            else:
                msg = f"[{ts}] [{state:<9s}] Anchor {vol_pct:3d}%"
            print(msg)

    ducker.on_update = on_telemetry
    ducker.start()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping engine and restoring anchor volume...")
        ducker.stop()
        print("Anchor volume restored. Exited cleanly.")


if __name__ == "__main__":
    main()
