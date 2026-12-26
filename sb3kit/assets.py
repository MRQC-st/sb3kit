"""Pure-Python SVG generator, WAV synthesizer, and local .sb3 asset reuse."""

from __future__ import annotations

import hashlib
import html
import io
import json
import math
import os
import random
import re
import struct
import wave
import zipfile
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# SVG helpers & presets
# ---------------------------------------------------------------------------

def md5_hex(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def svg_dimensions(svg_data: bytes | str) -> tuple[float, float]:
    """Extract (width, height) from root <svg> tag via viewBox or width/height attrs."""
    text = svg_data.decode("utf-8", errors="ignore") if isinstance(svg_data, bytes) else svg_data
    m_svg = re.search(r"<svg\b[^>]*>", text, re.IGNORECASE | re.DOTALL)
    tag = m_svg.group(0) if m_svg else text
    m_vb = re.search(
        r'viewBox\s*=\s*["\']\s*[-+\d.eE]+[\s,]+[-+\d.eE]+[\s,]+([\d.eE]+)[\s,]+([\d.eE]+)\s*["\']',
        tag,
    )
    if m_vb:
        return float(m_vb.group(1)), float(m_vb.group(2))
    mw = re.search(r'(?<![a-zA-Z-])width\s*=\s*["\']([\d.]+(?:[eE][+-]?\d+)?)(?:px)?["\']', tag)
    mh = re.search(r'(?<![a-zA-Z-])height\s*=\s*["\']([\d.]+(?:[eE][+-]?\d+)?)(?:px)?["\']', tag)
    if mw and mh:
        return float(mw.group(1)), float(mh.group(1))
    return 100.0, 100.0


def _darken_hex(hex_color: str, factor: float = 0.58) -> str:
    """Return a darker shade of a #rrggbb color (or fallback dark slate)."""
    m = re.match(r"^#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})$", str(hex_color).strip())
    if not m:
        m3 = re.match(r"^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$", str(hex_color).strip())
        if not m3:
            return "#1E293B"
        r, g, b = (int(m3.group(i) * 2, 16) for i in (1, 2, 3))
    else:
        r, g, b = (int(m.group(i), 16) for i in (1, 2, 3))
    return f"#{max(0, int(r * factor)):02X}{max(0, int(g * factor)):02X}{max(0, int(b * factor)):02X}"


def _svg_wrap(w: int | float, h: int | float, body: str) -> bytes:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}">\n{body}\n</svg>'
    )
    return svg.encode("utf-8")


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def make_backdrop_svg(
    preset: str = "sky",
    color: str | None = None,
    accent: str | None = None,
    label: str = "",
    subtitle: str = "",
) -> tuple[bytes, float, float]:
    """Generate a 480x360 SVG backdrop. Returns (svg_bytes, center_x, center_y)."""
    w, h = 480, 360
    p = preset.lower()

    if p == "blank":
        bg = color or "#FFFFFF"
        body = f'<rect width="{w}" height="{h}" fill="{bg}"/>'
    elif p == "sky":
        top = color or "#6EC6FF"
        bot = accent or "#E3F5FF"
        body = (
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{top}"/><stop offset="100%" stop-color="{bot}"/>'
            f'</linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<ellipse cx="95" cy="70" rx="45" ry="18" fill="#FFFFFF" opacity="0.85"/>'
            f'<ellipse cx="120" cy="64" rx="28" ry="16" fill="#FFFFFF" opacity="0.85"/>'
            f'<ellipse cx="360" cy="90" rx="52" ry="20" fill="#FFFFFF" opacity="0.8"/>'
            f'<ellipse cx="390" cy="82" rx="30" ry="15" fill="#FFFFFF" opacity="0.8"/>'
            f'<rect x="0" y="305" width="{w}" height="55" fill="#66BB6A"/>'
            f'<rect x="0" y="300" width="{w}" height="10" fill="#81C784"/>'
        )
    elif p == "underwater":
        top = color or "#0288D1"
        bot = accent or "#013A63"
        body = (
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{top}"/><stop offset="100%" stop-color="{bot}"/>'
            f'</linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<polygon points="80,0 130,0 190,360 110,360" fill="#FFFFFF" opacity="0.08"/>'
            f'<polygon points="260,0 320,0 360,360 270,360" fill="#FFFFFF" opacity="0.07"/>'
            f'<path d="M0,320 Q120,300 240,320 T480,315 L480,360 L0,360 Z" fill="#E6C27A"/>'
            f'<circle cx="90" cy="240" r="7" fill="none" stroke="#B3E5FC" stroke-width="2" opacity="0.7"/>'
            f'<circle cx="105" cy="210" r="5" fill="none" stroke="#B3E5FC" stroke-width="1.5" opacity="0.6"/>'
            f'<circle cx="380" cy="180" r="8" fill="none" stroke="#B3E5FC" stroke-width="2" opacity="0.7"/>'
            f'<circle cx="368" cy="150" r="4" fill="none" stroke="#B3E5FC" stroke-width="1.5" opacity="0.5"/>'
            f'<path d="M40,325 Q30,275 45,235 Q55,270 48,325 Z" fill="#2E7D32"/>'
            f'<path d="M430,320 Q445,260 425,220 Q412,265 422,320 Z" fill="#388E3C"/>'
        )
    elif p == "grass":
        top = color or "#4CAF50"
        bot = accent or "#2E7D32"
        body = (
            f'<rect width="{w}" height="{h}" fill="{top}"/>'
            f'<circle cx="80" cy="90" r="48" fill="{bot}" opacity="0.35"/>'
            f'<circle cx="400" cy="270" r="60" fill="{bot}" opacity="0.35"/>'
            f'<circle cx="240" cy="180" r="55" fill="{bot}" opacity="0.22"/>'
            f'<circle cx="360" cy="80" r="35" fill="{bot}" opacity="0.28"/>'
            f'<circle cx="110" cy="285" r="40" fill="{bot}" opacity="0.28"/>'
        )
    elif p == "night":
        top = color or "#0B132B"
        bot = accent or "#1C2541"
        body = (
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{top}"/><stop offset="100%" stop-color="{bot}"/>'
            f'</linearGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<circle cx="390" cy="68" r="28" fill="#FFF59D"/>'
            f'<circle cx="378" cy="62" r="26" fill="{top}"/>'
            f'<circle cx="70" cy="50" r="2" fill="#FFFFFF"/>'
            f'<circle cx="160" cy="85" r="2.5" fill="#FFF59D"/>'
            f'<circle cx="250" cy="40" r="1.8" fill="#FFFFFF"/>'
            f'<circle cx="310" cy="110" r="2" fill="#FFFFFF"/>'
            f'<circle cx="110" cy="140" r="1.6" fill="#FFFFFF"/>'
            f'<circle cx="430" cy="150" r="2.2" fill="#FFF59D"/>'
            f'<rect x="0" y="310" width="{w}" height="50" fill="#1B3A4B"/>'
        )
    elif p == "space":
        bg = color or "#090B1A"
        ac = accent or "#3A0CA3"
        stars = []
        rng = random.Random(42)
        for _ in range(42):
            sx, sy, sr = rng.randint(10, 470), rng.randint(10, 350), rng.choice([1.2, 1.8, 2.5])
            stars.append(f'<circle cx="{sx}" cy="{sy}" r="{sr}" fill="#FFFFFF" opacity="{rng.uniform(0.5, 1):.2f}"/>')
        body = (
            f'<rect width="{w}" height="{h}" fill="{bg}"/>'
            f'<circle cx="120" cy="100" r="90" fill="{ac}" opacity="0.28"/>'
            f'<circle cx="380" cy="250" r="110" fill="#4361EE" opacity="0.22"/>'
            + "".join(stars)
        )
    elif p == "grid":
        bg = color or "#F8FAFC"
        line = accent or "#CBD5E1"
        lines = [f'<rect width="{w}" height="{h}" fill="{bg}"/>']
        for x in range(0, w + 1, 40):
            lines.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{h}" stroke="{line}" stroke-width="1"/>')
        for y in range(0, h + 1, 40):
            lines.append(f'<line x1="0" y1="{y}" x2="{w}" y2="{y}" stroke="{line}" stroke-width="1"/>')
        lines.append(f'<line x1="240" y1="0" x2="240" y2="{h}" stroke="#94A3B8" stroke-width="1.5"/>')
        lines.append(f'<line x1="0" y1="180" x2="{w}" y2="180" stroke="#94A3B8" stroke-width="1.5"/>')
        body = "".join(lines)
    elif p == "gameover":
        bg = color or "#1E1B2E"
        ac = accent or "#FF5252"
        title = _esc(label or "GAME OVER")
        sub = _esc(subtitle or "Press Space to Restart")
        body = (
            f'<rect width="{w}" height="{h}" fill="{bg}"/>'
            f'<rect x="60" y="95" width="360" height="170" rx="22" fill="#2A2640" stroke="{ac}" stroke-width="4"/>'
            f'<text x="240" y="175" text-anchor="middle" font-family="sans-serif" font-size="40" '
            f'font-weight="bold" fill="{ac}">{title}</text>'
            f'<text x="240" y="220" text-anchor="middle" font-family="sans-serif" font-size="20" '
            f'fill="#F8FAFC">{sub}</text>'
        )
    else:
        bg = color or "#ECEFF1"
        body = f'<rect width="{w}" height="{h}" fill="{bg}"/>'

    if label and p != "gameover":
        body += (
            f'<text x="240" y="60" text-anchor="middle" font-family="sans-serif" '
            f'font-size="28" font-weight="bold" fill="#FFFFFF" stroke="#000000" stroke-width="0.6">{_esc(label)}</text>'
        )
    if subtitle and p != "gameover":
        body += (
            f'<text x="240" y="92" text-anchor="middle" font-family="sans-serif" '
            f'font-size="16" fill="#F1F5F9">{_esc(subtitle)}</text>'
        )

    return _svg_wrap(w, h, body), w / 2, h / 2


