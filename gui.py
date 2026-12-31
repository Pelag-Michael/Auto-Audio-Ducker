"""Minimalist dark studio GUI for Auto Audio Ducker on Windows.

Features:
- Windows 10/11 Per-Monitor High-DPI scaling and Immersive Dark Titlebar.
- 100% vector monochrome iconography (zero emojis) via 4x supersampled LANCZOS rendering.
- Custom canvas controls: sleek 4px rounded sliders, 160ms cubic ease-out animated switches,
  smooth real-time dual signal meters with peak-hold & threshold markers, dark process
  selector popups, and a standardized minimal 6px dark canvas scroller.
- Live system tray integration with state-reactive tray icons and single-instance wakeup.
"""
from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox
from typing import Callable, List, Optional, Sequence, Tuple

import pystray

from config import DEFAULT_CONFIG, load_config, save_config
from engine import AudioDucker, get_active_audio_apps
from icons import TkIconCache, create_tray_icon
from single_instance import SingleInstanceServer, notify_existing_instance

# Studio Dark Surface Palette
BG_CANVAS = "#0B0D10"
BG_FOOTER = "#0E1116"
BG_CARD = "#12151B"
BG_INPUT = "#171B23"
BG_HOVER = "#1E2430"
BG_POPUP = "#151921"

BORDER_HAIRLINE = "#1E242E"
BORDER_ACTIVE = "#2F3A4C"
TRACK_BG = "#1E242E"
SCROLL_THUMB = "#28303E"
SCROLL_THUMB_ACTIVE = "#3E4A5E"

TEXT_PRIMARY = "#F3F5F8"
TEXT_SECONDARY = "#C2CAD6"
TEXT_MUTED = "#8A94A6"
TEXT_DIM = "#596375"

ACCENT_EMERALD = "#10B981"
ACCENT_EMERALD_HOVER = "#0EA572"
ACCENT_EMERALD_BG = "#0E231D"
ACCENT_EMERALD_BORDER = "#164032"

ACCENT_AMBER = "#F59E0B"
ACCENT_AMBER_BG = "#271E0E"
ACCENT_AMBER_BORDER = "#4D3712"

ACCENT_CYAN = "#06B6D4"
ACCENT_CYAN_BG = "#0D2229"
ACCENT_CYAN_BORDER = "#164250"

STATE_PAUSED_BG = "#171B23"
STATE_PAUSED_BORDER = "#242B37"

AUTO_TRIGGER_LABEL = "Any other active app (Automatic)"


