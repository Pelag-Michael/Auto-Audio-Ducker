"""Headless UI, vector icon, custom control, and English/no-emoji compliance tests."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import tkinter as tk
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import DEFAULT_CONFIG, load_config, save_config
from gui import AUTO_TRIGGER_LABEL, AudioDuckerGUI, format_db, perceptual_meter_pos
from icons import (
    create_tray_icon,
    generate_brand_assets,
    render_brand_icon,
    render_slider_thumb,
    render_toggle_frame,
    render_ui_icon,
)

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

VIETNAMESE_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợ"
    r"ùúủũụưừứửữựỳýỷỹỵđ"
    r"ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢ"
    r"ÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ]"
)

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "]"
)


class TestIconsAndBrandAssets(unittest.TestCase):
    def test_ui_and_tray_icons_render_rgba(self):
        for name in (
            "anchor",
            "sliders",
            "meter",
            "preferences",
            "refresh",
            "play",
            "pause",
            "tray",
            "chevron_down",
            "check",
            "reset",
        ):
            img = render_ui_icon(name, size=18, color="#F3F5F8")
            self.assertEqual(img.mode, "RGBA")
            self.assertEqual(img.size, (18, 18))

        for state in ("monitoring", "ducking", "paused"):
            tray = create_tray_icon(state=state, size=64)
            self.assertEqual(tray.mode, "RGBA")
            self.assertEqual(tray.size, (64, 64))

        for sz in (16, 24, 32, 64, 256):
            brand = render_brand_icon(size=sz, state="monitoring")
            self.assertEqual(brand.size, (sz, sz))

        for st in ("normal", "hover", "active"):
            thumb = render_slider_thumb(state=st)
            self.assertEqual(thumb.size, (24, 24))

        for p in (0.0, 0.5, 1.0):
            sw = render_toggle_frame(progress=p, hovered=False)
            self.assertEqual(sw.size, (38, 20))

    def test_brand_asset_generation_in_temp_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ico_path, png_path = generate_brand_assets(output_dir=tmpdir)
            self.assertTrue(os.path.isfile(ico_path))
            self.assertTrue(os.path.isfile(png_path))
            self.assertGreater(os.path.getsize(ico_path), 1000)
            self.assertGreater(os.path.getsize(png_path), 1000)


class TestHeadlessStudioGUI(unittest.TestCase):
    def test_withdrawn_gui_controls_telemetry_and_scroller(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "test_config.json")
            seed_cfg = dict(DEFAULT_CONFIG)
            seed_cfg["auto_start"] = False
            seed_cfg["ducked_volume"] = 18
            seed_cfg["hold_time"] = 2.25
            seed_cfg["fade_duration"] = 0.40
            seed_cfg["audio_threshold"] = 0.020
            save_config(seed_cfg, cfg_path)

            root = tk.Tk()
            root.withdraw()
            app = None
            try:
                app = AudioDuckerGUI(
                    root,
                    config_path=cfg_path,
                    persist_config=True,
                    auto_start_override=False,
                )
                root.update_idletasks()

                self.assertEqual(root.title(), "Auto Audio Ducker")
                self.assertEqual(app.ducked_vol_slider.get_value(), 18)
                self.assertAlmostEqual(app.hold_slider.get_value(), 2.25)
                self.assertAlmostEqual(app.fade_slider.get_value(), 0.40)
                self.assertAlmostEqual(app.threshold_slider.get_value(), 0.020)

                # Test custom slider value updates & Normal > Ducked safety invariant
                app.ducked_vol_slider.set_value(25, notify=True, release=True)
                self.assertEqual(app.config["ducked_volume"], 25)
                self.assertIn("25%", app.ducked_vol_lbl.cget("text"))

                app.normal_vol_slider.set_value(20, notify=True, release=True)
                self.assertEqual(app.config["normal_volume"], 20)
                self.assertLess(app.config["ducked_volume"], 20)

                # Test threshold, hold, and fade sliders
                app.threshold_slider.set_value(0.035, notify=True, release=True)
                self.assertAlmostEqual(app.config["audio_threshold"], 0.035)
                app.hold_slider.set_value(3.50, notify=True, release=True)
                self.assertAlmostEqual(app.config["hold_time"], 3.50)
                app.fade_slider.set_value(0.55, notify=True, release=True)
                self.assertAlmostEqual(app.config["fade_duration"], 0.55)

                # Test animated toggle switches
                initial_auto = app.auto_start_switch.get()
                app.auto_start_switch.toggle()
                root.update_idletasks()
                self.assertEqual(app.auto_start_switch.get(), not initial_auto)
                self.assertEqual(app.config["auto_start"], not initial_auto)

                # Test ProcessSelector routing & withdrawn dropdown safety
                app.anchor_selector.set_value("foobar2000.exe", notify=True)
                self.assertEqual(app.config["anchor_app"], "foobar2000.exe")
                app.anchor_selector.open_dropdown()
                app.anchor_selector.close_dropdown()

                app.trigger_selector.set_value("chrome.exe", notify=True)
                self.assertEqual(app.config["trigger_app"], "chrome.exe")
                app.trigger_selector.set_value(AUTO_TRIGGER_LABEL, notify=True)
                self.assertEqual(app.config["trigger_app"], "")

                # Test live telemetry queue processing across all states
                for state, vol, peak, src, expected_badge in (
                    ("NORMAL", 1.0, 0.002, "", "MONITORING"),
                    ("DUCKING", 0.20, 0.18, "chrome.exe", "DUCKED"),
                    ("HOLDING", 0.20, 0.0, "", "HOLD"),
                    ("RESTORING", 0.65, 0.0, "", "RESTORING"),
                ):
                    app.msg_queue.put((state, vol, peak, src))
                    app._ui_loop()
                    if app._tick_job:
                        root.after_cancel(app._tick_job)
                        app._tick_job = None
                    self.assertEqual(app._visual_state, expected_badge)

                # Test custom 6px scroller behavior when window height is compact
                root.geometry("480x500")
                root.update_idletasks()
                app.scroll_container._redraw_scrollbar()

                # Verify persisted config in isolated temp file
                persisted = load_config(cfg_path)
                self.assertEqual(persisted["anchor_app"], "foobar2000.exe")
                self.assertAlmostEqual(persisted["hold_time"], 3.50)

                # Verify Defaults reset button restores envelope parameters
                app._reset_parameter_defaults()
                self.assertEqual(app.config["ducked_volume"], DEFAULT_CONFIG["ducked_volume"])
                self.assertEqual(app.config["normal_volume"], DEFAULT_CONFIG["normal_volume"])
            finally:
                if app is not None:
                    app.shutdown()
                root.destroy()

    def test_db_and_perceptual_helpers(self):
        self.assertEqual(format_db(0.0), "Muted")
        self.assertEqual(format_db(1.0), "0.0 dB")
        self.assertAlmostEqual(perceptual_meter_pos(0.25), 0.5)


class TestEnglishAndEmojiFreeCompliance(unittest.TestCase):
    def test_zero_vietnamese_and_zero_emojis_in_project_files(self):
        checked_files = [
            "gui.py",
            "engine.py",
            "cli.py",
            "config.py",
            "icons.py",
            "single_instance.py",
            "README.md",
            "AGENTS.md",
            "ARCHITECTURE.md",
            "CONTEXT.md",
            "run.bat",
            "run_silent.vbs",
            "config.example.json",
            "requirements.txt",
        ]
        for filename in checked_files:
            full_path = os.path.join(PROJECT_DIR, filename)
            self.assertTrue(os.path.isfile(full_path), f"Expected file missing: {filename}")
            with open(full_path, "r", encoding="utf-8") as f:
                content = f.read()

            vn_match = VIETNAMESE_DIACRITIC_RE.search(content)
            self.assertIsNone(
                vn_match,
                f"Found non-English Vietnamese text in {filename}: {vn_match.group(0) if vn_match else ''}",
            )

            emoji_match = EMOJI_RE.search(content)
            self.assertIsNone(
                emoji_match,
                f"Found prohibited emoji character in {filename}: {emoji_match.group(0) if emoji_match else ''}",
            )


if __name__ == "__main__":
    unittest.main()