def make_sprite_svg(
    preset: str = "circle",
    color: str | None = None,
    accent: str | None = None,
    size: int = 64,
    width: int | None = None,
    height: int | None = None,
    label: str = "",
) -> tuple[bytes, float, float]:
    """Generate a sprite costume SVG. Returns (svg_bytes, center_x, center_y)."""
    p = preset.lower()

    if p in ("circle", "ball"):
        w = h = width or size
        c = color or "#FF6B6B"
        ac = accent or "#FFFFFF"
        r = w * 0.44
        body = (
            f'<circle cx="{w/2}" cy="{h/2}" r="{r}" fill="{c}" stroke="#1E293B" stroke-width="3"/>'
            f'<circle cx="{w*0.38}" cy="{h*0.35}" r="{r*0.22}" fill="{ac}" opacity="0.55"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p in ("rect", "paddle"):
        w = width or int(size * 1.6)
        h = height or int(size * 0.45)
        c = color or "#8D6E63"
        ac = accent or "#5D4037"
        body = f'<rect x="2" y="2" width="{w-4}" height="{h-4}" rx="{min(w,h)*0.2}" fill="{c}" stroke="{ac}" stroke-width="3"/>'
        if label:
            body += f'<text x="{w/2}" y="{h/2+5}" text-anchor="middle" font-family="sans-serif" font-size="{max(10, int(h*0.45))}" font-weight="bold" fill="#FFFFFF">{_esc(label)}</text>'
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "basket":
        w = width or int(size * 1.6)
        h = height or int(size * 0.85)
        c = _esc(color or "#B87333")
        ac = _esc(accent or "#5D4037")
        rim_fill = _esc("#D4955A")
        hi = "#F3D2A6"
        rim_h = max(8, int(h * 0.22))
        top_y = max(4, int(h * 0.14))
        bot_y = h - 3
        top_lx, top_rx = w * 0.08, w * 0.92
        bot_lx, bot_rx = w * 0.18, w * 0.82
        rim_lx, rim_rx = w * 0.04, w * 0.96
        mid1_y = top_y + (bot_y - top_y) * 0.36
        mid2_y = top_y + (bot_y - top_y) * 0.68
        body = (
            f'<path d="M{top_lx:.1f},{top_y:.1f} L{top_rx:.1f},{top_y:.1f} '
            f'L{bot_rx:.1f},{bot_y - 4:.1f} Q{bot_rx - 2:.1f},{bot_y:.1f} {bot_rx - 8:.1f},{bot_y:.1f} '
            f'L{bot_lx + 8:.1f},{bot_y:.1f} Q{bot_lx + 2:.1f},{bot_y:.1f} {bot_lx:.1f},{bot_y - 4:.1f} Z" '
            f'fill="{c}" stroke="{ac}" stroke-width="2.5" stroke-linejoin="round"/>'
            f'<line x1="{top_lx + (bot_lx - top_lx) * 0.36:.1f}" y1="{mid1_y:.1f}" x2="{top_rx + (bot_rx - top_rx) * 0.36:.1f}" y2="{mid1_y:.1f}" stroke="{ac}" stroke-width="1.8" opacity="0.65"/>'
            f'<line x1="{top_lx + (bot_lx - top_lx) * 0.68:.1f}" y1="{mid2_y:.1f}" x2="{top_rx + (bot_rx - top_rx) * 0.68:.1f}" y2="{mid2_y:.1f}" stroke="{ac}" stroke-width="1.8" opacity="0.65"/>'
            f'<line x1="{w * 0.28:.1f}" y1="{top_y + rim_h * 0.5:.1f}" x2="{w * 0.32:.1f}" y2="{bot_y - 1:.1f}" stroke="{ac}" stroke-width="1.6" opacity="0.55"/>'
            f'<line x1="{w * 0.43:.1f}" y1="{top_y + rim_h * 0.5:.1f}" x2="{w * 0.44:.1f}" y2="{bot_y - 1:.1f}" stroke="{ac}" stroke-width="1.6" opacity="0.55"/>'
            f'<line x1="{w * 0.57:.1f}" y1="{top_y + rim_h * 0.5:.1f}" x2="{w * 0.56:.1f}" y2="{bot_y - 1:.1f}" stroke="{ac}" stroke-width="1.6" opacity="0.55"/>'
            f'<line x1="{w * 0.72:.1f}" y1="{top_y + rim_h * 0.5:.1f}" x2="{w * 0.68:.1f}" y2="{bot_y - 1:.1f}" stroke="{ac}" stroke-width="1.6" opacity="0.55"/>'
            f'<path d="M{w * 0.2:.1f},{mid1_y:.1f} L{w * 0.34:.1f},{bot_y - 2:.1f} M{w * 0.36:.1f},{top_y + rim_h * 0.5:.1f} L{w * 0.5:.1f},{bot_y - 2:.1f} '
            f'M{w * 0.52:.1f},{top_y + rim_h * 0.5:.1f} L{w * 0.66:.1f},{bot_y - 2:.1f} M{w * 0.68:.1f},{top_y + rim_h * 0.5:.1f} L{w * 0.78:.1f},{mid2_y:.1f}" '
            f'stroke="{hi}" stroke-width="1.2" opacity="0.35" stroke-linecap="round"/>'
            f'<rect x="{rim_lx:.1f}" y="{max(2, top_y - rim_h * 0.35):.1f}" width="{rim_rx - rim_lx:.1f}" height="{rim_h:.1f}" rx="6" fill="{rim_fill}" stroke="{ac}" stroke-width="2.5"/>'
            f'<line x1="{rim_lx + 8:.1f}" y1="{max(2, top_y - rim_h * 0.35) + rim_h * 0.3:.1f}" x2="{rim_rx - 8:.1f}" y2="{max(2, top_y - rim_h * 0.35) + rim_h * 0.3:.1f}" stroke="{hi}" stroke-width="2" stroke-linecap="round" opacity="0.7"/>'
        )
        if label:
            body += f'<text x="{w/2}" y="{(top_y + rim_h * 0.6 + bot_y) / 2 + 5:.1f}" text-anchor="middle" font-family="sans-serif" font-size="{max(10, int(h*0.28))}" font-weight="bold" fill="#FFFFFF">{_esc(label)}</text>'
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "button":
        w = width or 160
        h = height or 56
        c = _esc(color or "#4F46E5")
        ac = _esc(accent or "#FFFFFF")
        border = _esc(_darken_hex(color or "#4F46E5", 0.52))
        txt = _esc(label or "START")
        body = (
            f'<rect x="3" y="3" width="{w-6}" height="{h-6}" rx="16" fill="{c}" stroke="{border}" stroke-width="3"/>'
            f'<text x="{w/2}" y="{h/2+7}" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="bold" fill="{ac}">{txt}</text>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "pipe":
        w = width or 64
        h = max(160, height or 520)
        c = _esc(color or "#2ECC71")
        ac = _esc(accent or "#27AE60")
        gap = min(124, h // 2)
        top_h = max(24, (h - gap) // 2)
        bot_y = top_h + gap
        body = (
            f'<rect x="4" y="0" width="{w-8}" height="{top_h}" fill="{c}" stroke="#145A32" stroke-width="3"/>'
            f'<rect x="0" y="{top_h-22}" width="{w}" height="22" rx="4" fill="{ac}" stroke="#145A32" stroke-width="3"/>'
            f'<rect x="4" y="{bot_y}" width="{w-8}" height="{max(22, h-bot_y)}" fill="{c}" stroke="#145A32" stroke-width="3"/>'
            f'<rect x="0" y="{bot_y}" width="{w}" height="22" rx="4" fill="{ac}" stroke="#145A32" stroke-width="3"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p in ("star", "starfish"):
        w = h = size
        c = color or ("#FFD54F" if p == "star" else "#FF7043")
        stroke = "#B45309" if p == "star" else "#BF360C"
        cx, cy = w / 2, h / 2
        outer, inner = w * 0.45, w * 0.2
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            r = outer if i % 2 == 0 else inner
            pts.append(f"{cx + r * math.cos(ang):.1f},{cy + r * math.sin(ang):.1f}")
        body = f'<polygon points="{" ".join(pts)}" fill="{c}" stroke="{stroke}" stroke-width="2.5" stroke-linejoin="round"/>'
        if p == "starfish":
            body += (
                f'<circle cx="{cx-5}" cy="{cy-2}" r="2.2" fill="#1E293B"/>'
                f'<circle cx="{cx+5}" cy="{cy-2}" r="2.2" fill="#1E293B"/>'
                f'<path d="M{cx-4},{cy+5} Q{cx},{cy+9} {cx+4},{cy+5}" fill="none" stroke="#1E293B" stroke-width="1.8"/>'
            )
        return _svg_wrap(w, h, body), cx, cy

    if p == "apple":
        w = h = size
        c = color or "#EF4444"
        body = (
            f'<path d="M{w*0.5},{h*0.24} Q{w*0.54},{h*0.1} {w*0.62},{h*0.12}" fill="none" stroke="#795548" stroke-width="3.5" stroke-linecap="round"/>'
            f'<ellipse cx="{w*0.63}" cy="{h*0.18}" rx="{w*0.12}" ry="{h*0.07}" fill="#4CAF50" transform="rotate(-25 {w*0.63} {h*0.18})"/>'
            f'<circle cx="{w*0.5}" cy="{h*0.56}" r="{w*0.33}" fill="{c}" stroke="#991B1B" stroke-width="2.5"/>'
            f'<ellipse cx="{w*0.38}" cy="{h*0.44}" rx="{w*0.07}" ry="{h*0.11}" fill="#FFFFFF" opacity="0.45"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "banana":
        w = h = size
        c = _esc(color or "#FACC15")
        body = (
            f'<path d="M{w*0.72:.1f},{h*0.14:.1f} L{w*0.80:.1f},{h*0.18:.1f} L{w*0.76:.1f},{h*0.26:.1f} L{w*0.68:.1f},{h*0.22:.1f} Z" '
            f'fill="#78350F" stroke="#451A03" stroke-width="1.4" stroke-linejoin="round"/>'
            f'<path d="M{w*0.72:.1f},{h*0.21:.1f} '
            f'C{w*0.88:.1f},{h*0.44:.1f} {w*0.80:.1f},{h*0.78:.1f} {w*0.46:.1f},{h*0.86:.1f} '
            f'C{w*0.28:.1f},{h*0.90:.1f} {w*0.14:.1f},{h*0.82:.1f} {w*0.12:.1f},{h*0.73:.1f} '
            f'C{w*0.18:.1f},{h*0.66:.1f} {w*0.30:.1f},{h*0.66:.1f} {w*0.42:.1f},{h*0.61:.1f} '
            f'C{w*0.58:.1f},{h*0.54:.1f} {w*0.66:.1f},{h*0.38:.1f} {w*0.65:.1f},{h*0.23:.1f} Z" '
            f'fill="{c}" stroke="#A16207" stroke-width="2.5" stroke-linejoin="round"/>'
            f'<path d="M{w*0.68:.1f},{h*0.30:.1f} C{w*0.78:.1f},{h*0.49:.1f} {w*0.70:.1f},{h*0.73:.1f} {w*0.44:.1f},{h*0.79:.1f} '
            f'C{w*0.33:.1f},{h*0.81:.1f} {w*0.23:.1f},{h*0.78:.1f} {w*0.19:.1f},{h*0.74:.1f}" '
            f'fill="none" stroke="#FEF08A" stroke-width="{max(2.0, w*0.055):.1f}" stroke-linecap="round" opacity="0.8"/>'
            f'<circle cx="{w*0.12:.1f}" cy="{h*0.74:.1f}" r="{max(2.0, w*0.04):.1f}" fill="#78350F"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "bird":
        w = h = size
        c = color or "#FBBF24"
        ac = accent or "#F97316"
        body = (
            f'<ellipse cx="{w*0.48}" cy="{h*0.5}" rx="{w*0.34}" ry="{h*0.27}" fill="{c}" stroke="#92400E" stroke-width="2.5"/>'
            f'<ellipse cx="{w*0.4}" cy="{h*0.56}" rx="{w*0.18}" ry="{h*0.12}" fill="#FEF08A" stroke="#92400E" stroke-width="2"/>'
            f'<circle cx="{w*0.62}" cy="{h*0.42}" r="{w*0.11}" fill="#FFFFFF" stroke="#1E293B" stroke-width="2"/>'
            f'<circle cx="{w*0.65}" cy="{h*0.42}" r="{w*0.05}" fill="#1E293B"/>'
            f'<polygon points="{w*0.76},{h*0.47} {w*0.95},{h*0.53} {w*0.76},{h*0.59}" fill="{ac}" stroke="#9A3412" stroke-width="1.8"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "fish":
        w = int(size * 1.2)
        h = size
        c = color or "#38BDF8"
        ac = accent or "#0284C7"
        body = (
            f'<polygon points="{w*0.12},{h*0.3} {w*0.35},{h*0.5} {w*0.12},{h*0.7}" fill="{ac}" stroke="#0C4A6E" stroke-width="2"/>'
            f'<ellipse cx="{w*0.56}" cy="{h*0.5}" rx="{w*0.32}" ry="{h*0.26}" fill="{c}" stroke="#0C4A6E" stroke-width="2.5"/>'
            f'<circle cx="{w*0.72}" cy="{h*0.44}" r="{h*0.07}" fill="#FFFFFF"/>'
            f'<circle cx="{w*0.74}" cy="{h*0.44}" r="{h*0.035}" fill="#0F172A"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "shark":
        w = int(size * 1.5)
        h = size
        c = color or "#64748B"
        ac = accent or "#E2E8F0"
        body = (
            f'<polygon points="{w*0.08},{h*0.28} {w*0.28},{h*0.5} {w*0.08},{h*0.72}" fill="{c}" stroke="#1E293B" stroke-width="2"/>'
            f'<polygon points="{w*0.45},{h*0.28} {w*0.56},{h*0.08} {w*0.64},{h*0.3}" fill="{c}" stroke="#1E293B" stroke-width="2"/>'
            f'<ellipse cx="{w*0.55}" cy="{h*0.52}" rx="{w*0.36}" ry="{h*0.22}" fill="{c}" stroke="#1E293B" stroke-width="2.5"/>'
            f'<ellipse cx="{w*0.58}" cy="{h*0.6}" rx="{w*0.28}" ry="{h*0.1}" fill="{ac}"/>'
            f'<circle cx="{w*0.75}" cy="{h*0.46}" r="{h*0.05}" fill="#0F172A"/>'
            f'<polygon points="{w*0.76},{h*0.58} {w*0.81},{h*0.64} {w*0.84},{h*0.58}" fill="#FFFFFF"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "octopus":
        w = h = size
        c = color or "#A855F7"
        body = (
            f'<circle cx="{w*0.5}" cy="{h*0.38}" r="{w*0.3}" fill="{c}" stroke="#581C87" stroke-width="2.5"/>'
            f'<path d="M{w*0.26},{h*0.6} Q{w*0.2},{h*0.85} {w*0.3},{h*0.88} M{w*0.42},{h*0.64} Q{w*0.4},{h*0.9} {w*0.46},{h*0.9} '
            f'M{w*0.58},{h*0.64} Q{w*0.6},{h*0.9} {w*0.54},{h*0.9} M{w*0.74},{h*0.6} Q{w*0.8},{h*0.85} {w*0.7},{h*0.88}" '
            f'fill="none" stroke="{c}" stroke-width="7" stroke-linecap="round"/>'
            f'<circle cx="{w*0.4}" cy="{h*0.38}" r="{w*0.06}" fill="#FFFFFF"/>'
            f'<circle cx="{w*0.4}" cy="{h*0.38}" r="{w*0.03}" fill="#1E293B"/>'
            f'<circle cx="{w*0.6}" cy="{h*0.38}" r="{w*0.06}" fill="#FFFFFF"/>'
            f'<circle cx="{w*0.6}" cy="{h*0.38}" r="{w*0.03}" fill="#1E293B"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "cat":
        w = h = size
        c = color or "#FB923C"
        body = (
            f'<polygon points="{w*0.24},{h*0.36} {w*0.22},{h*0.12} {w*0.42},{h*0.26}" fill="{c}" stroke="#9A3412" stroke-width="2"/>'
            f'<polygon points="{w*0.76},{h*0.36} {w*0.78},{h*0.12} {w*0.58},{h*0.26}" fill="{c}" stroke="#9A3412" stroke-width="2"/>'
            f'<circle cx="{w*0.5}" cy="{h*0.52}" r="{w*0.32}" fill="{c}" stroke="#9A3412" stroke-width="2.5"/>'
            f'<circle cx="{w*0.38}" cy="{h*0.48}" r="{w*0.06}" fill="#FFFFFF"/>'
            f'<circle cx="{w*0.39}" cy="{h*0.48}" r="{w*0.03}" fill="#1E293B"/>'
            f'<circle cx="{w*0.62}" cy="{h*0.48}" r="{w*0.06}" fill="#FFFFFF"/>'
            f'<circle cx="{w*0.61}" cy="{h*0.48}" r="{w*0.03}" fill="#1E293B"/>'
            f'<polygon points="{w*0.46},{h*0.56} {w*0.54},{h*0.56} {w*0.5},{h*0.61}" fill="#F43F5E"/>'
            f'<path d="M{w*0.42},{h*0.66} Q{w*0.5},{h*0.72} {w*0.58},{h*0.66}" fill="none" stroke="#1E293B" stroke-width="2"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "mole":
        w = h = size
        c = color or "#8D6E63"
        body = (
            f'<ellipse cx="{w*0.5}" cy="{h*0.78}" rx="{w*0.44}" ry="{h*0.14}" fill="#5D4037"/>'
            f'<path d="M{w*0.2},{h*0.78} L{w*0.2},{h*0.44} A{w*0.3},{w*0.3} 0 0 1 {w*0.8},{h*0.44} L{w*0.8},{h*0.78} Z" fill="{c}" stroke="#3E2723" stroke-width="2.5"/>'
            f'<circle cx="{w*0.38}" cy="{h*0.44}" r="{w*0.055}" fill="#1E293B"/>'
            f'<circle cx="{w*0.62}" cy="{h*0.44}" r="{w*0.055}" fill="#1E293B"/>'
            f'<ellipse cx="{w*0.5}" cy="{h*0.56}" rx="{w*0.11}" ry="{h*0.07}" fill="#F48FB1" stroke="#3E2723" stroke-width="1.5"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "heart":
        w = h = size
        c = color or "#F43F5E"
        body = (
            f'<path d="M{w*0.5},{h*0.86} C{w*0.12},{h*0.58} {w*0.08},{h*0.22} {w*0.32},{h*0.2} '
            f'C{w*0.44},{h*0.19} {w*0.5},{h*0.3} {w*0.5},{h*0.34} C{w*0.5},{h*0.3} {w*0.56},{h*0.19} {w*0.68},{h*0.2} '
            f'C{w*0.92},{h*0.22} {w*0.88},{h*0.58} {w*0.5},{h*0.86} Z" fill="{c}" stroke="#9F1239" stroke-width="2.5"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "coin":
        w = h = size
        c = color or "#FACC15"
        body = (
            f'<circle cx="{w/2}" cy="{h/2}" r="{w*0.4}" fill="{c}" stroke="#B45309" stroke-width="3"/>'
            f'<circle cx="{w/2}" cy="{h/2}" r="{w*0.28}" fill="none" stroke="#FEF08A" stroke-width="2.5"/>'
            f'<text x="{w/2}" y="{h*0.58}" text-anchor="middle" font-family="sans-serif" font-size="{int(w*0.34)}" font-weight="bold" fill="#92400E">$</text>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "rocket":
        w = h = size
        c = color or "#E2E8F0"
        ac = accent or "#EF4444"
        body = (
            f'<polygon points="{w*0.2},{h*0.5} {w*0.05},{h*0.38} {w*0.12},{h*0.5} {w*0.05},{h*0.62}" fill="#F97316"/>'
            f'<polygon points="{w*0.22},{h*0.34} {w*0.38},{h*0.34} {w*0.18},{h*0.2}" fill="{ac}"/>'
            f'<polygon points="{w*0.22},{h*0.66} {w*0.38},{h*0.66} {w*0.18},{h*0.8}" fill="{ac}"/>'
            f'<path d="M{w*0.18},{h*0.34} L{w*0.62},{h*0.34} Q{w*0.92},{h*0.5} {w*0.62},{h*0.66} L{w*0.18},{h*0.66} Z" fill="{c}" stroke="#334155" stroke-width="2.5"/>'
            f'<circle cx="{w*0.54}" cy="{h*0.5}" r="{h*0.1}" fill="#38BDF8" stroke="#0C4A6E" stroke-width="2"/>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "arrow":
        w = h = size
        c = color or "#22C55E"
        body = f'<polygon points="{w*0.12},{h*0.34} {w*0.56},{h*0.34} {w*0.56},{h*0.16} {w*0.9},{h*0.5} {w*0.56},{h*0.84} {w*0.56},{h*0.66} {w*0.12},{h*0.66}" fill="{c}" stroke="#14532D" stroke-width="2.5"/>'
        return _svg_wrap(w, h, body), w / 2, h / 2

    if p == "text_badge":
        txt = _esc(label or "WIN!")
        raw_color = color or "#10B981"
        c = _esc(raw_color)
        border = _esc(accent or _darken_hex(raw_color, 0.55))
        w = width or max(140, len(label or "WIN!") * 24 + 44)
        h = height or 60
        body = (
            f'<rect x="3" y="3" width="{w-6}" height="{h-6}" rx="18" fill="{c}" stroke="{border}" stroke-width="3"/>'
            f'<text x="{w/2}" y="{h/2+8}" text-anchor="middle" font-family="sans-serif" font-size="26" font-weight="bold" fill="#FFFFFF">{txt}</text>'
        )
        return _svg_wrap(w, h, body), w / 2, h / 2

    # Fallback: rounded circle
    return make_sprite_svg("circle", color=color or "#3B82F6", accent=accent, size=size)


BACKDROP_PRESETS = ("blank", "sky", "night", "underwater", "grass", "grid", "space", "gameover")
SPRITE_PRESETS = (
    "circle", "ball", "rect", "paddle", "basket", "button", "pipe",
    "star", "starfish", "apple", "banana", "bird", "fish", "shark",
    "octopus", "cat", "mole", "heart", "coin", "rocket", "arrow", "text_badge",
)


# ---------------------------------------------------------------------------
# Pure-Python WAV Synthesizer (22050 Hz, 16-bit mono PCM)
# ---------------------------------------------------------------------------

SAMPLE_RATE = 22050


def _wave_bytes(samples: list[float], sample_rate: int = SAMPLE_RATE) -> bytes:
    if sample_rate <= 0:
        raise ValueError(f"sample_rate must be positive, got {sample_rate}")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for s in samples:
            if not math.isfinite(s):
                s = 0.0
            clamped = max(-1.0, min(1.0, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def synth_tone(
    freq_start: float,
    freq_end: float | None = None,
    duration: float = 0.15,
    waveform: str = "sine",
    volume: float = 0.45,
    sample_rate: int = SAMPLE_RATE,
) -> bytes:
    """Synthesize a single tone with smooth attack/release envelope."""
    if sample_rate <= 0:
        raise ValueError(f"sample_rate must be positive, got {sample_rate}")
    end_f = freq_start if freq_end is None else freq_end
    n = max(1, int(sample_rate * duration))
    phase = 0.0
    samples: list[float] = []
    rng = random.Random(1337)
    attack = min(int(sample_rate * 0.008), max(1, n // 6))
    release = min(int(sample_rate * 0.03), max(1, n // 3))

    for i in range(n):
        t = i / n
        freq = freq_start + (end_f - freq_start) * t
        phase += 2.0 * math.pi * freq / sample_rate
        if waveform == "square":
            raw = 1.0 if math.sin(phase) >= 0 else -1.0
        elif waveform == "triangle":
            raw = (2.0 / math.pi) * math.asin(math.sin(phase))
        elif waveform == "noise":
            raw = rng.uniform(-1.0, 1.0)
        else:
            raw = math.sin(phase)

        env = 1.0
        if i < attack:
            env = i / attack
        elif i > n - release:
            env = max(0.0, (n - i) / release)
        samples.append(raw * volume * env)

    return _wave_bytes(samples, sample_rate)


def synth_melody(
    notes: list[tuple[float, float]],
    waveform: str = "triangle",
    volume: float = 0.4,
    sample_rate: int = SAMPLE_RATE,
) -> bytes:
    """Synthesize a sequence of (freq_hz, duration_sec) notes (freq=0 for rest)."""
    if sample_rate <= 0:
        raise ValueError(f"sample_rate must be positive, got {sample_rate}")
    all_samples: list[float] = []
    rng = random.Random(1337)
    for freq, dur in notes:
        n = max(1, int(sample_rate * dur))
        if freq <= 0:
            all_samples.extend([0.0] * n)
            continue
        attack = min(int(sample_rate * 0.006), max(1, n // 6))
        release = min(int(sample_rate * 0.025), max(1, n // 3))
        phase = 0.0
        for i in range(n):
            phase += 2.0 * math.pi * freq / sample_rate
            if waveform == "square":
                raw = 1.0 if math.sin(phase) >= 0 else -1.0
            elif waveform == "triangle":
                raw = (2.0 / math.pi) * math.asin(math.sin(phase))
            elif waveform == "noise":
                raw = rng.uniform(-1.0, 1.0)
            else:
                raw = math.sin(phase)
            env = 1.0
            if i < attack:
                env = i / attack
            elif i > n - release:
                env = max(0.0, (n - i) / release)
            all_samples.append(raw * volume * env)
    return _wave_bytes(all_samples, sample_rate)


SOUND_PRESETS = ("pop", "jump", "coin", "hit", "gameover", "win", "laser", "click", "splash", "meow")


def make_sound_preset(preset: str = "pop") -> bytes:
    p = preset.lower()
    if p == "pop":
        return synth_tone(520, 180, 0.07, "sine", 0.5)
    if p == "jump":
        return synth_tone(240, 620, 0.14, "square", 0.25)
    if p == "coin":
        return synth_melody([(987.77, 0.065), (1318.51, 0.14)], "triangle", 0.42)
    if p == "hit":
        return synth_tone(180, 60, 0.16, "noise", 0.4)
    if p == "gameover":
        return synth_melody([(392.0, 0.15), (349.23, 0.15), (329.63, 0.15), (261.63, 0.35)], "triangle", 0.4)
    if p == "win":
        return synth_melody([(523.25, 0.1), (659.25, 0.1), (783.99, 0.1), (1046.5, 0.28)], "triangle", 0.42)
    if p == "laser":
        return synth_tone(1100, 180, 0.15, "square", 0.22)
    if p == "click":
        return synth_tone(880, 440, 0.035, "sine", 0.45)
    if p == "splash":
        return synth_tone(420, 120, 0.22, "noise", 0.3)
    if p == "meow":
        return synth_melody([(520, 0.09), (660, 0.12), (460, 0.16)], "sine", 0.4)
    return synth_tone(440, 440, 0.1, "sine", 0.4)


def wav_info(wav_bytes: bytes) -> tuple[int, int]:
    """Return (sample_rate, sample_count) from WAV bytes, or fallback defaults."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            return wf.getframerate(), wf.getnframes()
    except Exception:
        return SAMPLE_RATE, 0


# ---------------------------------------------------------------------------
# Local .sb3 Asset Catalog & Extraction
# ---------------------------------------------------------------------------

def list_assets(sb3_path: str | Path) -> list[dict[str, Any]]:
    """List all costumes and sounds declared in an .sb3 file."""
    path = Path(sb3_path)
    out: list[dict[str, Any]] = []
    with zipfile.ZipFile(path, "r") as zf:
        project = json.loads(zf.read("project.json").decode("utf-8"))
        info_map = {zi.filename: zi.file_size for zi in zf.infolist()}
        for t in project.get("targets", []):
            tname = t.get("name", "?")
            for kind, key in (("costume", "costumes"), ("sound", "sounds")):
                for a in t.get(key, []):
                    md5ext = a.get("md5ext") or f"{a.get('assetId')}.{a.get('dataFormat')}"
                    out.append({
                        "file": str(path),
                        "target": tname,
                        "kind": kind,
                        "name": a.get("name", ""),
                        "format": a.get("dataFormat", ""),
                        "md5ext": md5ext,
                        "size": info_map.get(md5ext, 0),
                    })
    return out


def search_assets(root_dir: str | Path, query: str) -> list[dict[str, Any]]:
    """Search costumes/sounds across all .sb3 files under root_dir."""
    q = query.lower()
    matches: list[dict[str, Any]] = []
    for root, _, files in os.walk(root_dir):
        for fn in sorted(files):
            if not fn.lower().endswith(".sb3"):
                continue
            fp = Path(root) / fn
            try:
                for item in list_assets(fp):
                    if (
                        q in item["name"].lower()
                        or q in item["target"].lower()
                        or q in fn.lower()
                    ):
                        matches.append(item)
            except Exception:
                continue
    return matches


def extract_asset(
    sb3_path: str | Path,
    asset_name_or_md5: str,
    target_name: str | None = None,
    kind: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Extract (metadata_dict, raw_bytes) of a matching costume or sound from an .sb3."""
    with zipfile.ZipFile(sb3_path, "r") as zf:
        available = set(zf.namelist())
        project = json.loads(zf.read("project.json").decode("utf-8"))
        for t in project.get("targets", []):
            if target_name and t.get("name") != target_name:
                continue
            keys = ("costumes", "sounds") if kind is None else (f"{kind}s",)
            for k in keys:
                for a in t.get(k, []):
                    if (
                        a.get("name") == asset_name_or_md5
                        or a.get("assetId") == asset_name_or_md5
                        or a.get("md5ext") == asset_name_or_md5
                    ):
                        expected = f"{a.get('assetId')}.{a.get('dataFormat')}"
                        md5ext = a.get("md5ext") or expected
                        if md5ext not in available and expected in available:
                            md5ext = expected
                        data = zf.read(md5ext)
                        meta = {mk: mv for mk, mv in a.items() if mk != "assetUrl"}
                        meta["md5ext"] = md5ext
                        return meta, data
    raise KeyError(f"Asset {asset_name_or_md5!r} not found in {sb3_path}")


_WIN_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})


def _safe_filename_part(s: str, default: str = "item") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", str(s)).strip(" .")
    if not cleaned:
        cleaned = default
    if cleaned.upper() in _WIN_RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned


def extract_all_assets(sb3_path: str | Path, out_dir: str | Path) -> list[Path]:
    """Extract all assets from an .sb3 into out_dir with unique human-readable filenames."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    used_names: set[str] = set()
    with zipfile.ZipFile(sb3_path, "r") as zf:
        available = set(zf.namelist())
        project = json.loads(zf.read("project.json").decode("utf-8"))
        for t in project.get("targets", []):
            tname = _safe_filename_part(t.get("name", "target"), "target")
            for key in ("costumes", "sounds"):
                for a in t.get(key, []):
                    aname = _safe_filename_part(a.get("name", "asset"), "asset")
                    ext = _safe_filename_part(a.get("dataFormat", "bin"), "bin")
                    expected = f"{a.get('assetId')}.{a.get('dataFormat')}"
                    md5ext = a.get("md5ext") or expected
                    if md5ext not in available and expected in available:
                        md5ext = expected
                    if md5ext not in available:
                        continue
                    stem = f"{tname}__{aname}"
                    candidate = f"{stem}.{ext}"
                    n = 2
                    while candidate.lower() in used_names:
                        candidate = f"{stem}_{n}.{ext}"
                        n += 1
                    used_names.add(candidate.lower())
                    dest = out / candidate
                    dest.write_bytes(zf.read(md5ext))
                    saved.append(dest)
    return saved