def enable_high_dpi() -> None:
    """Enables Windows Per-Monitor V2 DPI awareness for crisp fonts and 1px hairlines."""
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def apply_dark_titlebar(window: tk.Misc) -> None:
    """Applies Windows 10/11 Immersive Dark Mode and obsidian caption tint to a Tk window."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()

        dark_val = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (fallback 19 on early Win10 1903-2004)
        res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
        )
        if res != 0:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 19, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
            )

        # Windows 11 DWMWA_CAPTION_COLOR (35) & DWMWA_TEXT_COLOR (36) in COLORREF 0x00BBGGRR
        caption_color = ctypes.c_int(0x00100D0B)  # #0B0D10
        text_color = ctypes.c_int(0x00F8F5F3)     # #F3F5F8
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 35, ctypes.byref(caption_color), ctypes.sizeof(caption_color)
        )
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 36, ctypes.byref(text_color), ctypes.sizeof(text_color)
        )
    except Exception:
        pass


def prefers_reduced_motion() -> bool:
    """Checks Windows SPI_GETCLIENTAREAANIMATION accessibility preference."""
    if sys.platform != "win32":
        return False
    try:
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        if ok:
            return not bool(enabled.value)
    except Exception:
        pass
    return False


def setup_exception_logging() -> None:
    """Captures unhandled exceptions, writes error.log, and displays an English alert."""
    import traceback

    def handle_exception(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "error.log")
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Uncaught Exception:\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
        except Exception:
            pass
        try:
            messagebox.showerror(
                "Auto Audio Ducker Error",
                f"An unexpected error occurred:\n{exc_value}\n\nDetails were saved to:\n{log_path}",
            )
        except Exception:
            pass

    sys.excepthook = handle_exception


def hide_console() -> None:
    """Hides the attached Windows console window if one exists."""
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def show_console() -> None:
    """Shows the attached Windows console window if one exists."""
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 5)
    except Exception:
        pass


def format_db(ratio: float) -> str:
    """Formats a linear amplitude ratio (0.0 - 1.0) into a fixed-style decibel string."""
    if ratio <= 0.0001:
        return "Muted"
    db = 20.0 * math.log10(ratio)
    if abs(db) < 0.05:
        return "0.0 dB"
    return f"{db:+5.1f} dB"


def perceptual_meter_pos(linear_peak: float) -> float:
    """Maps linear WASAPI peak [0..1] onto a perceptual sqrt studio scale [0..1]."""
    return min(1.0, math.sqrt(max(0.0, linear_peak)))


class MinimalScrollContainer(tk.Frame):
    """Scrollable dark viewport paired with a standardized minimal 6px canvas scrollbar."""

    def __init__(self, parent: tk.Widget, bg: str = BG_CANVAS):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0)
        self._bg = bg
        self._thumb_hovered = False
        self._dragging = False
        self._drag_offset_y = 0.0
        self._view_first = 0.0
        self._view_last = 1.0

        self.canvas = tk.Canvas(self, bg=bg, bd=0, highlightthickness=0, yscrollincrement=1)
        self.scrollbar = tk.Canvas(self, width=6, bg=bg, bd=0, highlightthickness=0)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(2, 4), pady=8)

        self.content = tk.Frame(self.canvas, bg=bg, bd=0, highlightthickness=0)
        self._window_id = self.canvas.create_window((0, 0), window=self.content, anchor="nw")

        self.canvas.configure(yscrollcommand=self._on_canvas_yscroll)
        self.content.bind("<Configure>", self._on_content_configure)
        self.canvas.bind("<Configure>", self._on_viewport_configure)

        self.scrollbar.bind("<Enter>", self._on_sb_enter)
        self.scrollbar.bind("<Leave>", self._on_sb_leave)
        self.scrollbar.bind("<Button-1>", self._on_sb_press)
        self.scrollbar.bind("<B1-Motion>", self._on_sb_drag)
        self.scrollbar.bind("<ButtonRelease-1>", self._on_sb_release)
        self.scrollbar.bind("<Configure>", lambda _e: self._redraw_scrollbar())

    def _on_content_configure(self, _event=None) -> None:
        bbox = self.canvas.bbox("all")
        if bbox:
            self.canvas.configure(scrollregion=bbox)
        self._sync_fraction()

    def _on_viewport_configure(self, event) -> None:
        self.canvas.itemconfigure(self._window_id, width=event.width)
        self._sync_fraction()

    def _sync_fraction(self) -> None:
        first, last = self.canvas.yview()
        self._view_first, self._view_last = first, last
        if first <= 0.0 and last >= 0.999:
            self.canvas.yview_moveto(0.0)
        self._redraw_scrollbar()

    def _on_canvas_yscroll(self, first_str: str, last_str: str) -> None:
        self._view_first = float(first_str)
        self._view_last = float(last_str)
        self._redraw_scrollbar()

    def is_scrollable(self) -> bool:
        return (self._view_last - self._view_first) < 0.998

    def scroll_pixels(self, delta_px: int) -> None:
        if not self.is_scrollable():
            return
        self.canvas.yview_scroll(delta_px, "units")

    def _redraw_scrollbar(self) -> None:
        self.scrollbar.delete("all")
        if not self.is_scrollable():
            return
        h = max(1, self.scrollbar.winfo_height())
        pad = 3
        usable = max(12, h - pad * 2)
        thumb_top = pad + self._view_first * usable
        thumb_bot = pad + self._view_last * usable
        if thumb_bot - thumb_top < 24:
            thumb_bot = min(h - pad, thumb_top + 24)
            thumb_top = max(pad, thumb_bot - 24)

        color = SCROLL_THUMB_ACTIVE if (self._thumb_hovered or self._dragging) else SCROLL_THUMB
        self.scrollbar.create_line(
            3,
            thumb_top,
            3,
            thumb_bot,
            fill=color,
            width=4,
            capstyle=tk.ROUND,
        )

    def _on_sb_enter(self, _event=None) -> None:
        self._thumb_hovered = True
        self._redraw_scrollbar()

    def _on_sb_leave(self, _event=None) -> None:
        self._thumb_hovered = False
        self._redraw_scrollbar()

    def _on_sb_press(self, event) -> None:
        if not self.is_scrollable():
            return
        h = max(1, self.scrollbar.winfo_height())
        pad = 3
        usable = max(12, h - pad * 2)
        thumb_top = pad + self._view_first * usable
        thumb_bot = max(thumb_top + 24, pad + self._view_last * usable)

        if thumb_top <= event.y <= thumb_bot:
            self._dragging = True
            self._drag_offset_y = event.y - thumb_top
        else:
            span = self._view_last - self._view_first
            target_first = max(0.0, min(1.0 - span, (event.y - pad) / usable - span / 2.0))
            self.canvas.yview_moveto(target_first)
            self._dragging = True
            self._drag_offset_y = (span * usable) / 2.0
        self._redraw_scrollbar()

    def _on_sb_drag(self, event) -> None:
        if not self._dragging or not self.is_scrollable():
            return
        h = max(1, self.scrollbar.winfo_height())
        pad = 3
        usable = max(12, h - pad * 2)
        span = self._view_last - self._view_first
        new_top = event.y - self._drag_offset_y - pad
        fraction = max(0.0, min(1.0 - span, new_top / usable))
        self.canvas.yview_moveto(fraction)

    def _on_sb_release(self, _event=None) -> None:
        self._dragging = False
        self._redraw_scrollbar()


class MinimalSlider(tk.Canvas):
    """Custom sleek 4px rounded-track canvas slider with anti-aliased 14px halo thumb."""

    PAD_X = 12

    def __init__(
        self,
        parent: tk.Widget,
        icons: TkIconCache,
        min_val: float,
        max_val: float,
        value: float,
        step: float = 1.0,
        wheel_step: Optional[float] = None,
        accent: str = ACCENT_EMERALD,
        bg: str = BG_CARD,
        on_change: Optional[Callable[[float], None]] = None,
        on_release: Optional[Callable[[float], None]] = None,
    ):
        super().__init__(
            parent,
            height=24,
            bg=bg,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            takefocus=1,
        )
        self.icons = icons
        self.min_val = float(min_val)
        self.max_val = float(max_val)
        self.step = float(step)
        self.wheel_step = float(wheel_step if wheel_step is not None else step)
        self.accent = accent
        self.on_change = on_change
        self.on_release = on_release

        self._value = self._snap(value)
        self._hovered = False
        self._dragging = False
        self._focused = False

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<Left>", lambda _e: self._step_by(-self.wheel_step))
        self.bind("<Right>", lambda _e: self._step_by(self.wheel_step))
        self.bind("<Home>", lambda _e: self.set_value(self.min_val, notify=True, release=True))
        self.bind("<End>", lambda _e: self.set_value(self.max_val, notify=True, release=True))

    def _snap(self, raw: float) -> float:
        clamped = max(self.min_val, min(self.max_val, float(raw)))
        if self.step > 0:
            steps = round((clamped - self.min_val) / self.step)
            snapped = self.min_val + steps * self.step
            return max(self.min_val, min(self.max_val, round(snapped, 6)))
        return clamped

    def get_value(self) -> float:
        return self._value

    def set_value(self, new_val: float, notify: bool = False, release: bool = False) -> None:
        snapped = self._snap(new_val)
        changed = abs(snapped - self._value) > 1e-7
        self._value = snapped
        self._redraw()
        if notify and changed and self.on_change:
            self.on_change(self._value)
        if release and self.on_release:
            self.on_release(self._value)

    def _x_to_val(self, x: float) -> float:
        w = max(self.PAD_X * 2 + 10, self.winfo_width())
        span_px = max(1.0, w - self.PAD_X * 2)
        ratio = max(0.0, min(1.0, (x - self.PAD_X) / span_px))
        return self.min_val + ratio * (self.max_val - self.min_val)

    def _redraw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        if w <= 4:
            w = 320
        h = self.winfo_height()
        if h <= 4:
            h = 24
        cy = h / 2.0
        x0 = self.PAD_X
        x1 = max(x0 + 8, w - self.PAD_X)

        denom = max(1e-9, self.max_val - self.min_val)
        ratio = max(0.0, min(1.0, (self._value - self.min_val) / denom))
        tx = x0 + ratio * (x1 - x0)

        # Base 4px rounded track
        self.create_line(x0, cy, x1, cy, fill=TRACK_BG, width=4, capstyle=tk.ROUND)

        # Active accent fill
        if tx > x0 + 0.5:
            self.create_line(x0, cy, tx, cy, fill=self.accent, width=4, capstyle=tk.ROUND)

        # Anti-aliased supersampled thumb sprite
        if self._dragging or self._focused:
            thumb_state = "active"
        elif self._hovered:
            thumb_state = "hover"
        else:
            thumb_state = "normal"
        sprite = self.icons.slider_thumb(state=thumb_state, accent=self.accent)
        self.create_image(tx, cy, image=sprite)

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self._redraw()

    def _on_focus_in(self, _event=None) -> None:
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event=None) -> None:
        self._focused = False
        self._redraw()

    def _on_press(self, event) -> None:
        self.focus_set()
        self._dragging = True
        self.set_value(self._x_to_val(event.x), notify=True)

    def _on_drag(self, event) -> None:
        if not self._dragging:
            return
        self.set_value(self._x_to_val(event.x), notify=True)

    def _on_release(self, _event=None) -> None:
        was_dragging = self._dragging
        self._dragging = False
        self._redraw()
        if was_dragging and self.on_release:
            self.on_release(self._value)

    def _step_by(self, delta: float) -> None:
        self.set_value(self._value + delta, notify=True, release=True)

    def _on_mousewheel(self, event) -> str:
        direction = 1 if event.delta > 0 else -1
        self._step_by(direction * self.wheel_step)
        return "break"


class AnimatedToggleSwitch(tk.Canvas):
    """Custom 160ms cubic ease-out animated pill switch with reduced-motion support."""

    DURATION_MS = 160

    def __init__(
        self,
        parent: tk.Widget,
        icons: TkIconCache,
        value: bool = True,
        bg: str = BG_CARD,
        accent: str = ACCENT_EMERALD,
        on_toggle: Optional[Callable[[bool], None]] = None,
    ):
        super().__init__(
            parent,
            width=38,
            height=20,
            bg=bg,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            takefocus=1,
        )
        self.icons = icons
        self.accent = accent
        self.on_toggle = on_toggle

        self._value = bool(value)
        self._progress = 1.0 if self._value else 0.0
        self._hovered = False
        self._anim_job: Optional[str] = None
        self._anim_start_t = 0.0
        self._anim_from = self._progress
        self._anim_to = self._progress

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self.toggle)
        self.bind("<space>", self.toggle)
        self.bind("<Return>", self.toggle)
        self.bind("<Destroy>", self._on_destroy)
        self._redraw()

    def get(self) -> bool:
        return self._value

    def set(self, value: bool, animate: bool = True, notify: bool = False) -> None:
        target_bool = bool(value)
        changed = target_bool != self._value
        self._value = target_bool
        target_p = 1.0 if self._value else 0.0

        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None

        if not animate or prefers_reduced_motion():
            self._progress = target_p
            self._redraw()
        else:
            self._anim_from = self._progress
            self._anim_to = target_p
            self._anim_start_t = time.perf_counter()
            self._step_animation()

        if notify and changed and self.on_toggle:
            self.on_toggle(self._value)

    def toggle(self, _event=None) -> None:
        self.set(not self._value, animate=True, notify=True)

    def _step_animation(self) -> None:
        elapsed_ms = (time.perf_counter() - self._anim_start_t) * 1000.0
        t = min(1.0, max(0.0, elapsed_ms / self.DURATION_MS))
        # Cubic ease-out: 1 - (1 - t)^3
        eased = 1.0 - (1.0 - t) ** 3
        self._progress = self._anim_from + (self._anim_to - self._anim_from) * eased
        self._redraw()
        if t < 1.0:
            self._anim_job = self.after(16, self._step_animation)
        else:
            self._progress = self._anim_to
            self._anim_job = None
            self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        sprite = self.icons.toggle(
            progress=self._progress,
            hovered=self._hovered,
            width=38,
            height=20,
            accent=self.accent,
        )
        self.create_image(19, 10, image=sprite)

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self._redraw()

    def _on_destroy(self, _event=None) -> None:
        if self._anim_job:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None


class SignalMeterBar(tk.Canvas):
    """Smooth real-time peak/gain meter bar with peak-hold and reference markers."""

    def __init__(
        self,
        parent: tk.Widget,
        bg: str = BG_CARD,
        bar_color: str = ACCENT_EMERALD,
        show_peak_hold: bool = False,
    ):
        super().__init__(parent, height=12, bg=bg, bd=0, highlightthickness=0)
        self.bar_color = bar_color
        self.show_peak_hold = show_peak_hold

        self._target = 0.0
        self._display = 0.0
        self._peak_hold = 0.0
        self._peak_hold_ts = 0.0
        self._threshold_marker: Optional[float] = None
        self._secondary_marker: Optional[float] = None

        self.bind("<Configure>", lambda _e: self._redraw())

    def set_markers(
        self,
        threshold: Optional[float] = None,
        secondary: Optional[float] = None,
    ) -> None:
        self._threshold_marker = threshold
        self._secondary_marker = secondary
        self._redraw()

    def set_target(self, level: float, color: Optional[str] = None, immediate: bool = False) -> None:
        clamped = max(0.0, min(1.0, float(level)))
        self._target = clamped
        if color:
            self.bar_color = color
        if immediate or prefers_reduced_motion():
            self._display = clamped
            self._peak_hold = clamped
            self._redraw()

    def tick(self) -> None:
        """Advances exponential attack/decay and peak-hold interpolation by one UI frame."""
        now = time.perf_counter()
        prev_display = self._display
        prev_peak = self._peak_hold

        if self._target >= self._display:
            self._display += (self._target - self._display) * 0.62
        else:
            self._display += (self._target - self._display) * 0.24

        if abs(self._display - self._target) < 0.002:
            self._display = self._target

        if self.show_peak_hold:
            if self._display >= self._peak_hold:
                self._peak_hold = self._display
                self._peak_hold_ts = now
            elif now - self._peak_hold_ts > 0.45:
                self._peak_hold = max(self._display, self._peak_hold * 0.90)
                if self._peak_hold < 0.005:
                    self._peak_hold = 0.0

        if abs(self._display - prev_display) > 0.0015 or abs(self._peak_hold - prev_peak) > 0.0015:
            self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        if w <= 4:
            w = 300
        h = self.winfo_height()
        if h <= 2:
            h = 12
        cy = h / 2.0
        pad = 3
        x0 = pad
        x1 = max(x0 + 8, w - pad)
        span = x1 - x0

        # Recessed meter trough
        self.create_line(x0, cy, x1, cy, fill=TRACK_BG, width=6, capstyle=tk.ROUND)

        # Active smoothed signal bar
        if self._display > 0.004:
            bx = x0 + self._display * span
            self.create_line(x0, cy, max(x0 + 1, bx), cy, fill=self.bar_color, width=6, capstyle=tk.ROUND)

        # Secondary subtle reference tick (e.g., ducked floor on anchor meter)
        if self._secondary_marker is not None and 0.0 < self._secondary_marker < 1.0:
            sx = x0 + self._secondary_marker * span
            self.create_line(sx, 1, sx, h - 1, fill="#475266", width=1)

        # Threshold hairline marker (e.g., sidechain trigger threshold)
        if self._threshold_marker is not None and 0.0 < self._threshold_marker < 1.0:
            mx = x0 + self._threshold_marker * span
            self.create_line(mx, 0, mx, h, fill=ACCENT_AMBER, width=2)

        # Peak-hold bright indicator tick
        if self.show_peak_hold and self._peak_hold > 0.015:
            px = min(x1, max(x0 + 2, x0 + self._peak_hold * span))
            self.create_line(px, 2, px, h - 2, fill=TEXT_PRIMARY, width=2)


class ProcessSelector(tk.Frame):
    """Custom dark process selector combining an editable entry with a scrollable dark popup."""

    def __init__(
        self,
        parent: tk.Widget,
        icons: TkIconCache,
        font_ui: Tuple,
        initial_value: str = "",
        options: Sequence[str] = (),
        on_select: Optional[Callable[[str], None]] = None,
    ):
        super().__init__(
            parent,
            bg=BG_INPUT,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_HAIRLINE,
            highlightcolor=BORDER_ACTIVE,
        )
        self.icons = icons
        self.font_ui = font_ui
        self.on_select = on_select
        self._choices: List[str] = list(options)
        self._popup: Optional[tk.Toplevel] = None

        self.var = tk.StringVar(value=initial_value)

        self.entry = tk.Entry(
            self,
            textvariable=self.var,
            font=font_ui,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=ACCENT_EMERALD,
            selectbackground="#233831",
            selectforeground=TEXT_PRIMARY,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 4), pady=6)

        self.drop_btn = tk.Label(
            self,
            image=self.icons.ui("chevron_down", size=14, color=TEXT_MUTED),
            bg=BG_INPUT,
            padx=8,
            cursor="hand2",
        )
        self.drop_btn.pack(side=tk.RIGHT, fill=tk.Y)

        self.entry.bind("<FocusIn>", lambda _e: self.configure(highlightbackground=BORDER_ACTIVE))
        self.entry.bind("<FocusOut>", self._on_entry_commit)
        self.entry.bind("<Return>", self._on_entry_commit)
        self.entry.bind("<Down>", lambda _e: self.open_dropdown())

        self.drop_btn.bind("<Enter>", self._on_btn_enter)
        self.drop_btn.bind("<Leave>", self._on_btn_leave)
        self.drop_btn.bind("<Button-1>", self._toggle_dropdown)

    def get_value(self) -> str:
        return self.var.get().strip()

    def set_value(self, value: str, notify: bool = False) -> None:
        self.var.set(value)
        if notify and self.on_select:
            self.on_select(value.strip())

    def set_options(self, options: Sequence[str]) -> None:
        seen = set()
        deduped: List[str] = []
        for opt in options:
            key = opt.lower()
            if opt and key not in seen:
                seen.add(key)
                deduped.append(opt)
        self._choices = deduped

    def get_options(self) -> List[str]:
        return list(self._choices)

    def _on_btn_enter(self, _event=None) -> None:
        self.drop_btn.configure(
            bg=BG_HOVER,
            image=self.icons.ui("chevron_down", size=14, color=TEXT_PRIMARY),
        )

    def _on_btn_leave(self, _event=None) -> None:
        self.drop_btn.configure(
            bg=BG_INPUT,
            image=self.icons.ui("chevron_down", size=14, color=TEXT_MUTED),
        )

    def _on_entry_commit(self, _event=None) -> None:
        self.configure(highlightbackground=BORDER_HAIRLINE)
        if self.on_select:
            self.on_select(self.get_value())

    def _toggle_dropdown(self, _event=None) -> None:
        if self._popup and self._popup.winfo_exists():
            self.close_dropdown()
        else:
            self.open_dropdown()

    def close_dropdown(self, _event=None) -> None:
        if self._popup:
            try:
                if self._popup.winfo_exists():
                    self._popup.destroy()
            except Exception:
                pass
            self._popup = None

    def open_dropdown(self) -> None:
        self.close_dropdown()
        if not self._choices:
            return

        self.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 3
        w = max(220, self.winfo_width())
        row_h = 30
        visible_rows = min(7, len(self._choices))
        popup_h = visible_rows * row_h + 6

        popup = tk.Toplevel(self)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg=BORDER_ACTIVE)
        popup.attributes("-topmost", True)
        self._popup = popup

        shell = tk.Frame(popup, bg=BG_POPUP, bd=0, highlightthickness=0)
        shell.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        if len(self._choices) > 7:
            scroll = MinimalScrollContainer(shell, bg=BG_POPUP)
            scroll.pack(fill=tk.BOTH, expand=True)
            list_parent = scroll.content
            popup.bind("<MouseWheel>", lambda e: scroll.scroll_pixels(-28 if e.delta > 0 else 28))
        else:
            list_parent = shell

        current_lower = self.get_value().lower()
        check_icon = self.icons.ui("check", size=13, color=ACCENT_EMERALD)

        for opt in self._choices:
            is_selected = opt.lower() == current_lower
            row_bg = "#1A222E" if is_selected else BG_POPUP
            row = tk.Frame(list_parent, bg=row_bg, height=row_h, cursor="hand2")
            row.pack(fill=tk.X, padx=2, pady=1)
            row.pack_propagate(False)

            icon_lbl = tk.Label(
                row,
                image=check_icon if is_selected else "",
                width=18 if is_selected else 2,
                bg=row_bg,
            )
            icon_lbl.pack(side=tk.LEFT, padx=(8, 4))

            txt_lbl = tk.Label(
                row,
                text=opt,
                font=self.font_ui,
                fg=TEXT_PRIMARY if is_selected else TEXT_SECONDARY,
                bg=row_bg,
                anchor="w",
            )
            txt_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

            def _bind_row(r=row, il=icon_lbl, tl=txt_lbl, val=opt, sel=is_selected):
                base_bg = "#1A222E" if sel else BG_POPUP

                def _enter(_e):
                    for wdg in (r, il, tl):
                        wdg.configure(bg=BG_HOVER)
                    tl.configure(fg=TEXT_PRIMARY)

                def _leave(_e):
                    for wdg in (r, il, tl):
                        wdg.configure(bg=base_bg)
                    tl.configure(fg=TEXT_PRIMARY if sel else TEXT_SECONDARY)

                def _pick(_e):
                    self.set_value(val, notify=True)
                    self.close_dropdown()

                for wdg in (r, il, tl):
                    wdg.bind("<Enter>", _enter)
                    wdg.bind("<Leave>", _leave)
                    wdg.bind("<Button-1>", _pick)

            _bind_row()

        popup.geometry(f"{w}x{popup_h}+{x}+{y}")
        popup.bind("<Escape>", self.close_dropdown)
        popup.bind("<FocusOut>", self._on_popup_focus_out)

        # Only map on screen if main root window is mapped (keeps withdrawn headless unit tests invisible)
        top_root = self.winfo_toplevel()
        if top_root.state() != "withdrawn":
            popup.deiconify()
            popup.focus_force()

    def _on_popup_focus_out(self, _event=None) -> None:
        if not self._popup or not self._popup.winfo_exists():
            return
        focused = self._popup.focus_get()
        if focused is None or not str(focused).startswith(str(self._popup)):
            self.after(60, self.close_dropdown)


class StudioIconButton(tk.Frame):
    """Crisp flat studio button pairing a 16px vector icon with an English action label."""

    def __init__(
        self,
        parent: tk.Widget,
        icons: TkIconCache,
        text: str,
        icon_name: str,
        font_spec: Tuple,
        command: Callable[[], None],
        bg: str = BG_INPUT,
        hover_bg: str = BG_HOVER,
        fg: str = TEXT_PRIMARY,
        icon_color: Optional[str] = None,
        border_color: str = BORDER_HAIRLINE,
        padx: int = 12,
        pady: int = 7,
    ):
        super().__init__(
            parent,
            bg=bg,
            bd=0,
            highlightthickness=1,
            highlightbackground=border_color,
            cursor="hand2",
            takefocus=1,
        )
        self.icons = icons
        self.command = command
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._icon_name = icon_name
        self._icon_color = icon_color or fg
        self._border = border_color
        self._hovered = False

        inner = tk.Frame(self, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        inner.pack(expand=True, padx=padx, pady=pady)
        self._inner = inner

        self._icon_lbl = tk.Label(
            inner,
            image=self.icons.ui(self._icon_name, size=15, color=self._icon_color),
            bg=bg,
            cursor="hand2",
        )
        self._icon_lbl.pack(side=tk.LEFT, padx=(0, 7))

        self._text_lbl = tk.Label(
            inner,
            text=text,
            font=font_spec,
            fg=fg,
            bg=bg,
            cursor="hand2",
        )
        self._text_lbl.pack(side=tk.LEFT)

        for widget in (self, inner, self._icon_lbl, self._text_lbl):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<Button-1>", self._on_click)

        self.bind("<Return>", self._on_click)
        self.bind("<space>", self._on_click)

    def configure_appearance(
        self,
        text: str,
        icon_name: str,
        bg: str,
        hover_bg: str,
        fg: str,
        icon_color: Optional[str] = None,
        border_color: str = BORDER_HAIRLINE,
    ) -> None:
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._icon_name = icon_name
        self._icon_color = icon_color or fg
        self._border = border_color

        cur_bg = self._hover_bg if self._hovered else self._bg
        self.configure(bg=cur_bg, highlightbackground=border_color)
        self._inner.configure(bg=cur_bg)
        self._icon_lbl.configure(
            bg=cur_bg,
            image=self.icons.ui(self._icon_name, size=15, color=self._icon_color),
        )
        self._text_lbl.configure(text=text, fg=fg, bg=cur_bg)

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        for w in (self, self._inner, self._icon_lbl, self._text_lbl):
            w.configure(bg=self._hover_bg)

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        for w in (self, self._inner, self._icon_lbl, self._text_lbl):
            w.configure(bg=self._bg)

    def _on_click(self, _event=None) -> None:
        if self.command:
            self.command()


class AudioDuckerGUI:
    """Main dark studio controller window for Auto Audio Ducker."""

    def __init__(
        self,
        root: tk.Tk,
        config_path: Optional[str] = None,
        persist_config: bool = True,
        auto_start_override: Optional[bool] = None,
    ):
        self.root = root
        self.config_path = config_path
        self.persist_config = persist_config
        self._destroyed = False
        self._save_job: Optional[str] = None
        self._tick_job: Optional[str] = None

        self.root.title("Auto Audio Ducker")
        self.root.geometry("520x740")
        self.root.minsize(460, 500)
        self.root.configure(bg=BG_CANVAS)

        apply_dark_titlebar(self.root)

        ico_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_icon.ico")
        if os.path.exists(ico_path):
            try:
                self.root.iconbitmap(ico_path)
            except Exception:
                pass

        self.icons = TkIconCache(master=self.root)
        self._resolve_fonts()

        self.config = load_config(self.config_path)
        self.ducker: Optional[AudioDucker] = None
        self.ipc_server: Optional[SingleInstanceServer] = None
        self.msg_queue: queue.Queue = queue.Queue()

        self.tray_icon: Optional[pystray.Icon] = None
        self._tray_visual_state = "paused"
        self.is_minimized_to_tray = False

        self._live_trigger_peak = 0.0
        self._last_peak_time = 0.0
        self._visual_state = "PAUSED"

        self._build_ui()
        self._refresh_apps_list()
        self._sync_meter_markers()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close_window)
        self.root.bind("<Configure>", self._on_window_configure, add="+")
        self.root.bind_all("<MouseWheel>", self._on_global_mousewheel, add="+")

        self._tick_job = self.root.after(33, self._ui_loop)

        should_auto_start = (
            self.config.get("auto_start", True)
            if auto_start_override is None
            else bool(auto_start_override)
        )
        if should_auto_start:
            self.root.after(120, self._start_ducker)

    def _resolve_fonts(self) -> None:
        try:
            families = set(tkfont.families(self.root))
        except Exception:
            families = set()

        ui_family = "Segoe UI Variable Text" if "Segoe UI Variable Text" in families else "Segoe UI"
        display_family = (
            "Segoe UI Variable Display" if "Segoe UI Variable Display" in families else ui_family
        )
        if "Cascadia Mono" in families:
            mono_family = "Cascadia Mono"
        elif "Consolas" in families:
            mono_family = "Consolas"
        else:
            mono_family = "Courier New"

        self.font_title = (display_family, 14, "bold")
        self.font_subtitle = (ui_family, 9)
        self.font_card_title = (display_family, 10, "bold")
        self.font_label = (ui_family, 9)
        self.font_label_med = (ui_family, 9, "bold")
        self.font_hint = (ui_family, 8)
        self.font_btn = (ui_family, 9, "bold")
        self.font_mono = (mono_family, 9)
        self.font_badge = (mono_family, 8, "bold")

    def _make_card(
        self,
        parent: tk.Widget,
        title: str,
        icon_name: str,
        right_builder: Optional[Callable[[tk.Frame], None]] = None,
    ) -> tk.Frame:
        card = tk.Frame(
            parent,
            bg=BG_CARD,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_HAIRLINE,
            padx=15,
            pady=13,
        )
        card.pack(fill=tk.X, pady=(0, 10))

        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill=tk.X, pady=(0, 10))

        icon_lbl = tk.Label(
            hdr,
            image=self.icons.ui(icon_name, size=16, color=TEXT_SECONDARY),
            bg=BG_CARD,
        )
        icon_lbl.pack(side=tk.LEFT, padx=(0, 8))

        title_lbl = tk.Label(
            hdr,
            text=title,
            font=self.font_card_title,
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
        )
        title_lbl.pack(side=tk.LEFT)

        if right_builder:
            right_builder(hdr)

        return card

    def _build_ui(self) -> None:
        # Pinned footer action bar at bottom so primary controls never clip on small screens
        footer_border = tk.Frame(self.root, bg=BORDER_HAIRLINE, height=1)
        footer_border.pack(side=tk.BOTTOM, fill=tk.X)

        footer = tk.Frame(self.root, bg=BG_FOOTER, padx=16, pady=12)
        footer.pack(side=tk.BOTTOM, fill=tk.X)

        self.toggle_btn = StudioIconButton(
            footer,
            icons=self.icons,
            text="Start Monitoring",
            icon_name="play",
            font_spec=self.font_btn,
            command=self.toggle_ducker,
            bg=ACCENT_EMERALD,
            hover_bg=ACCENT_EMERALD_HOVER,
            fg="#04130D",
            icon_color="#04130D",
            border_color=ACCENT_EMERALD,
            padx=16,
            pady=8,
        )
        self.toggle_btn.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        self.tray_btn = StudioIconButton(
            footer,
            icons=self.icons,
            text="Minimize to Tray",
            icon_name="tray",
            font_spec=self.font_label_med,
            command=self.minimize_to_tray,
            bg=BG_INPUT,
            hover_bg=BG_HOVER,
            fg=TEXT_SECONDARY,
            icon_color=TEXT_SECONDARY,
            border_color=BORDER_HAIRLINE,
            padx=12,
            pady=8,
        )
        self.tray_btn.pack(side=tk.RIGHT)

        # Scrollable studio viewport with standardized minimal 6px canvas scroller
        self.scroll_container = MinimalScrollContainer(self.root, bg=BG_CANVAS)
        self.scroll_container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        body = tk.Frame(self.scroll_container.content, bg=BG_CANVAS, padx=16, pady=14)
        body.pack(fill=tk.BOTH, expand=True)

        # 1. Studio Header
        header = tk.Frame(body, bg=BG_CANVAS)
        header.pack(fill=tk.X, pady=(0, 14))

        self.brand_mark_lbl = tk.Label(
            header,
            image=self.icons.brand(size=32, state="paused"),
            bg=BG_CANVAS,
        )
        self.brand_mark_lbl.pack(side=tk.LEFT, padx=(0, 11))

        title_stack = tk.Frame(header, bg=BG_CANVAS)
        title_stack.pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Label(
            title_stack,
            text="Auto Audio Ducker",
            font=self.font_title,
            fg=TEXT_PRIMARY,
            bg=BG_CANVAS,
            anchor="w",
        ).pack(fill=tk.X)

        tk.Label(
            title_stack,
            text="Real-time WASAPI sidechain attenuation for Windows",
            font=self.font_subtitle,
            fg=TEXT_MUTED,
            bg=BG_CANVAS,
            anchor="w",
        ).pack(fill=tk.X)

        # 2. Card: Signal Monitor
        def _build_state_pill(hdr: tk.Frame) -> None:
            self.state_pill = tk.Frame(
                hdr,
                bg=STATE_PAUSED_BG,
                highlightthickness=1,
                highlightbackground=STATE_PAUSED_BORDER,
                padx=8,
                pady=2,
            )
            self.state_pill.pack(side=tk.RIGHT)

            self.state_dot = tk.Canvas(
                self.state_pill,
                width=8,
                height=8,
                bg=STATE_PAUSED_BG,
                bd=0,
                highlightthickness=0,
            )
            self.state_dot.pack(side=tk.LEFT, padx=(0, 6))
            self._state_dot_oval = self.state_dot.create_oval(1, 1, 7, 7, fill=TEXT_DIM, outline="")

            self.state_lbl = tk.Label(
                self.state_pill,
                text="PAUSED",
                font=self.font_badge,
                fg=TEXT_MUTED,
                bg=STATE_PAUSED_BG,
                width=10,
                anchor="center",
            )
            self.state_lbl.pack(side=tk.LEFT)

        mon_card = self._make_card(body, "Signal Monitor", "meter", right_builder=_build_state_pill)

        self.status_detail_lbl = tk.Label(
            mon_card,
            text="Monitoring paused — anchor gain untouched",
            font=self.font_hint,
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        self.status_detail_lbl.pack(fill=tk.X, pady=(0, 9))

        # Meter 1: Anchor Output Gain
        m1_hdr = tk.Frame(mon_card, bg=BG_CARD)
        m1_hdr.pack(fill=tk.X)
        tk.Label(
            m1_hdr,
            text="Anchor Output",
            font=self.font_label,
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)
        init_norm = int(self.config.get("normal_volume", 100))
        self.anchor_meter_lbl = tk.Label(
            m1_hdr,
            text=f"{init_norm:3d}%  {format_db(init_norm / 100.0):>8s}",
            font=self.font_mono,
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            width=15,
            anchor="e",
        )
        self.anchor_meter_lbl.pack(side=tk.RIGHT)

        self.anchor_meter = SignalMeterBar(
            mon_card,
            bg=BG_CARD,
            bar_color=ACCENT_EMERALD,
            show_peak_hold=False,
        )
        self.anchor_meter.pack(fill=tk.X, pady=(3, 8))
        self.anchor_meter.set_target(init_norm / 100.0, color="#3E4756", immediate=True)

        # Meter 2: Sidechain Trigger Peak
        m2_hdr = tk.Frame(mon_card, bg=BG_CARD)
        m2_hdr.pack(fill=tk.X)
        tk.Label(
            m2_hdr,
            text="Trigger Signal",
            font=self.font_label,
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)
        self.trigger_meter_lbl = tk.Label(
            m2_hdr,
            text="  0.0%     Muted",
            font=self.font_mono,
            fg=TEXT_MUTED,
            bg=BG_CARD,
            width=16,
            anchor="e",
        )
        self.trigger_meter_lbl.pack(side=tk.RIGHT)

        self.trigger_meter = SignalMeterBar(
            mon_card,
            bg=BG_CARD,
            bar_color=ACCENT_EMERALD,
            show_peak_hold=True,
        )
        self.trigger_meter.pack(fill=tk.X, pady=(3, 0))

        # 3. Card: Audio Routing
        def _build_refresh_btn(hdr: tk.Frame) -> None:
            self.refresh_btn = StudioIconButton(
                hdr,
                icons=self.icons,
                text="Refresh",
                icon_name="refresh",
                font_spec=self.font_hint,
                command=self._refresh_apps_list,
                bg=BG_INPUT,
                hover_bg=BG_HOVER,
                fg=TEXT_SECONDARY,
                icon_color=TEXT_MUTED,
                border_color=BORDER_HAIRLINE,
                padx=8,
                pady=3,
            )
            self.refresh_btn.pack(side=tk.RIGHT)

        route_card = self._make_card(body, "Audio Routing", "anchor", right_builder=_build_refresh_btn)

        tk.Label(
            route_card,
            text="Anchor Application (attenuated during sidechain activity)",
            font=self.font_hint,
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self.anchor_selector = ProcessSelector(
            route_card,
            icons=self.icons,
            font_ui=self.font_label,
            initial_value=self.config.get("anchor_app", "Spotify.exe"),
            on_select=self._on_anchor_changed,
        )
        self.anchor_selector.pack(fill=tk.X, pady=(0, 9))

        tk.Label(
            route_card,
            text="Trigger Source (monitors audio peaks to engage ducking)",
            font=self.font_hint,
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        saved_trigger = (self.config.get("trigger_app") or "").strip()
        initial_trigger_text = saved_trigger if saved_trigger else AUTO_TRIGGER_LABEL
        self.trigger_selector = ProcessSelector(
            route_card,
            icons=self.icons,
            font_ui=self.font_label,
            initial_value=initial_trigger_text,
            on_select=self._on_trigger_changed,
        )
        self.trigger_selector.pack(fill=tk.X)

        # 4. Card: Attenuation Parameters
        def _build_reset_btn(hdr: tk.Frame) -> None:
            self.reset_btn = StudioIconButton(
                hdr,
                icons=self.icons,
                text="Defaults",
                icon_name="reset",
                font_spec=self.font_hint,
                command=self._reset_parameter_defaults,
                bg=BG_INPUT,
                hover_bg=BG_HOVER,
                fg=TEXT_MUTED,
                icon_color=TEXT_MUTED,
                border_color=BORDER_HAIRLINE,
                padx=8,
                pady=3,
            )
            self.reset_btn.pack(side=tk.RIGHT)

        param_card = self._make_card(
            body, "Attenuation Parameters", "sliders", right_builder=_build_reset_btn
        )

        # Slider 1: Normal Volume (%)
        norm_val = int(self.config.get("normal_volume", 100))
        self.normal_vol_lbl, self.normal_vol_slider = self._add_slider_row(
            param_card,
            label="Normal Volume",
            readout=self._fmt_pct_db(norm_val),
            min_val=20,
            max_val=100,
            value=norm_val,
            step=1,
            wheel_step=2,
            on_change=self._on_normal_volume_change,
        )

        # Slider 2: Ducked Volume (%)
        duck_val = int(self.config.get("ducked_volume", 20))
        self.ducked_vol_lbl, self.ducked_vol_slider = self._add_slider_row(
            param_card,
            label="Ducked Volume",
            readout=self._fmt_pct_db(duck_val),
            min_val=0,
            max_val=85,
            value=duck_val,
            step=1,
            wheel_step=2,
            on_change=self._on_ducked_volume_change,
        )

        # Slider 3: Trigger Threshold
        thresh_val = float(self.config.get("audio_threshold", 0.015))
        self.threshold_lbl, self.threshold_slider = self._add_slider_row(
            param_card,
            label="Trigger Threshold",
            readout=self._fmt_threshold(thresh_val),
            min_val=0.002,
            max_val=0.150,
            value=thresh_val,
            step=0.001,
            wheel_step=0.002,
            on_change=self._on_threshold_change,
        )

        # Slider 4: Hold Time (s)
        hold_val = float(self.config.get("hold_time", 1.0))
        self.hold_lbl, self.hold_slider = self._add_slider_row(
            param_card,
            label="Hold Time",
            readout=f"{hold_val:5.2f} s",
            min_val=0.20,
            max_val=10.00,
            value=hold_val,
            step=0.05,
            wheel_step=0.10,
            hint="Prevents volume pumping across brief speech pauses",
            on_change=self._on_hold_time_change,
        )

        # Slider 5: Fade Duration (ms)
        fade_val = float(self.config.get("fade_duration", 0.25))
        self.fade_lbl, self.fade_slider = self._add_slider_row(
            param_card,
            label="Fade Duration",
            readout=f"{int(round(fade_val * 1000)):4d} ms",
            min_val=0.05,
            max_val=2.00,
            value=fade_val,
            step=0.01,
            wheel_step=0.02,
            is_last=True,
            on_change=self._on_fade_duration_change,
        )

        # 5. Card: Preferences (Animated Toggle Switches)
        pref_card = self._make_card(body, "Preferences", "preferences")

        self.auto_start_switch = self._add_toggle_row(
            pref_card,
            label="Start monitoring automatically on launch",
            value=bool(self.config.get("auto_start", True)),
            on_toggle=self._on_auto_start_toggle,
            pady=(0, 8),
        )

        self.tray_close_switch = self._add_toggle_row(
            pref_card,
            label="Minimize to system tray when closing window",
            value=bool(self.config.get("minimize_to_tray", True)),
            on_toggle=self._on_tray_close_toggle,
            pady=(0, 0),
        )

    def _add_slider_row(
        self,
        parent: tk.Widget,
        label: str,
        readout: str,
        min_val: float,
        max_val: float,
        value: float,
        step: float,
        wheel_step: float,
        on_change: Callable[[float], None],
        hint: Optional[str] = None,
        is_last: bool = False,
    ) -> Tuple[tk.Label, MinimalSlider]:
        hdr = tk.Frame(parent, bg=BG_CARD)
        hdr.pack(fill=tk.X)

        tk.Label(
            hdr,
            text=label,
            font=self.font_label,
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
        ).pack(side=tk.LEFT)

        val_lbl = tk.Label(
            hdr,
            text=readout,
            font=self.font_mono,
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            width=16,
            anchor="e",
        )
        val_lbl.pack(side=tk.RIGHT)

        slider = MinimalSlider(
            parent,
            icons=self.icons,
            min_val=min_val,
            max_val=max_val,
            value=value,
            step=step,
            wheel_step=wheel_step,
            accent=ACCENT_EMERALD,
            bg=BG_CARD,
            on_change=on_change,
            on_release=lambda _v: self._flush_save_config(),
        )
        slider.pack(fill=tk.X, pady=(1, 2 if hint else (0 if is_last else 7)))

        if hint:
            tk.Label(
                parent,
                text=hint,
                font=self.font_hint,
                fg=TEXT_DIM,
                bg=BG_CARD,
                anchor="w",
            ).pack(fill=tk.X, pady=(0, 0 if is_last else 8))

        return val_lbl, slider

    def _add_toggle_row(
        self,
        parent: tk.Widget,
        label: str,
        value: bool,
        on_toggle: Callable[[bool], None],
        pady: Tuple[int, int] = (0, 0),
    ) -> AnimatedToggleSwitch:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill=tk.X, pady=pady)

        lbl = tk.Label(
            row,
            text=label,
            font=self.font_label,
            fg=TEXT_SECONDARY,
            bg=BG_CARD,
            cursor="hand2",
            anchor="w",
        )
        lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        switch = AnimatedToggleSwitch(
            row,
            icons=self.icons,
            value=value,
            bg=BG_CARD,
            accent=ACCENT_EMERALD,
            on_toggle=on_toggle,
        )
        switch.pack(side=tk.RIGHT)
        lbl.bind("<Button-1>", switch.toggle)
        return switch

    @staticmethod
    def _fmt_pct_db(pct: int) -> str:
        return f"{pct:3d}%  {format_db(pct / 100.0):>8s}"

    @staticmethod
    def _fmt_threshold(ratio: float) -> str:
        return f"{ratio * 100.0:4.1f}%  {format_db(ratio):>8s}"

    def _schedule_save_config(self) -> None:
        if not self.persist_config or self._destroyed:
            return
        if self._save_job:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.root.after(220, self._flush_save_config)

    def _flush_save_config(self) -> None:
        if self._save_job:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
            self._save_job = None
        if self.persist_config:
            save_config(self.config, self.config_path)

    def _sync_meter_markers(self) -> None:
        thresh = float(self.config.get("audio_threshold", 0.015))
        self.trigger_meter.set_markers(threshold=perceptual_meter_pos(thresh))
        duck_ratio = int(self.config.get("ducked_volume", 20)) / 100.0
        self.anchor_meter.set_markers(secondary=duck_ratio)

    def _refresh_apps_list(self) -> None:
        """Enumerates active Windows audio sessions and populates anchor & trigger selectors."""
        apps = get_active_audio_apps()

        anchor_opts = list(apps)
        cur_anchor = self.anchor_selector.get_value() or "Spotify.exe"
        if "spotify.exe" not in {a.lower() for a in anchor_opts}:
            anchor_opts.insert(0, "Spotify.exe")
        if cur_anchor and cur_anchor.lower() not in {a.lower() for a in anchor_opts}:
            anchor_opts.insert(0, cur_anchor)
        self.anchor_selector.set_options(anchor_opts)

        trigger_opts = [AUTO_TRIGGER_LABEL] + [
            a for a in apps if a.lower() != cur_anchor.lower()
        ]
        self.trigger_selector.set_options(trigger_opts)

    def _on_anchor_changed(self, value: str) -> None:
        cleaned = value.strip()
        if not cleaned:
            return
        self.config["anchor_app"] = cleaned
        self._flush_save_config()
        if self.ducker:
            self.ducker.set_anchor_app(cleaned)

    def _on_trigger_changed(self, value: str) -> None:
        cleaned = value.strip()
        if not cleaned or cleaned.lower() == AUTO_TRIGGER_LABEL.lower():
            self.trigger_selector.set_value(AUTO_TRIGGER_LABEL, notify=False)
            self.config["trigger_app"] = ""
            engine_trigger = None
        else:
            self.config["trigger_app"] = cleaned
            engine_trigger = cleaned
        self._flush_save_config()
        if self.ducker:
            self.ducker.set_trigger_app(engine_trigger)

    def _on_normal_volume_change(self, val: float) -> None:
        pct = int(round(val))
        self.normal_vol_lbl.configure(text=self._fmt_pct_db(pct))
        self.config["normal_volume"] = pct

        cur_duck = int(self.config.get("ducked_volume", 20))
        if cur_duck >= pct:
            new_duck = max(0, pct - 5)
            self.config["ducked_volume"] = new_duck
            self.ducked_vol_slider.set_value(new_duck, notify=False)
            self.ducked_vol_lbl.configure(text=self._fmt_pct_db(new_duck))
            if self.ducker:
                self.ducker.ducked_volume = new_duck / 100.0

        self._sync_meter_markers()
        self._schedule_save_config()
        if self.ducker:
            self.ducker.normal_volume = pct / 100.0
        else:
            self.anchor_meter.set_target(pct / 100.0, color="#3E4756")
            self.anchor_meter_lbl.configure(text=self._fmt_pct_db(pct))

    def _on_ducked_volume_change(self, val: float) -> None:
        pct = int(round(val))
        norm_pct = int(self.config.get("normal_volume", 100))
        if pct >= norm_pct:
            pct = max(0, norm_pct - 5)
            self.ducked_vol_slider.set_value(pct, notify=False)
        self.ducked_vol_lbl.configure(text=self._fmt_pct_db(pct))
        self.config["ducked_volume"] = pct
        self._sync_meter_markers()
        self._schedule_save_config()
        if self.ducker:
            self.ducker.ducked_volume = pct / 100.0

    def _on_threshold_change(self, val: float) -> None:
        ratio = round(float(val), 4)
        self.threshold_lbl.configure(text=self._fmt_threshold(ratio))
        self.config["audio_threshold"] = ratio
        self._sync_meter_markers()
        self._schedule_save_config()
        if self.ducker:
            self.ducker.audio_threshold = ratio

    def _on_hold_time_change(self, val: float) -> None:
        secs = round(float(val), 2)
        self.hold_lbl.configure(text=f"{secs:5.2f} s")
        self.config["hold_time"] = secs
        self._schedule_save_config()
        if self.ducker:
            self.ducker.hold_time = secs

    def _on_fade_duration_change(self, val: float) -> None:
        dur = round(float(val), 2)
        self.fade_lbl.configure(text=f"{int(round(dur * 1000)):4d} ms")
        self.config["fade_duration"] = dur
        self._schedule_save_config()
        if self.ducker:
            self.ducker.fade_duration = dur

    def _reset_parameter_defaults(self) -> None:
        self.normal_vol_slider.set_value(DEFAULT_CONFIG["normal_volume"], notify=True)
        self.ducked_vol_slider.set_value(DEFAULT_CONFIG["ducked_volume"], notify=True)
        self.threshold_slider.set_value(DEFAULT_CONFIG["audio_threshold"], notify=True)
        self.hold_slider.set_value(DEFAULT_CONFIG["hold_time"], notify=True)
        self.fade_slider.set_value(DEFAULT_CONFIG["fade_duration"], notify=True)
        self._flush_save_config()

    def _on_auto_start_toggle(self, enabled: bool) -> None:
        self.config["auto_start"] = bool(enabled)
        self._flush_save_config()

    def _on_tray_close_toggle(self, enabled: bool) -> None:
        self.config["minimize_to_tray"] = bool(enabled)
        self._flush_save_config()

    def _set_state_pill(self, label: str, fg: str, bg: str, border: str, brand_state: str) -> None:
        if label == self._visual_state:
            return
        self._visual_state = label
        self.state_pill.configure(bg=bg, highlightbackground=border)
        self.state_dot.configure(bg=bg)
        self.state_dot.itemconfigure(self._state_dot_oval, fill=fg)
        self.state_lbl.configure(text=label, fg=fg, bg=bg)
        self.brand_mark_lbl.configure(image=self.icons.brand(size=32, state=brand_state))
        self._update_tray_state(brand_state)

    def _update_tray_state(self, state_bucket: str) -> None:
        if state_bucket == self._tray_visual_state:
            return
        self._tray_visual_state = state_bucket
        if self.tray_icon:
            try:
                self.tray_icon.icon = create_tray_icon(state=state_bucket, size=64)
                titles = {
                    "monitoring": "Auto Audio Ducker — Monitoring",
                    "ducking": "Auto Audio Ducker — Ducking Active",
                    "paused": "Auto Audio Ducker — Paused",
                }
                self.tray_icon.title = titles.get(state_bucket, "Auto Audio Ducker")
            except Exception:
                pass

    def toggle_ducker(self) -> None:
        """Toggles the real-time WASAPI audio ducking engine."""
        if self.ducker and self.ducker.is_running():
            self._stop_ducker()
        else:
            self._start_ducker()

    def _start_ducker(self) -> None:
        anchor = self.anchor_selector.get_value()
        if not anchor:
            messagebox.showwarning(
                "Anchor Required",
                "Select or enter an anchor process executable (for example, Spotify.exe).",
            )
            return

        normal_vol = int(self.config.get("normal_volume", 100)) / 100.0
        ducked_vol = int(self.config.get("ducked_volume", 20)) / 100.0
        if ducked_vol >= normal_vol:
            ducked_vol = max(0.0, normal_vol - 0.15)
            new_pct = int(round(ducked_vol * 100))
            self.config["ducked_volume"] = new_pct
            self.ducked_vol_slider.set_value(new_pct, notify=False)
            self.ducked_vol_lbl.configure(text=self._fmt_pct_db(new_pct))

        raw_trigger = (self.config.get("trigger_app") or "").strip()
        trigger_app = (
            None
            if (not raw_trigger or raw_trigger.lower() == AUTO_TRIGGER_LABEL.lower())
            else raw_trigger
        )

        self.config["anchor_app"] = anchor
        self._flush_save_config()

        self.ducker = AudioDucker(
            anchor_app=anchor,
            trigger_app=trigger_app,
            ducked_volume=ducked_vol,
            normal_volume=normal_vol,
            hold_time=float(self.config.get("hold_time", 1.0)),
            fade_duration=float(self.config.get("fade_duration", 0.25)),
            audio_threshold=float(self.config.get("audio_threshold", 0.015)),
        )
        self.ducker.on_update = (
            lambda state, cur_vol, peak, trig_src: self.msg_queue.put(
                (state, cur_vol, peak, trig_src)
            )
        )
        self.ducker.start()

        self.toggle_btn.configure_appearance(
            text="Pause Monitoring",
            icon_name="pause",
            bg=BG_INPUT,
            hover_bg=BG_HOVER,
            fg=TEXT_PRIMARY,
            icon_color=ACCENT_EMERALD,
            border_color=BORDER_ACTIVE,
        )
        self._set_state_pill(
            "MONITORING",
            ACCENT_EMERALD,
            ACCENT_EMERALD_BG,
            ACCENT_EMERALD_BORDER,
            "monitoring",
        )
        self.status_detail_lbl.configure(
            text="Standing by — listening for secondary audio",
            fg=TEXT_MUTED,
        )

    def _stop_ducker(self) -> None:
        if self.ducker:
            self.ducker.stop()
            self.ducker = None

        self.toggle_btn.configure_appearance(
            text="Start Monitoring",
            icon_name="play",
            bg=ACCENT_EMERALD,
            hover_bg=ACCENT_EMERALD_HOVER,
            fg="#04130D",
            icon_color="#04130D",
            border_color=ACCENT_EMERALD,
        )
        self._set_state_pill(
            "PAUSED",
            TEXT_MUTED,
            STATE_PAUSED_BG,
            STATE_PAUSED_BORDER,
            "paused",
        )
        self.status_detail_lbl.configure(
            text="Monitoring paused — anchor gain untouched",
            fg=TEXT_DIM,
        )
        norm_pct = int(self.config.get("normal_volume", 100))
        self.anchor_meter.set_target(norm_pct / 100.0, color="#3E4756")
        self.anchor_meter_lbl.configure(text=self._fmt_pct_db(norm_pct))
        self.trigger_meter.set_target(0.0, color=ACCENT_EMERALD)
        self.trigger_meter_lbl.configure(text="  0.0%     Muted", fg=TEXT_MUTED)

    def _ui_loop(self) -> None:
        """Consumes live engine telemetry and advances smooth 30fps meter interpolation."""
        if self._destroyed:
            return

        latest = None
        try:
            while True:
                latest = self.msg_queue.get_nowait()
        except queue.Empty:
            pass

        if latest is not None:
            state, cur_vol, peak, trig_src = latest
            vol_pct = int(round(cur_vol * 100))
            peak_pct = min(100.0, peak * 100.0)
            thresh = float(self.config.get("audio_threshold", 0.015))
            over_thresh = peak >= thresh

            self.anchor_meter_lbl.configure(text=self._fmt_pct_db(vol_pct))
            self.trigger_meter_lbl.configure(
                text=f"{peak_pct:5.1f}%  {format_db(peak):>8s}",
                fg=ACCENT_AMBER if over_thresh else TEXT_MUTED,
            )

            trig_bar_col = ACCENT_AMBER if over_thresh else ACCENT_EMERALD
            self.trigger_meter.set_target(perceptual_meter_pos(peak), color=trig_bar_col)

            anchor_name = self.config.get("anchor_app", "Spotify.exe")
            if state in ("DUCKING", "DUCKED"):
                self._set_state_pill(
                    "DUCKED",
                    ACCENT_AMBER,
                    ACCENT_AMBER_BG,
                    ACCENT_AMBER_BORDER,
                    "ducking",
                )
                src_label = trig_src or "secondary audio session"
                self.status_detail_lbl.configure(
                    text=f"Attenuating {anchor_name} — active signal on {src_label}",
                    fg=ACCENT_AMBER,
                )
                self.anchor_meter.set_target(cur_vol, color=ACCENT_AMBER)
            elif state == "HOLDING":
                self._set_state_pill(
                    "HOLD",
                    ACCENT_AMBER,
                    ACCENT_AMBER_BG,
                    ACCENT_AMBER_BORDER,
                    "ducking",
                )
                self.status_detail_lbl.configure(
                    text="Hold window active — preventing speech pumping",
                    fg=TEXT_SECONDARY,
                )
                self.anchor_meter.set_target(cur_vol, color=ACCENT_AMBER)
            elif state == "RESTORING":
                self._set_state_pill(
                    "RESTORING",
                    ACCENT_CYAN,
                    ACCENT_CYAN_BG,
                    ACCENT_CYAN_BORDER,
                    "monitoring",
                )
                self.status_detail_lbl.configure(
                    text=f"Restoring {anchor_name} smoothly to normal gain",
                    fg=ACCENT_CYAN,
                )
                self.anchor_meter.set_target(cur_vol, color=ACCENT_CYAN)
            elif state == "NORMAL":
                self._set_state_pill(
                    "MONITORING",
                    ACCENT_EMERALD,
                    ACCENT_EMERALD_BG,
                    ACCENT_EMERALD_BORDER,
                    "monitoring",
                )
                self.status_detail_lbl.configure(
                    text="Standing by — listening for secondary audio",
                    fg=TEXT_MUTED,
                )
                self.anchor_meter.set_target(cur_vol, color=ACCENT_EMERALD)

        self.anchor_meter.tick()
        self.trigger_meter.tick()

        if not self._destroyed:
            self._tick_job = self.root.after(33, self._ui_loop)

    def _on_window_configure(self, event) -> None:
        if event.widget is self.root:
            self.anchor_selector.close_dropdown()
            self.trigger_selector.close_dropdown()

    def _on_global_mousewheel(self, event) -> None:
        widget = event.widget
        if isinstance(widget, MinimalSlider):
            return
        if widget and not str(widget).startswith(str(self.root)):
            return
        if self.scroll_container.is_scrollable():
            self.scroll_container.scroll_pixels(-36 if event.delta > 0 else 36)

    def minimize_to_tray(self) -> None:
        """Hides the window into the Windows notification area with live status icon."""
        self.anchor_selector.close_dropdown()
        self.trigger_selector.close_dropdown()
        self.root.withdraw()
        self.is_minimized_to_tray = True
        hide_console()

        if not self.tray_icon:
            image = create_tray_icon(state=self._tray_visual_state, size=64)
            menu = pystray.Menu(
                pystray.MenuItem("Open Studio", self._restore_from_tray, default=True),
                pystray.MenuItem(
                    lambda _item: (
                        "Pause Monitoring"
                        if (self.ducker and self.ducker.is_running())
                        else "Start Monitoring"
                    ),
                    lambda: self.root.after(0, self.toggle_ducker),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit Auto Audio Ducker", self._exit_app),
            )
            self.tray_icon = pystray.Icon(
                "AutoAudioDucker",
                image,
                "Auto Audio Ducker",
                menu,
            )
            threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def bring_to_front(self) -> None:
        """Thread-safe IPC callback invoked when a duplicate shortcut click occurs."""
        if not self._destroyed:
            self.root.after(0, self._show_window)

    def _restore_from_tray(self, icon=None, item=None) -> None:
        if not self._destroyed:
            self.root.after(0, self._show_window)

    def _show_window(self) -> None:
        self.root.deiconify()
        apply_dark_titlebar(self.root)
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after_idle(self.root.attributes, "-topmost", False)
        self.root.focus_force()
        self.is_minimized_to_tray = False

    def on_close_window(self) -> None:
        """Handles window close (X) according to user preference."""
        self._flush_save_config()
        if self.config.get("minimize_to_tray", True):
            self.minimize_to_tray()
        else:
            self._exit_app()

    def shutdown(self) -> None:
        """Cancels scheduled UI callbacks and stops background threads cleanly."""
        self._destroyed = True
        self._flush_save_config()

        if self._tick_job:
            try:
                self.root.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None

        self.anchor_selector.close_dropdown()
        self.trigger_selector.close_dropdown()

        if self.ipc_server:
            self.ipc_server.stop()
            self.ipc_server = None

        if self.ducker:
            self.ducker.stop()
            self.ducker = None

        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None

    def _exit_app(self, icon=None, item=None) -> None:
        """Gracefully stops engine, restores anchor volume, and exits the process."""
        self.shutdown()
        try:
            self.root.after(0, self.root.destroy)
        except Exception:
            pass


def main() -> None:
    setup_exception_logging()
    enable_high_dpi()

    # Single-instance check: wake running background session and exit immediately
    if notify_existing_instance():
        sys.exit(0)

    hide_console()
    root = tk.Tk()
    app = AudioDuckerGUI(root)

    ipc_server = SingleInstanceServer(on_show_callback=app.bring_to_front)
    if ipc_server.start():
        app.ipc_server = ipc_server

    root.mainloop()


if __name__ == "__main__":
    main()
