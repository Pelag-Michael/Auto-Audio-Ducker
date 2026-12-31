"""Deterministic 4x-supersampled monochrome vector icons & brand assets for Auto Audio Ducker.

Uses high-resolution geometric vector primitives rendered via PIL.ImageDraw at 4x scale
and downsampled with Image.Resampling.LANCZOS for razor-sharp anti-aliased icons,
system tray state badges, slider thumbs, and animated toggle switch frames.
"""
from __future__ import annotations

import math
import os
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageTk

RGBA = Tuple[int, int, int, int]
Point = Tuple[float, float]

SUPERSAMPLE = 4


def hex_to_rgba(hex_color: str, alpha: int = 255) -> RGBA:
    """Converts a #RRGGBB or #RGB hex string into an (R, G, B, A) tuple."""
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), max(0, min(255, alpha)))


def lerp_rgba(c1: RGBA, c2: RGBA, t: float) -> RGBA:
    """Linearly interpolates between two RGBA tuples."""
    clamped = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * clamped)),
        int(round(c1[1] + (c2[1] - c1[1]) * clamped)),
        int(round(c1[2] + (c2[2] - c1[2]) * clamped)),
        int(round(c1[3] + (c2[3] - c1[3]) * clamped)),
    )


def _draw_cap(draw: ImageDraw.ImageDraw, x: float, y: float, radius: float, color: RGBA) -> None:
    if radius <= 0.4:
        return
    draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color)


def _stroke_segment(
    draw: ImageDraw.ImageDraw,
    p1: Point,
    p2: Point,
    color: RGBA,
    width_px: float,
) -> None:
    w = max(1, int(round(width_px)))
    draw.line([p1, p2], fill=color, width=w)
    r = width_px / 2.0
    _draw_cap(draw, p1[0], p1[1], r, color)
    _draw_cap(draw, p2[0], p2[1], r, color)


def _stroke_polyline(
    draw: ImageDraw.ImageDraw,
    points: Sequence[Point],
    color: RGBA,
    width_px: float,
    closed: bool = False,
) -> None:
    if len(points) < 2:
        return
    for i in range(len(points) - 1):
        _stroke_segment(draw, points[i], points[i + 1], color, width_px)
    if closed:
        _stroke_segment(draw, points[-1], points[0], color, width_px)


def _stroke_arc(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    color: RGBA,
    width_px: float,
    steps: int = 36,
) -> None:
    pts: List[Point] = []
    for i in range(steps + 1):
        deg = start_deg + (end_deg - start_deg) * (i / steps)
        rad = math.radians(deg)
        pts.append((cx + radius * math.cos(rad), cy + radius * math.sin(rad)))
    _stroke_polyline(draw, pts, color, width_px, closed=False)


