"""Auto Audio Ducking Engine for Windows.

Monitors real-time WASAPI audio peak meters across Windows audio sessions.
When trigger sources (browsers, media players, communication apps, games) exceed
the configured signal threshold, the anchor application smoothly attenuates to
its ducked gain level and restores after a configurable hold window.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, List, Optional, Set

import comtypes
from pycaw.pycaw import AudioUtilities, IAudioMeterInformation, ISimpleAudioVolume

logger = logging.getLogger("AudioDucker")

IGNORED_SYSTEM_PROCESSES = frozenset({"textinputhost.exe", "audiodg.exe", "system"})


def get_session_process_name(session) -> Optional[str]:
    """Safely retrieves the executable name for an audio session, ignoring terminated processes."""
    try:
        proc = session.Process
        if proc:
            return proc.name()
    except Exception:
        pass
    return None


def get_active_audio_apps() -> List[str]:
    """Enumerates unique executable names of all active Windows audio sessions."""
    apps: Set[str] = set()
    comtypes.CoInitialize()
    try:
        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            name = get_session_process_name(session)
            if name and name.lower() not in IGNORED_SYSTEM_PROCESSES:
                apps.add(name)
    except Exception as exc:
        logger.warning("Failed to enumerate Windows audio sessions: %s", exc)
    finally:
        comtypes.CoUninitialize()
    return sorted(apps, key=lambda s: s.lower())


class AudioDucker:
    """Real-time WASAPI sidechain audio ducking controller."""

    def __init__(
        self,
        anchor_app: str = "Spotify.exe",
        trigger_app: Optional[str] = None,
        ducked_volume: float = 0.20,
        normal_volume: float = 1.0,
        hold_time: float = 1.0,
        fade_duration: float = 0.25,
        audio_threshold: float = 0.015,
        poll_interval: float = 0.03,
    ):
        self.anchor_app = anchor_app.strip()
        self.trigger_app = trigger_app.strip() if trigger_app and trigger_app.strip() else None
        self.normal_volume = max(0.1, min(1.0, normal_volume if normal_volume is not None else 1.0))
        self.ducked_volume = max(0.0, min(max(0.0, self.normal_volume - 0.05), ducked_volume))
        self.hold_time = max(0.1, hold_time)
        self.fade_duration = max(0.05, fade_duration)
        self.audio_threshold = max(0.001, min(0.5, audio_threshold))
        self.poll_interval = max(0.01, poll_interval)

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._force_refresh = True

        # Live runtime telemetry
        self.state = "IDLE"  # IDLE, NORMAL, DUCKING, DUCKED, HOLDING, RESTORING, STOPPED
        self.current_anchor_vol = self.normal_volume
        self.target_anchor_vol = self.normal_volume
        self.trigger_peak = 0.0
        self.anchor_peak = 0.0
        self.last_trigger_active_time = 0.0

        # Telemetry callback: fn(state: str, current_vol: float, trigger_peak: float, trigger_source: str)
        self.on_update: Optional[Callable[[str, float, float, str], None]] = None

    def set_anchor_app(self, new_anchor: str) -> None:
        """Switches the anchor process cleanly, restoring any previously attenuated anchor first."""
        cleaned = new_anchor.strip()
        if not cleaned or cleaned.lower() == self.anchor_app.lower():
            return
        if self._running:
            self._restore_anchor_immediately()
        self.anchor_app = cleaned
        self._force_refresh = True

    def set_trigger_app(self, new_trigger: Optional[str]) -> None:
        """Updates the trigger filter process (None or empty string selects automatic sidechain)."""
        cleaned = new_trigger.strip() if new_trigger and new_trigger.strip() else None
        if cleaned != self.trigger_app:
            self.trigger_app = cleaned
            self._force_refresh = True

    def invalidate_sessions(self) -> None:
        """Forces an immediate audio session re-scan on the next engine tick."""
        self._force_refresh = True

    def start(self) -> None:
        """Starts the background WASAPI monitoring and gain interpolation loop."""
        with self._lock:
            if self._running:
                return
            self._running = True
            self._force_refresh = True
            self._thread = threading.Thread(target=self._run_loop, name="AudioDuckerThread", daemon=True)
            self._thread.start()
            logger.info(
                "AudioDucker started: anchor='%s', trigger='%s'",
                self.anchor_app,
                self.trigger_app or "AUTOMATIC",
            )

    def stop(self) -> None:
        """Stops the engine thread and restores the anchor session to normal volume."""
        with self._lock:
            if not self._running:
                return
            self._running = False

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

        self._restore_anchor_immediately()
        self.state = "STOPPED"
        logger.info("AudioDucker stopped.")

    def is_running(self) -> bool:
        return self._running

    def _restore_anchor_immediately(self) -> None:
        """Restores all matching anchor audio sessions back to configured normal volume."""
        if not self.anchor_app:
            return
        comtypes.CoInitialize()
        try:
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                name = get_session_process_name(session)
                if name and name.lower() == self.anchor_app.lower():
                    try:
                        vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                        target = self.normal_volume if self.normal_volume is not None else 1.0
                        vol.SetMasterVolume(target, None)
                    except Exception:
                        pass
        except Exception as exc:
            logger.debug("Error restoring anchor volume: %s", exc)
        finally:
            comtypes.CoUninitialize()

    def _run_loop(self) -> None:
        """Main WASAPI audio polling and smooth gain interpolation loop."""
        comtypes.CoInitialize()
        try:
            last_session_refresh = 0.0
            cached_anchor_name = self.anchor_app.lower()
            cached_trigger_name = (self.trigger_app or "").lower()
            anchor_volumes: list[ISimpleAudioVolume] = []
            anchor_meters: list[IAudioMeterInformation] = []
            trigger_meters: list[tuple[str, IAudioMeterInformation]] = []
            last_applied_vol = -1.0

            while self._running:
                now = time.time()

                # Detect direct attribute mutations on anchor_app / trigger_app as well
                cur_anchor_lower = self.anchor_app.lower()
                cur_trigger_lower = (self.trigger_app or "").lower()
                if cur_anchor_lower != cached_anchor_name or cur_trigger_lower != cached_trigger_name:
                    cached_anchor_name = cur_anchor_lower
                    cached_trigger_name = cur_trigger_lower
                    self._force_refresh = True

                # Periodically refresh Windows audio sessions (every 1.2s or when invalidated)
                if self._force_refresh or (now - last_session_refresh > 1.2):
                    self._force_refresh = False
                    last_session_refresh = now
                    anchor_volumes.clear()
                    anchor_meters.clear()
                    trigger_meters.clear()
                    last_applied_vol = -1.0

                    try:
                        all_sessions = AudioUtilities.GetAllSessions()
                        for session in all_sessions:
                            proc_name = get_session_process_name(session)
                            if not proc_name:
                                continue
                            proc_lower = proc_name.lower()

                            if proc_lower == cur_anchor_lower:
                                try:
                                    vol_ctrl = session._ctl.QueryInterface(ISimpleAudioVolume)
                                    anchor_volumes.append(vol_ctrl)
                                except Exception:
                                    pass
                                try:
                                    a_meter = session._ctl.QueryInterface(IAudioMeterInformation)
                                    anchor_meters.append(a_meter)
                                except Exception:
                                    pass
                            else:
                                if proc_lower in IGNORED_SYSTEM_PROCESSES:
                                    continue

                                if cur_trigger_lower:
                                    is_trigger = proc_lower == cur_trigger_lower
                                else:
                                    is_trigger = True

                                if is_trigger:
                                    try:
                                        meter = session._ctl.QueryInterface(IAudioMeterInformation)
                                        trigger_meters.append((proc_name, meter))
                                    except Exception:
                                        pass
                    except Exception as exc:
                        logger.debug("Session enumeration error: %s", exc)

                # Sample anchor peak level if available
                max_anchor_peak = 0.0
                for a_meter in anchor_meters:
                    try:
                        a_peak = a_meter.GetPeakValue()
                        if a_peak > max_anchor_peak:
                            max_anchor_peak = a_peak
                    except Exception:
                        pass
                self.anchor_peak = max_anchor_peak

                # Sample sidechain trigger peak levels
                max_peak = 0.0
                active_trigger_app = ""
                for proc_name, meter in trigger_meters:
                    try:
                        peak = meter.GetPeakValue()
                        if peak > max_peak:
                            max_peak = peak
                        if peak >= self.audio_threshold and (not active_trigger_app or peak >= max_peak):
                            active_trigger_app = proc_name
                    except Exception:
                        pass

                self.trigger_peak = max_peak
                is_trigger_active = max_peak >= self.audio_threshold

                # Sidechain state machine
                target_norm = self.normal_volume if self.normal_volume is not None else 1.0

                if is_trigger_active:
                    self.last_trigger_active_time = now
                    self.target_anchor_vol = self.ducked_volume
                    if abs(self.current_anchor_vol - self.ducked_volume) < 0.02:
                        self.state = "DUCKED"
                    else:
                        self.state = "DUCKING"
                else:
                    elapsed_silence = now - self.last_trigger_active_time
                    if elapsed_silence < self.hold_time:
                        self.target_anchor_vol = self.ducked_volume
                        self.state = "HOLDING"
                    else:
                        self.target_anchor_vol = target_norm
                        if abs(self.current_anchor_vol - target_norm) < 0.02:
                            self.state = "NORMAL"
                        else:
                            self.state = "RESTORING"

                # Linear full-scale gain ramp over fade_duration
                fade_rate = (1.0 / max(0.05, self.fade_duration)) * self.poll_interval

                if self.current_anchor_vol < self.target_anchor_vol:
                    self.current_anchor_vol = min(self.target_anchor_vol, self.current_anchor_vol + fade_rate)
                elif self.current_anchor_vol > self.target_anchor_vol:
                    self.current_anchor_vol = max(self.target_anchor_vol, self.current_anchor_vol - fade_rate)

                # Apply master session gain only when delta exceeds 0.3%
                if anchor_volumes and abs(self.current_anchor_vol - last_applied_vol) > 0.003:
                    last_applied_vol = self.current_anchor_vol
                    for vol_ctrl in anchor_volumes:
                        try:
                            vol_ctrl.SetMasterVolume(self.current_anchor_vol, None)
                        except Exception:
                            pass

                if self.on_update:
                    try:
                        self.on_update(self.state, self.current_anchor_vol, self.trigger_peak, active_trigger_app)
                    except Exception:
                        pass

                time.sleep(self.poll_interval)
        finally:
            comtypes.CoUninitialize()
