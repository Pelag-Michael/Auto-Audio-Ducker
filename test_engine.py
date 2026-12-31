"""Unit tests for Auto Audio Ducker engine, config, CLI, and single-instance IPC."""
from __future__ import annotations

import os
import socket
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cli import build_parser, format_db as cli_format_db
from config import DEFAULT_CONFIG, load_config, save_config
from engine import AudioDucker, get_active_audio_apps
from single_instance import SingleInstanceServer


class TestAudioDuckerEngine(unittest.TestCase):
    def test_get_active_audio_apps(self):
        apps = get_active_audio_apps()
        self.assertIsInstance(apps, list)

    def test_audio_ducker_initialization_and_clamping(self):
        ducker = AudioDucker(
            anchor_app="Spotify.exe",
            trigger_app=None,
            ducked_volume=0.25,
            normal_volume=1.0,
            hold_time=1.2,
            fade_duration=0.3,
            audio_threshold=0.02,
        )
        self.assertEqual(ducker.anchor_app, "Spotify.exe")
        self.assertIsNone(ducker.trigger_app)
        self.assertEqual(ducker.ducked_volume, 0.25)
        self.assertEqual(ducker.normal_volume, 1.0)
        self.assertEqual(ducker.hold_time, 1.2)
        self.assertEqual(ducker.fade_duration, 0.3)
        self.assertAlmostEqual(ducker.audio_threshold, 0.02)
        self.assertFalse(ducker.is_running())

        # Ducked volume must clamp strictly below normal_volume
        clamped = AudioDucker(anchor_app="Spotify.exe", normal_volume=0.50, ducked_volume=0.80)
        self.assertLess(clamped.ducked_volume, clamped.normal_volume)

    def test_audio_ducker_lifecycle_isolated(self):
        # Use a dummy non-existent executable name so running tests never alters a live user session
        ducker = AudioDucker(
            anchor_app="__nonexistent_test_anchor__.exe",
            trigger_app="__nonexistent_test_trigger__.exe",
            ducked_volume=0.2,
        )
        ducker.start()
        self.assertTrue(ducker.is_running())
        ducker.set_trigger_app(None)
        self.assertIsNone(ducker.trigger_app)
        ducker.set_anchor_app("__nonexistent_test_anchor_2__.exe")
        self.assertEqual(ducker.anchor_app, "__nonexistent_test_anchor_2__.exe")
        ducker.stop()
        self.assertFalse(ducker.is_running())


class TestConfigPersistence(unittest.TestCase):
    def test_default_fallback_and_round_trip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = os.path.join(tmpdir, "does_not_exist.json")
            cfg = load_config(missing_path)
            self.assertEqual(cfg, DEFAULT_CONFIG)

            custom_path = os.path.join(tmpdir, "custom_config.json")
            cfg["ducked_volume"] = 12
            cfg["hold_time"] = 2.75
            cfg["audio_threshold"] = 0.022
            save_config(cfg, custom_path)

            reloaded = load_config(custom_path)
            self.assertEqual(reloaded["ducked_volume"], 12)
            self.assertAlmostEqual(reloaded["hold_time"], 2.75)
            self.assertAlmostEqual(reloaded["audio_threshold"], 0.022)
            self.assertEqual(reloaded["anchor_app"], "Spotify.exe")


class TestCLI(unittest.TestCase):
    def test_cli_parser_and_db_formatting(self):
        parser = build_parser()
        args = parser.parse_args(
            ["--anchor", "foobar2000.exe", "--ducked-volume", "15", "--threshold", "2.5", "--hold", "1.5"]
        )
        self.assertEqual(args.anchor, "foobar2000.exe")
        self.assertEqual(args.ducked_volume, 15.0)
        self.assertEqual(args.threshold, 2.5)
        self.assertEqual(args.hold, 1.5)
        self.assertEqual(cli_format_db(0.0), "Muted")
        self.assertEqual(cli_format_db(1.0), "0.0 dB")
        self.assertIn("dB", cli_format_db(0.2))


class TestSingleInstance(unittest.TestCase):
    def test_single_instance_workflow_isolated_port(self):
        called = []
        # Use ephemeral/test port 52989 so we never collide with live port 52984
        server = SingleInstanceServer(on_show_callback=lambda: called.append(True), port=52989)
        self.assertTrue(server.start())
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
                client.connect(("127.0.0.1", 52989))
                client.sendall(b"SHOW\n")
            time.sleep(0.1)
            self.assertGreater(len(called), 0)
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