def render_brand_icon(size: int = 256, state: str = "monitoring") -> Image.Image:
    """Renders the Auto Audio Ducker studio mark at arbitrary pixel size.

    States:
        - 'monitoring' (default): Crisp monochrome left bars stepping down into emerald attenuated bars.
        - 'ducking': Active amber attenuation bars + amber status indicator dot.
        - 'paused' / 'idle': Muted slate waveform bars + dim slate dot.
    """
    ss = SUPERSAMPLE if size <= 128 else 2
    canvas_px = max(16, size * ss)
    scale = canvas_px / 64.0

    img = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bg_fill = hex_to_rgba("#0D1014")
    border_col = hex_to_rgba("#222A36")
    inner_glow = hex_to_rgba("#141922")

    state_key = (state or "monitoring").lower()
    if state_key in ("ducking", "ducked", "holding", "hold"):
        accent = hex_to_rgba("#F59E0B")
        primary_bar = hex_to_rgba("#F3F5F8")
        tail_bar = hex_to_rgba("#C8D1E0")
    elif state_key in ("paused", "idle", "stopped"):
        accent = hex_to_rgba("#525C6E")
        primary_bar = hex_to_rgba("#7D8799")
        tail_bar = hex_to_rgba("#646E80")
    else:
        accent = hex_to_rgba("#10B981")
        primary_bar = hex_to_rgba("#F3F5F8")
        tail_bar = hex_to_rgba("#D0D7E3")

    # Studio squircle chassis
    pad = 2.5 * scale
    radius = 15.0 * scale
    draw.rounded_rectangle(
        [pad, pad, canvas_px - pad, canvas_px - pad],
        radius=radius,
        fill=bg_fill,
        outline=border_col,
        width=max(1, int(round(1.4 * scale))),
    )

    # Subtle inner recessed bezel ring for larger sizes
    if size >= 32:
        in_pad = 5.0 * scale
        draw.rounded_rectangle(
            [in_pad, in_pad, canvas_px - in_pad, canvas_px - in_pad],
            radius=12.5 * scale,
            outline=inner_glow,
            width=max(1, int(round(1.0 * scale))),
        )

    # Optical size adaptation: 4 bold bars for <=24px, 5 symmetric ducking-envelope bars for >=32px
    if size <= 24:
        bars = [
            (14.5, 14.0, 50.0, primary_bar),
            (26.2, 28.0, 48.0, accent),
            (37.8, 30.0, 48.0, accent),
            (49.5, 17.0, 50.0, tail_bar),
        ]
        bar_half_w = 3.35 * scale
        # Crisp sidechain threshold indicator pill above the ducked valley
        draw.rounded_rectangle(
            [23.5 * scale, 16.0 * scale, 40.5 * scale, 21.2 * scale],
            radius=2.6 * scale,
            fill=accent,
        )
    else:
        bars = [
            (14.0, 19.0, 46.0, primary_bar),
            (23.0, 13.0, 51.0, primary_bar),
            (32.0, 29.0, 46.0, accent),
            (41.0, 31.0, 46.0, accent),
            (50.0, 17.0, 47.0, tail_bar),
        ]
        bar_half_w = 2.65 * scale
        # Subtle sidechain attenuation cue bar hovering over the ducked valley
        draw.rounded_rectangle(
            [29.2 * scale, 18.5 * scale, 43.8 * scale, 22.8 * scale],
            radius=2.15 * scale,
            fill=accent,
        )

    for cx_u, top_u, bot_u, col in bars:
        cx = cx_u * scale
        top = top_u * scale
        bot = bot_u * scale
        draw.rounded_rectangle(
            [cx - bar_half_w, top, cx + bar_half_w, bot],
            radius=bar_half_w,
            fill=col,
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def create_tray_icon(state: str = "monitoring", size: int = 64) -> Image.Image:
    """Creates a crisp system tray status icon reflecting live engine state."""
    return render_brand_icon(size=size, state=state)


def render_ui_icon(name: str, size: int = 16, color: str = "#F3F5F8") -> Image.Image:
    """Renders a 16px-grid monochrome vector icon with 1.6px equivalent optical stroke."""
    canvas_px = size * SUPERSAMPLE
    u = canvas_px / 16.0
    stroke = 1.6 * u
    col = hex_to_rgba(color)

    img = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def pt(x: float, y: float) -> Point:
        return (x * u, y * u)

    key = name.lower()

    if key == "anchor":
        # Speaker cone + dual acoustic arcs
        cone = [pt(2.3, 6.1), pt(5.0, 6.1), pt(8.4, 3.2), pt(8.4, 12.8), pt(5.0, 9.9), pt(2.3, 9.9)]
        _stroke_polyline(draw, cone, col, stroke, closed=True)
        _stroke_arc(draw, 8.6 * u, 8.0 * u, 2.7 * u, -42, 42, col, stroke * 0.92, steps=20)
        _stroke_arc(draw, 8.6 * u, 8.0 * u, 5.0 * u, -42, 42, col, stroke * 0.92, steps=24)

    elif key == "sliders":
        # Three horizontal studio fader lines + circular fader caps
        rows = [(3.6, 10.4), (8.0, 5.4), (12.4, 9.6)]
        cap_r = 1.55 * u
        gap = 2.1 * u
        for y_u, cx_u in rows:
            y = y_u * u
            cx = cx_u * u
            if cx - gap > 2.2 * u:
                _stroke_segment(draw, (2.2 * u, y), (cx - gap, y), col, stroke * 0.9)
            if cx + gap < 13.8 * u:
                _stroke_segment(draw, (cx + gap, y), (13.8 * u, y), col, stroke * 0.9)
            draw.ellipse([cx - cap_r, y - cap_r, cx + cap_r, y + cap_r], fill=col)

    elif key == "meter":
        # Precision pulse / signal telemetry trace
        trace = [
            pt(1.6, 8.2),
            pt(4.2, 8.2),
            pt(6.1, 3.0),
            pt(8.3, 13.0),
            pt(10.4, 5.4),
            pt(12.0, 8.2),
            pt(14.4, 8.2),
        ]
        _stroke_polyline(draw, trace, col, stroke, closed=False)

    elif key == "preferences":
        # Twin miniature pill switches
        for y_u, knob_right in ((4.8, True), (11.2, False)):
            top = (y_u - 2.2) * u
            bot = (y_u + 2.2) * u
            draw.rounded_rectangle(
                [2.2 * u, top, 13.8 * u, bot],
                radius=2.2 * u,
                outline=col,
                width=max(1, int(round(stroke * 0.85))),
            )
            kx = (11.3 if knob_right else 4.7) * u
            ky = y_u * u
            kr = 1.15 * u
            draw.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=col)

    elif key == "refresh":
        # Circular clockwise refresh arc with exact tangent arrowhead at -35 deg
        _stroke_arc(draw, 8.0 * u, 8.0 * u, 5.0 * u, 35, 325, col, stroke, steps=36)
        tip = pt(8.0 + 5.0 * math.cos(math.radians(325)), 8.0 + 5.0 * math.sin(math.radians(325)))
        _stroke_segment(draw, pt(12.3, 2.2), tip, col, stroke)
        _stroke_segment(draw, pt(9.4, 5.4), tip, col, stroke)

    elif key == "play":
        # Optically shifted (+0.55u right) filled play triangle with soft rounded corners
        tri = [pt(5.1, 3.2), pt(12.7, 8.0), pt(5.1, 12.8)]
        draw.polygon(tri, fill=col)
        _stroke_polyline(draw, tri, col, stroke * 0.75, closed=True)

    elif key == "pause":
        # Twin rounded vertical pause bars
        bar_w = 1.15 * u
        for cx_u in (5.4, 10.6):
            cx = cx_u * u
            draw.rounded_rectangle(
                [cx - bar_w, 3.1 * u, cx + bar_w, 12.9 * u],
                radius=bar_w,
                fill=col,
            )

    elif key == "tray":
        # Downward arrow into minimalist dock tray bracket
        _stroke_segment(draw, pt(8.0, 2.4), pt(8.0, 9.6), col, stroke)
        _stroke_polyline(draw, [pt(5.1, 6.9), pt(8.0, 9.8), pt(10.9, 6.9)], col, stroke, closed=False)
        bracket = [pt(2.6, 10.4), pt(2.6, 13.3), pt(13.4, 13.3), pt(13.4, 10.4)]
        _stroke_polyline(draw, bracket, col, stroke, closed=False)

    elif key == "chevron_down":
        _stroke_polyline(draw, [pt(4.0, 6.1), pt(8.0, 10.1), pt(12.0, 6.1)], col, stroke, closed=False)

    elif key == "check":
        _stroke_polyline(draw, [pt(3.2, 8.3), pt(6.5, 11.6), pt(12.9, 4.6)], col, stroke, closed=False)

    elif key == "reset":
        # Counter-clockwise reset arc with clean top-left arrowhead at 215 deg
        _stroke_arc(draw, 8.2 * u, 8.2 * u, 4.8 * u, -145, 145, col, stroke * 0.92, steps=32)
        tip = pt(8.2 + 4.8 * math.cos(math.radians(-145)), 8.2 + 4.8 * math.sin(math.radians(-145)))
        _stroke_segment(draw, pt(4.1, 2.3), tip, col, stroke * 0.92)
        _stroke_segment(draw, pt(7.1, 5.6), tip, col, stroke * 0.92)

    else:
        # Fallback geometric dot
        draw.ellipse([5 * u, 5 * u, 11 * u, 11 * u], fill=col)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_slider_thumb(state: str = "normal", accent: str = "#10B981") -> Image.Image:
    """Renders a 24x24 RGBA anti-aliased slider thumb sprite ('normal', 'hover', 'active')."""
    size = 24
    canvas_px = size * SUPERSAMPLE
    cx = cy = canvas_px / 2.0
    u = SUPERSAMPLE

    img = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if state == "active":
        halo_col = hex_to_rgba(accent, 88)
        halo_r = 11.2 * u
        draw.ellipse([cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r], fill=halo_col)
        thumb_r = 7.2 * u
        draw.ellipse([cx - thumb_r, cy - thumb_r, cx + thumb_r, cy + thumb_r], fill=hex_to_rgba("#FFFFFF"))
        core_r = 2.8 * u
        draw.ellipse([cx - core_r, cy - core_r, cx + core_r, cy + core_r], fill=hex_to_rgba(accent))
    elif state == "hover":
        halo_col = hex_to_rgba(accent, 52)
        halo_r = 10.2 * u
        draw.ellipse([cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r], fill=halo_col)
        thumb_r = 7.2 * u
        draw.ellipse([cx - thumb_r, cy - thumb_r, cx + thumb_r, cy + thumb_r], fill=hex_to_rgba("#FFFFFF"))
    else:
        rim_r = 7.4 * u
        draw.ellipse([cx - rim_r, cy - rim_r, cx + rim_r, cy + rim_r], fill=hex_to_rgba("#0B0D10", 175))
        thumb_r = 6.7 * u
        draw.ellipse([cx - thumb_r, cy - thumb_r, cx + thumb_r, cy + thumb_r], fill=hex_to_rgba("#F3F5F8"))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_toggle_frame(
    progress: float,
    hovered: bool = False,
    width: int = 38,
    height: int = 20,
    accent: str = "#10B981",
) -> Image.Image:
    """Renders an anti-aliased pill toggle switch frame for progress in [0.0, 1.0]."""
    p = max(0.0, min(1.0, progress))
    w_ss = width * SUPERSAMPLE
    h_ss = height * SUPERSAMPLE
    u = SUPERSAMPLE

    img = Image.new("RGBA", (w_ss, h_ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    off_fill = hex_to_rgba("#242B37" if hovered else "#1B2029")
    on_fill = hex_to_rgba("#14C98B" if hovered else accent)
    track_fill = lerp_rgba(off_fill, on_fill, p)

    off_border = hex_to_rgba("#343E4F" if hovered else "#28303E")
    on_border = hex_to_rgba("#18D393" if hovered else accent)
    border_col = lerp_rgba(off_border, on_border, p)

    pad = 0.8 * u
    radius = (height / 2.0 - 0.8) * u
    draw.rounded_rectangle(
        [pad, pad, w_ss - pad, h_ss - pad],
        radius=radius,
        fill=track_fill,
        outline=border_col,
        width=max(1, int(round(1.0 * u))),
    )

    min_cx = (height / 2.0) * u
    max_cx = (width - height / 2.0) * u
    thumb_cx = min_cx + (max_cx - min_cx) * p
    thumb_cy = h_ss / 2.0
    thumb_r = (height / 2.0 - 3.2) * u
    draw.ellipse(
        [thumb_cx - thumb_r, thumb_cy - thumb_r, thumb_cx + thumb_r, thumb_cy + thumb_r],
        fill=hex_to_rgba("#FFFFFF" if p > 0.5 or hovered else "#DCE2EC"),
    )

    return img.resize((width, height), Image.Resampling.LANCZOS)


class TkIconCache:
    """Retains Tk PhotoImage references keyed by render parameters to prevent GC flicker."""

    def __init__(self, master=None):
        self.master = master
        self._cache: Dict[Tuple, ImageTk.PhotoImage] = {}

    def ui(self, name: str, size: int = 16, color: str = "#F3F5F8") -> ImageTk.PhotoImage:
        key = ("ui", name, size, color)
        if key not in self._cache:
            pil_img = render_ui_icon(name=name, size=size, color=color)
            self._cache[key] = ImageTk.PhotoImage(pil_img, master=self.master)
        return self._cache[key]

    def brand(self, size: int = 28, state: str = "monitoring") -> ImageTk.PhotoImage:
        key = ("brand", size, state)
        if key not in self._cache:
            pil_img = render_brand_icon(size=size, state=state)
            self._cache[key] = ImageTk.PhotoImage(pil_img, master=self.master)
        return self._cache[key]

    def slider_thumb(self, state: str = "normal", accent: str = "#10B981") -> ImageTk.PhotoImage:
        key = ("thumb", state, accent)
        if key not in self._cache:
            pil_img = render_slider_thumb(state=state, accent=accent)
            self._cache[key] = ImageTk.PhotoImage(pil_img, master=self.master)
        return self._cache[key]

    def toggle(
        self,
        progress: float,
        hovered: bool = False,
        width: int = 38,
        height: int = 20,
        accent: str = "#10B981",
    ) -> ImageTk.PhotoImage:
        step = int(round(max(0.0, min(1.0, progress)) * 20))
        key = ("toggle", step, hovered, width, height, accent)
        if key not in self._cache:
            pil_img = render_toggle_frame(
                progress=step / 20.0,
                hovered=hovered,
                width=width,
                height=height,
                accent=accent,
            )
            self._cache[key] = ImageTk.PhotoImage(pil_img, master=self.master)
        return self._cache[key]

    def clear(self) -> None:
        self._cache.clear()


def generate_brand_assets(
    output_dir: Optional[str] = None,
    ico_sizes: Iterable[int] = (16, 24, 32, 48, 64, 128, 256),
) -> Tuple[str, str]:
    """Deterministically regenerates app_icon.ico (multi-size) and icon.png (256x256)."""
    target_dir = output_dir or os.path.dirname(os.path.abspath(__file__))
    os.makedirs(target_dir, exist_ok=True)

    sizes_sorted = sorted(set(int(s) for s in ico_sizes))
    frames = [render_brand_icon(size=s, state="monitoring") for s in sizes_sorted]

    png_path = os.path.join(target_dir, "icon.png")
    ico_path = os.path.join(target_dir, "app_icon.ico")

    master_png = render_brand_icon(size=256, state="monitoring")
    master_png.save(png_path, format="PNG")

    # Save multi-resolution Windows ICO using explicitly rendered size-adapted frames
    largest = frames[-1]
    largest.save(
        ico_path,
        format="ICO",
        append_images=frames[:-1],
        sizes=[(s, s) for s in sizes_sorted],
    )
    return ico_path, png_path


if __name__ == "__main__":
    ico_out, png_out = generate_brand_assets()
    print(f"Generated brand assets:\n  ICO: {ico_out}\n  PNG: {png_out}")
