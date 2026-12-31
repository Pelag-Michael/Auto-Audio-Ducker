"""Persistent configuration manager for Auto Audio Ducker."""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    "anchor_app": "Spotify.exe",
    "trigger_app": "",  # Empty string means automatic detection across all other audio apps
    "ducked_volume": 20,  # Percentage (0 - 100)
    "normal_volume": 100,  # Percentage (0 - 100)
    "hold_time": 1.0,  # Seconds before restoring gain after silence
    "fade_duration": 0.25,  # Seconds for full-scale smooth gain transition
    "audio_threshold": 0.015,  # Linear peak amplitude threshold (0.001 - 1.0)
    "minimize_to_tray": True,
    "auto_start": True,
}


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    """Loads configuration from JSON on disk, falling back cleanly to defaults."""
    target_path = path or CONFIG_FILE
    if not os.path.exists(target_path):
        return dict(DEFAULT_CONFIG)
    try:
        with open(target_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                return dict(DEFAULT_CONFIG)
            cfg = dict(DEFAULT_CONFIG)
            cfg.update(data)
            return cfg
    except Exception:
        return dict(DEFAULT_CONFIG)


def save_config(cfg: Dict[str, Any], path: Optional[str] = None) -> None:
    """Persists configuration dictionary to JSON on disk."""
    target_path = path or CONFIG_FILE
    try:
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
            f.write("\n")
    except Exception:
        pass
