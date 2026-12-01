#!/usr/bin/env python3
"""Sony Sound Connect Desktop — Native GTK 3 Linux controller for Sony ULT WEAR & MDR v2 headphones.

Includes:
- Live Bluetooth MDR v2 control & push notifications
- PipeWire Bluetooth codec & profile switcher (SBC-XQ, LDAC, AAC, SBC, HFP/mSBC)
- Unlimited local Sound Profiles (EQ + ULT + ANC + DSEE)
- Auto-Ambient mode during active calls / microphone usage
- 1-click Multipoint source switching & NC/AMB button cycle config
- Desktop battery notifications (notify-send) & Global Hotkey CLI
- Agent Mode: local Unix-socket live RPC API with toggle & real-time activity log
"""

from __future__ import annotations

import datetime
import math
import os
import signal
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator
except Exception:
    AppIndicator = None

from agent_server import AgentControlServer
from desktop_integration import (
    AudioProfile,
    get_audio_profiles,
    is_call_or_mic_active,
    load_config,
    save_config,
    send_notification,
    set_audio_profile,
)
from mdr_protocol import (
    EQ_PRESET_NAMES,
    NC_AMB_TOGGLE_MODES,
    ULT_MODE_NAMES,
    VOICE_GUIDANCE_LANGUAGES,
    HeadphoneState,
    SonyMdrClient,
    discover_sony_devices,
)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(APP_DIR, "icon.svg")
CTL_PATH = os.path.join(APP_DIR, "ctl")

APP_CSS = """
window, .main-bg {
    background-color: #0B0D13;
    color: #EEF2F8;
    font-family: "Noto Sans", sans-serif;
}

headerbar {
    background-color: #10131C;
    background-image: linear-gradient(180deg, #141824 0%, #10131C 100%);
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
    box-shadow: none;
    color: #F3F5F8;
    padding: 4px 8px;
}

headerbar .title {
    font-size: 14px;
    font-weight: 700;
    color: #F8FAFC;
}

headerbar .subtitle {
    font-size: 11px;
    color: #8A97B0;
}

.card {
    background-color: transparent;
    background-image: linear-gradient(180deg, #161B26 0%, #121620 100%);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 16px;
    padding: 16px 18px;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.30);
}

.hero-card {
    background-color: transparent;
    background-image: linear-gradient(135deg, #192236 0%, #131824 58%, #201836 100%);
    border: 1px solid rgba(110, 145, 255, 0.22);
    border-radius: 18px;
    padding: 18px 20px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.42);
}

.sub-panel {
    background-color: rgba(9, 12, 18, 0.55);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
    padding: 12px 14px;
}

.row-divider {
    background-color: rgba(255, 255, 255, 0.06);
    min-height: 1px;
    margin: 2px 0;
}

.section-accent {
    background-color: transparent;
    background-image: linear-gradient(180deg, #38BDF8, #6366F1);
    border-radius: 999px;
    min-width: 3px;
    min-height: 13px;
}

.section-title {
    font-size: 12px;
    font-weight: 800;
    color: #9FB0CC;
    letter-spacing: 0.9px;
}

.hero-title {
    font-size: 21px;
    font-weight: 800;
    color: #FFFFFF;
}

.hero-sub {
    font-size: 12px;
    color: #94A3B8;
}

.status-dot {
    min-width: 9px;
    min-height: 9px;
    border-radius: 999px;
}

.dot-online {
    background-color: #34D399;
    box-shadow: 0 0 8px rgba(52, 211, 153, 0.75);
}

.dot-offline {
    background-color: #64748B;
}

.pill-badge {
    background-color: rgba(28, 35, 51, 0.9);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px;
    padding: 4px 11px;
    font-size: 11px;
    font-weight: 700;
    color: #DDE5F4;
}

.pill-battery-ok {
    background-color: #132C23;
    border-color: #215B44;
    color: #6EE7B7;
}

.pill-battery-low {
    background-color: #361C1E;
    border-color: #6B2A30;
    color: #FF8A93;
}

.pill-codec {
    background-color: #16233B;
    border-color: #2B4575;
    color: #7DB8FF;
}

.pill-ult {
    background-color: transparent;
    background-image: linear-gradient(90deg, #251B47, #143347);
    border-color: #5C47B8;
    color: #C4B5FD;
}

.pill-agent-on {
    background-color: #122B26;
    border-color: #1F6F5B;
    color: #5CE6BE;
}

.pill-agent-off {
    background-color: #222631;
    border-color: #393F50;
    color: #8892A8;
}

.nav-rail {
    background-color: #131722;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 13px;
    padding: 4px;
}

stackswitcher button {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 9px;
    color: #93A0B8;
    font-size: 12px;
    font-weight: 700;
    padding: 7px 13px;
    box-shadow: none;
    transition: all 140ms ease;
}

stackswitcher button:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #E2E8F0;
}

stackswitcher button:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #2B3958, #202A42);
    border: 1px solid rgba(120, 160, 255, 0.28);
    color: #FFFFFF;
}

.seg-group {
    background-color: #0E1118;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 12px;
    padding: 4px;
}

.seg-btn {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 9px;
    color: #9FB0C8;
    font-weight: 600;
    padding: 9px 12px;
    box-shadow: none;
    transition: all 140ms ease;
}

.seg-btn:hover {
    background-color: rgba(255, 255, 255, 0.06);
    color: #FFFFFF;
}

.seg-btn:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #2563EB);
    border-color: #60A5FA;
    color: #FFFFFF;
    box-shadow: 0 2px 10px rgba(59, 130, 246, 0.35);
}

.ult-btn {
    background-color: #191E2B;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    color: #B4C0D6;
    font-weight: 700;
    padding: 12px 14px;
    box-shadow: none;
    transition: all 140ms ease;
}

.ult-btn:hover {
    background-color: #232A3C;
    border-color: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
}

.ult-btn-1:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #0284C7, #2563EB);
    border-color: #38BDF8;
    color: #FFFFFF;
    box-shadow: 0 4px 14px rgba(14, 165, 233, 0.35);
}

.ult-btn-2:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #7C3AED, #EC4899);
    border-color: #D946EF;
    color: #FFFFFF;
    box-shadow: 0 4px 14px rgba(217, 70, 239, 0.35);
}

.ult-btn-off:checked {
    background-color: #2D3548;
    background-image: none;
    border-color: #526080;
    color: #FFFFFF;
}

.action-btn {
    background-color: #1F2533;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    color: #E2E8F0;
    padding: 7px 12px;
    font-weight: 600;
    box-shadow: none;
    transition: all 120ms ease;
}

.action-btn:hover {
    background-color: #283042;
    border-color: rgba(255, 255, 255, 0.18);
    color: #FFFFFF;
}

.primary-btn {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #2563EB);
    border: 1px solid #60A5FA;
    border-radius: 10px;
    color: #FFFFFF;
    padding: 7px 14px;
    font-weight: 700;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.32);
    transition: all 120ms ease;
}

.primary-btn:hover {
    background-image: linear-gradient(135deg, #60A5FA, #3B82F6);
}

.connect-btn-connected {
    background-color: #132B23;
    background-image: none;
    border: 1px solid #246B54;
    border-radius: 10px;
    color: #6EE7B7;
    padding: 7px 14px;
    font-weight: 700;
    box-shadow: none;
}

.connect-btn-connected:hover {
    background-color: #19392E;
}

.connect-btn-disconnected {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #2563EB);
    border: 1px solid #60A5FA;
    border-radius: 10px;
    color: #FFFFFF;
    padding: 7px 14px;
    font-weight: 700;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35);
}

.connect-btn-disconnected:hover {
    background-image: linear-gradient(135deg, #60A5FA, #3B82F6);
}

.transport-btn {
    background-color: #1F2533;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    color: #E2E8F0;
    min-width: 44px;
    padding: 8px 14px;
    font-weight: 700;
    box-shadow: none;
}

.transport-btn:hover {
    background-color: #2B3347;
    border-color: rgba(255, 255, 255, 0.20);
    color: #FFFFFF;
}

.transport-btn-main {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #2563EB);
    border-color: #60A5FA;
    color: #FFFFFF;
    box-shadow: 0 2px 10px rgba(37, 99, 235, 0.35);
}

.transport-btn-main:hover {
    background-image: linear-gradient(135deg, #60A5FA, #3B82F6);
}

.danger-btn {
    background-color: #2E171B;
    background-image: none;
    border: 1px solid #632832;
    border-radius: 10px;
    color: #FF8E9B;
    padding: 7px 12px;
    font-weight: 700;
    box-shadow: none;
}

.danger-btn:hover {
    background-color: #411E24;
    border-color: #883542;
}

scale trough {
    background-color: #1E2433;
    border-radius: 999px;
    min-height: 7px;
    min-width: 7px;
}

scale.horizontal highlight {
    background-color: transparent;
    background-image: linear-gradient(90deg, #38BDF8, #6366F1);
    border-radius: 999px;
}

scale.vertical highlight {
    background-color: transparent;
    background-image: linear-gradient(180deg, #38BDF8, #6366F1);
    border-radius: 999px;
}

scale slider {
    background-color: #F8FAFC;
    background-image: none;
    border: 2px solid #60A5FA;
    border-radius: 999px;
    min-width: 16px;
    min-height: 16px;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.55);
}

scale slider:hover {
    border-color: #93C5FD;
}

switch {
    background-color: #222938;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 999px;
    min-width: 44px;
    min-height: 24px;
}

switch:checked {
    background-color: transparent;
    background-image: linear-gradient(90deg, #3B82F6, #6366F1);
    border-color: #60A5FA;
}

switch slider {
    background-color: #F8FAFC;
    background-image: none;
    border-radius: 999px;
    min-width: 18px;
    min-height: 18px;
    margin: 2px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.45);
}

combobox button {
    background-color: #1C2230;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    color: #F0F4FA;
    padding: 6px 10px;
    box-shadow: none;
}

combobox button:hover {
    background-color: #242C3D;
    border-color: rgba(255, 255, 255, 0.20);
}

scrollbar slider {
    background-color: rgba(148, 163, 184, 0.25);
    border-radius: 999px;
    min-width: 6px;
    min-height: 24px;
    border: none;
}

scrollbar slider:hover {
    background-color: rgba(148, 163, 184, 0.45);
}

.row-title {
    font-size: 13.5px;
    font-weight: 600;
    color: #EEF2F8;
}

.row-sub {
    font-size: 11.5px;
    color: #8796AF;
}

.eq-val {
    font-size: 11.5px;
    font-weight: 700;
    color: #8FB8FF;
}

.eq-freq {
    font-size: 11px;
    font-weight: 600;
    color: #9AA6BC;
}

.device-row {
    background-color: #1A202D;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 12px;
    padding: 11px 13px;
}

.device-row-connected {
    border-color: rgba(52, 211, 153, 0.35);
    background-image: linear-gradient(90deg, rgba(16, 185, 129, 0.08) 0%, #1A202D 45%);
}

.agent-log {
    background-color: #090C12;
    color: #B8C7E0;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 10px;
}

.mono-box {
    background-color: #0D111A;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
    padding: 7px 11px;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 11px;
    color: #8FB4FF;
}

.status-bar {
    background-color: #0F121A;
    border-top: 1px solid rgba(255, 255, 255, 0.07);
    padding: 6px 14px;
}

.status-text {
    font-size: 12px;
    color: #8B97AE;
}
"""


def _draw_rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


class HeadphoneHeroVisual(Gtk.DrawingArea):
    """Stylized Sony ULT WEAR hardware illustration with reactive ambient glow."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(88, 82)
        self.connected: bool = False
        self.ult_mode: int = 0
        self.anc_on: bool = False
        self.anc_mode: int = 0
        self.connect("draw", self._on_draw)

    def update_state(self, connected: bool, ult_mode: int, anc_on: bool, anc_mode: int) -> None:
        self.connected = connected
        self.ult_mode = ult_mode
        self.anc_on = anc_on
        self.anc_mode = anc_mode
        self.queue_draw()

    def _accent_colors(self) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
        if not self.connected:
            return (0.39, 0.45, 0.55), (0.28, 0.33, 0.42)
        if self.ult_mode == 2:
            return (0.66, 0.33, 0.97), (0.93, 0.28, 0.60)
        if self.ult_mode == 1:
            return (0.05, 0.65, 0.91), (0.23, 0.51, 0.96)
        if self.anc_on and self.anc_mode == 0:
            return (0.23, 0.51, 0.96), (0.38, 0.65, 0.98)
        if self.anc_on and self.anc_mode == 1:
            return (0.06, 0.73, 0.51), (0.20, 0.83, 0.60)
        return (0.45, 0.55, 0.72), (0.35, 0.44, 0.60)

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        cx = w / 2.0
        cy = h / 2.0 + 2.0
        c1, c2 = self._accent_colors()

        # Ambient radial glow
        glow_r = min(w, h) * 0.56
        glow = cairo.RadialGradient(cx, cy, 4.0, cx, cy, glow_r)
        alpha_main = 0.34 if self.connected else 0.14
        glow.add_color_stop_rgba(0.0, c1[0], c1[1], c1[2], alpha_main)
        glow.add_color_stop_rgba(0.55, c2[0], c2[1], c2[2], alpha_main * 0.45)
        glow.add_color_stop_rgba(1.0, c2[0], c2[1], c2[2], 0.0)
        cr.set_source(glow)
        cr.arc(cx, cy, glow_r, 0.0, 2.0 * math.pi)
        cr.fill()

        # Subtle acoustic wave arcs when ANC or Ambient is active
        if self.connected and self.anc_on:
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for idx, (rad, alpha) in enumerate([(31.0, 0.45), (36.5, 0.22)]):
                cr.set_line_width(1.6)
                cr.set_source_rgba(c1[0], c1[1], c1[2], alpha)
                cr.arc(cx - 8.0, cy + 8.0, rad, math.pi * 0.78, math.pi * 1.22)
                cr.stroke()
                cr.arc(cx + 8.0, cy + 8.0, rad, -math.pi * 0.22, math.pi * 0.22)
                cr.stroke()

        # Headband arc
        band_r = 25.5
        band_cy = cy + 2.0
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(6.5)
        band_grad = cairo.LinearGradient(cx - band_r, band_cy - band_r, cx + band_r, band_cy)
        if self.connected:
            band_grad.add_color_stop_rgb(0.0, 0.22, 0.27, 0.36)
            band_grad.add_color_stop_rgb(0.5, 0.58, 0.65, 0.76)
            band_grad.add_color_stop_rgb(1.0, 0.22, 0.27, 0.36)
        else:
            band_grad.add_color_stop_rgb(0.0, 0.18, 0.21, 0.27)
            band_grad.add_color_stop_rgb(0.5, 0.34, 0.38, 0.46)
            band_grad.add_color_stop_rgb(1.0, 0.18, 0.21, 0.27)
        cr.set_source(band_grad)
        cr.arc(cx, band_cy, band_r, math.pi * 1.04, math.pi * 1.96)
        cr.stroke()

        # Inner ULT/mode accent line on headband
        cr.set_line_width(2.0)
        accent_grad = cairo.LinearGradient(cx - band_r, 0.0, cx + band_r, 0.0)
        accent_grad.add_color_stop_rgba(0.0, c1[0], c1[1], c1[2], 0.85 if self.connected else 0.35)
        accent_grad.add_color_stop_rgba(1.0, c2[0], c2[1], c2[2], 0.85 if self.connected else 0.35)
        cr.set_source(accent_grad)
        cr.arc(cx, band_cy + 1.0, band_r - 3.5, math.pi * 1.12, math.pi * 1.88)
        cr.stroke()

        # Earcups & cushions
        cup_y = cy - 1.0
        cup_h = 26.0
        cup_w = 12.0
        shell_c = (0.86, 0.90, 0.96) if self.connected else (0.48, 0.53, 0.62)
        cush_c = (0.11, 0.14, 0.20)

        for side in (-1, 1):
            if side == -1:
                cush_x = cx - 22.0
                cup_x = cx - 31.0
                strip_x = cup_x + 2.8
            else:
                cush_x = cx + 16.0
                cup_x = cx + 19.0
                strip_x = cup_x + cup_w - 6.0

            _draw_rounded_rect(cr, cush_x, cup_y + 2.5, 6.0, cup_h - 5.0, 3.0)
            cr.set_source_rgb(*cush_c)
            cr.fill()

            _draw_rounded_rect(cr, cup_x, cup_y, cup_w, cup_h, 6.0)
            cup_grad = cairo.LinearGradient(cup_x, cup_y, cup_x + cup_w, cup_y + cup_h)
            cup_grad.add_color_stop_rgb(0.0, min(1.0, shell_c[0] + 0.08), min(1.0, shell_c[1] + 0.08), min(1.0, shell_c[2] + 0.05))
            cup_grad.add_color_stop_rgb(1.0, shell_c[0] * 0.62, shell_c[1] * 0.65, shell_c[2] * 0.72)
            cr.set_source(cup_grad)
            cr.fill_preserve()
            cr.set_source_rgba(0.05, 0.07, 0.11, 0.75)
            cr.set_line_width(1.0)
            cr.stroke()

            _draw_rounded_rect(cr, strip_x, cup_y + 5.0, 3.2, cup_h - 10.0, 1.6)
            cr.set_source(accent_grad)
            cr.fill()

        return False


class BatteryGaugeWidget(Gtk.DrawingArea):
    """Circular battery ring gauge with percentage and charging indicator."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(58, 58)
        self.connected: bool = False
        self.level: int = -1
        self.charging: bool = False
        self.connect("draw", self._on_draw)

    def update_battery(self, connected: bool, level: int, charging: bool) -> None:
        self.connected = connected
        self.level = level
        self.charging = charging
        self.queue_draw()

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        cx = w / 2.0
        cy = h / 2.0
        radius = min(w, h) / 2.0 - 5.5

        # Background track
        cr.set_line_width(4.5)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.09)
        cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
        cr.stroke()

        has_val = self.connected and self.level >= 0
        pct = max(0, min(100, self.level)) if has_val else 0

        if has_val:
            if pct > 40:
                rgb = (0.20, 0.83, 0.60)
            elif pct > 20:
                rgb = (0.98, 0.75, 0.14)
            else:
                rgb = (0.98, 0.44, 0.52)

            start = -math.pi / 2.0
            end = start + (2.0 * math.pi * (pct / 100.0))

            if pct > 0:
                # Subtle outer glow
                cr.set_line_width(8.0)
                cr.set_source_rgba(rgb[0], rgb[1], rgb[2], 0.18)
                cr.arc(cx, cy, radius, start, end)
                cr.stroke()

                # Foreground progress arc
                cr.set_line_width(4.5)
                cr.set_source_rgb(*rgb)
                cr.arc(cx, cy, radius, start, end)
                cr.stroke()

        # Center text
        cr.select_font_face("Noto Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        if has_val:
            txt = f"{pct}%"
            cr.set_font_size(12.0)
            ext = cr.text_extents(txt)
            ty = cy + ext.height / 2.0 - (3.5 if self.charging else 0.0)
            cr.set_source_rgb(0.95, 0.97, 1.0)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, ty)
            cr.show_text(txt)

            if self.charging:
                bolt = "⚡"
                cr.set_font_size(9.5)
                b_ext = cr.text_extents(bolt)
                cr.set_source_rgb(0.99, 0.85, 0.35)
                cr.move_to(cx - b_ext.width / 2.0 - b_ext.x_bearing, cy + 12.5)
                cr.show_text(bolt)
        else:
            txt = "—"
            cr.set_font_size(13.0)
            ext = cr.text_extents(txt)
            cr.set_source_rgba(0.58, 0.64, 0.74, 0.85)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height / 2.0)
            cr.show_text(txt)

        return False


class EqCurveWidget(Gtk.DrawingArea):
    """Smooth Cairo frequency-response visualizer for the 6-band Sony EQ."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(-1, 146)
        self.bands: List[int] = [0, 0, 0, 0, 0, 0]
        self.ult_mode: int = 0
        self.connect("draw", self._on_draw)

    def update_data(self, bands: List[int], ult_mode: int) -> None:
        self.bands = list(bands[:6]) if bands else [0] * 6
        self.ult_mode = ult_mode
        self.queue_draw()

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        pad_left = 36.0
        pad_right = 18.0
        pad_y = 16.0
        usable_w = max(10.0, w - pad_left - pad_right)
        usable_h = max(10.0, h - 2.0 * pad_y)
        mid_y = pad_y + usable_h / 2.0

        # Recessed studio panel with subtle border
        _draw_rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, 12.0)
        bg = cairo.LinearGradient(0.0, 0.0, 0.0, h)
        bg.add_color_stop_rgb(0.0, 0.06, 0.08, 0.12)
        bg.add_color_stop_rgb(1.0, 0.04, 0.06, 0.09)
        cr.set_source(bg)
        cr.fill_preserve()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.07)
        cr.set_line_width(1.0)
        cr.stroke()

        # Horizontal dB grid lines + labels
        cr.select_font_face("Noto Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(9.5)
        grid_levels = [
            (0.0, "+10", 0.08),
            (0.25, "+5", 0.05),
            (0.5, "0 dB", 0.24),
            (0.75, "-5", 0.05),
            (1.0, "-10", 0.08),
        ]
        for frac, lbl, alpha in grid_levels:
            y = pad_y + usable_h * frac
            cr.set_line_width(1.2 if frac == 0.5 else 1.0)
            cr.set_source_rgba(0.62, 0.72, 0.90, alpha)
            cr.move_to(pad_left, y)
            cr.line_to(w - pad_right, y)
            cr.stroke()

            cr.set_source_rgba(0.55, 0.64, 0.78, 0.85 if frac == 0.5 else 0.55)
            ext = cr.text_extents(lbl)
            cr.move_to(pad_left - ext.width - 7.0, y + ext.height / 2.0 - 0.5)
            cr.show_text(lbl)

        vals = self.bands if len(self.bands) >= 2 else [0] * 6
        n = len(vals)
        pts = []
        for idx, val in enumerate(vals):
            x = pad_left + usable_w * (idx / (n - 1))
            y = mid_y - (max(-10, min(10, val)) / 10.0) * (usable_h * 0.45)
            pts.append((x, y))

            # Subtle vertical band line
            cr.set_line_width(1.0)
            cr.set_source_rgba(0.62, 0.72, 0.90, 0.05)
            cr.move_to(x, pad_y)
            cr.line_to(x, pad_y + usable_h)
            cr.stroke()

        if self.ult_mode == 2:
            stroke_rgb = (0.85, 0.36, 0.96)
            glow_rgb = (0.93, 0.28, 0.60)
        elif self.ult_mode == 1:
            stroke_rgb = (0.22, 0.74, 0.97)
            glow_rgb = (0.23, 0.51, 0.96)
        else:
            stroke_rgb = (0.36, 0.56, 0.98)
            glow_rgb = (0.39, 0.40, 0.95)

        def trace_spline() -> None:
            cr.move_to(pts[0][0], pts[0][1])
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                cx = (x0 + x1) / 2.0
                cr.curve_to(cx, y0, cx, y1, x1, y1)

        # Gradient fill between curve and 0 dB line
        trace_spline()
        cr.line_to(pts[-1][0], mid_y)
        cr.line_to(pts[0][0], mid_y)
        cr.close_path()
        fill_grad = cairo.LinearGradient(0.0, pad_y, 0.0, pad_y + usable_h)
        fill_grad.add_color_stop_rgba(0.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.34)
        fill_grad.add_color_stop_rgba(0.5, glow_rgb[0], glow_rgb[1], glow_rgb[2], 0.08)
        fill_grad.add_color_stop_rgba(1.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.30)
        cr.set_source(fill_grad)
        cr.fill()

        # Two-stage glow curve
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        trace_spline()
        cr.set_source_rgba(glow_rgb[0], glow_rgb[1], glow_rgb[2], 0.22)
        cr.set_line_width(7.0)
        cr.stroke()

        trace_spline()
        line_grad = cairo.LinearGradient(pad_left, 0.0, w - pad_right, 0.0)
        line_grad.add_color_stop_rgb(0.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2])
        line_grad.add_color_stop_rgb(1.0, glow_rgb[0], glow_rgb[1], glow_rgb[2])
        cr.set_source(line_grad)
        cr.set_line_width(2.6)
        cr.stroke()

        # Glowing control nodes
        for x, y in pts:
            cr.arc(x, y, 7.2, 0.0, 2.0 * math.pi)
            cr.set_source_rgba(stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.22)
            cr.fill()

            cr.arc(x, y, 4.0, 0.0, 2.0 * math.pi)
            cr.set_source_rgb(0.98, 0.99, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(*stroke_rgb)
            cr.set_line_width(2.0)
            cr.stroke()

        return False


class SoundConnectWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="Sony Sound Connect Desktop")
        self.set_wmclass("sony-sound-connect", "SonySoundConnect")
        if os.path.exists(ICON_PATH):
            try:
                self.set_icon_from_file(ICON_PATH)
            except Exception:
                self.set_icon_name("audio-headphones")
        else:
            self.set_icon_name("audio-headphones")
        self.set_default_size(680, 840)
        self.set_size_request(560, 620)
        self.set_position(Gtk.WindowPosition.CENTER)

        self._apply_css()

        self._config: Dict[str, Any] = load_config()
        self._updating_ui = False
        self._discovered: List[Tuple[str, str, int, bool]] = []
        self._audio_profiles: List[AudioProfile] = []
        self._active_audio_profile: str = ""
        self._client = SonyMdrClient(on_state_changed=self._schedule_ui_update)

        # Debounce timers
        self._eq_timer_id: Optional[int] = None
        self._asm_timer_id: Optional[int] = None
        self._vol_timer_id: Optional[int] = None
        self._call_vol_timer_id: Optional[int] = None

        # Auto-Ambient call state
        self._call_auto_engaged = False
        self._saved_anc_before_call: Optional[Tuple[bool, int, bool, int]] = None

        # Battery notification milestones
        self._notified_low_20 = False
        self._notified_low_10 = False
        self._notified_full = False

        # Tray refs
        self._indicator = None
        self._tray_battery_item = None
        self._tray_profiles_submenu = None

        # Agent RPC server
        self._agent_server = AgentControlServer(handler=self._handle_rpc_request)

        self._updating_ui = True
        try:
            self._build_ui()
        finally:
            self._updating_ui = False
        self._setup_tray()
        self._refresh_profiles_ui()
        self._agent_server.start()
        self._append_agent_log("SYSTEM", f"Control-Socket bereit: {self._agent_server.socket_path}")

        self.connect("delete-event", self._on_delete_event)

        # Periodic battery poll (every 45s) & Auto-Ambient call check (every 3s)
        GLib.timeout_add_seconds(45, self._poll_battery)
        GLib.timeout_add_seconds(3, self._poll_call_status)

        self._discover_and_connect(auto_connect=True)

    def _apply_css(self) -> None:
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", True)
        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _build_ui(self) -> None:
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title("Sony Sound Connect")
        hb.set_subtitle("Desktop Controller")
        self.set_titlebar(hb)

        if os.path.exists(ICON_PATH):
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(ICON_PATH, 20, 20, True)
                hb_icon = Gtk.Image.new_from_pixbuf(pix)
                hb_icon.set_margin_start(4)
                hb_icon.set_margin_end(2)
                hb.pack_start(hb_icon)
            except Exception:
                pass

        self.refresh_btn = Gtk.Button(label="↻ Aktualisieren")
        self.refresh_btn.get_style_context().add_class("action-btn")
        self.refresh_btn.connect("clicked", lambda _: self._on_refresh_clicked())
        hb.pack_start(self.refresh_btn)

        self.connect_btn = Gtk.Button(label="Verbinden")
        self.connect_btn.get_style_context().add_class("connect-btn-disconnected")
        self.connect_btn.connect("clicked", lambda _: self._on_connect_toggle())
        hb.pack_end(self.connect_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("main-bg")
        self.add(root)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(14)
        content.set_margin_bottom(10)
        content.set_margin_start(16)
        content.set_margin_end(16)
        root.pack_start(content, True, True, 0)

        # Hero status card
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        hero.get_style_context().add_class("hero-card")
        content.pack_start(hero, False, False, 0)

        self.hero_visual = HeadphoneHeroVisual()
        self.hero_visual.set_valign(Gtk.Align.CENTER)
        hero.pack_start(self.hero_visual, False, False, 0)

        hero_center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero.pack_start(hero_center, True, True, 0)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.conn_dot = Gtk.Box()
        self.conn_dot.get_style_context().add_class("status-dot")
        self.conn_dot.get_style_context().add_class("dot-offline")
        self.conn_dot.set_valign(Gtk.Align.CENTER)
        title_row.pack_start(self.conn_dot, False, False, 0)

        self.model_label = Gtk.Label(label="Suche Kopfhörer…", xalign=0)
        self.model_label.get_style_context().add_class("hero-title")
        title_row.pack_start(self.model_label, True, True, 0)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.sub_label = Gtk.Label(label="Nicht verbunden", xalign=0)
        self.sub_label.get_style_context().add_class("hero-sub")
        title_col.pack_start(title_row, False, False, 0)
        title_col.pack_start(self.sub_label, False, False, 0)
        hero_center.pack_start(title_col, False, False, 0)

        badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hero_center.pack_start(badges, False, False, 0)

        self.codec_badge = Gtk.Label(label="Codec: —")
        self.codec_badge.get_style_context().add_class("pill-badge")
        self.codec_badge.get_style_context().add_class("pill-codec")
        badges.pack_start(self.codec_badge, False, False, 0)

        self.ult_badge = Gtk.Label(label="ULT: Aus")
        self.ult_badge.get_style_context().add_class("pill-badge")
        self.ult_badge.get_style_context().add_class("pill-ult")
        badges.pack_start(self.ult_badge, False, False, 0)

        self.dsee_badge = Gtk.Label(label="DSEE: Aus")
        self.dsee_badge.get_style_context().add_class("pill-badge")
        badges.pack_start(self.dsee_badge, False, False, 0)

        self.agent_badge = Gtk.Label(label="Agent: Aktiv")
        self.agent_badge.get_style_context().add_class("pill-badge")
        badges.pack_start(self.agent_badge, False, False, 0)

        hero_right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero_right.set_valign(Gtk.Align.CENTER)
        hero.pack_end(hero_right, False, False, 0)

        self.battery_gauge = BatteryGaugeWidget()
        self.battery_gauge.set_halign(Gtk.Align.END)
        hero_right.pack_start(self.battery_gauge, False, False, 0)

        self.device_combo = Gtk.ComboBoxText()
        self.device_combo.set_valign(Gtk.Align.CENTER)
        hero_right.pack_end(self.device_combo, False, False, 0)

        # Tabs inside pill nav-rail
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)

        nav_rail = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_rail.get_style_context().add_class("nav-rail")
        nav_rail.set_halign(Gtk.Align.CENTER)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        nav_rail.pack_start(switcher, False, False, 0)
        content.pack_start(nav_rail, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        scroll.add(self.stack)
        content.pack_start(scroll, True, True, 0)

        self.stack.add_titled(self._build_sound_tab(), "sound", "Sound & ANC")
        self.stack.add_titled(self._build_eq_tab(), "eq", "EQ & Profile")
        self.stack.add_titled(self._build_devices_tab(), "devices", "Geräte")
        self.stack.add_titled(self._build_system_tab(), "system", "System")
        self.stack.add_titled(self._build_agent_tab(), "agent", "Agent & Hotkeys")

        status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_bar.get_style_context().add_class("status-bar")
        self.status_dot = Gtk.Box()
        self.status_dot.get_style_context().add_class("status-dot")
        self.status_dot.get_style_context().add_class("dot-offline")
        self.status_dot.set_valign(Gtk.Align.CENTER)
        status_bar.pack_start(self.status_dot, False, False, 0)

        self.status_label = Gtk.Label(label="Bereit", xalign=0)
        self.status_label.get_style_context().add_class("status-text")
        status_bar.pack_start(self.status_label, True, True, 0)
        root.pack_end(status_bar, False, False, 0)

        self._update_agent_badge()

    def _make_divider(self) -> Gtk.Box:
        div = Gtk.Box()
        div.get_style_context().add_class("row-divider")
        return div

    def _make_card(self, title: str) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
        card.get_style_context().add_class("card")
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        accent = Gtk.Box()
        accent.get_style_context().add_class("section-accent")
        accent.set_valign(Gtk.Align.CENTER)
        hdr.pack_start(accent, False, False, 0)
        lbl = Gtk.Label(label=title.upper(), xalign=0)
        lbl.get_style_context().add_class("section-title")
        hdr.pack_start(lbl, True, True, 0)
        card.pack_start(hdr, False, False, 0)
        return card

    def _make_switch_row(self, title: str, subtitle: str, callback) -> Tuple[Gtk.Box, Gtk.Switch]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_lbl = Gtk.Label(label=title, xalign=0)
        t_lbl.get_style_context().add_class("row-title")
        s_lbl = Gtk.Label(label=subtitle, xalign=0)
        s_lbl.get_style_context().add_class("row-sub")
        s_lbl.set_line_wrap(True)
        txt.pack_start(t_lbl, False, False, 0)
        txt.pack_start(s_lbl, False, False, 0)
        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.connect("notify::active", callback)
        row.pack_start(txt, True, True, 0)
        row.pack_end(sw, False, False, 0)
        return row, sw

    # --- Tabs ---

    def _build_sound_tab(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)

        # Ambient Sound Control
        anc_card = self._make_card("Umgebungsgeräuschsteuerung")
        page.pack_start(anc_card, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_homogeneous(True)
        btn_row.get_style_context().add_class("seg-group")
        anc_card.pack_start(btn_row, False, False, 0)

        self.btn_nc = Gtk.RadioButton.new_with_label(None, "🔇 Noise Cancelling")
        self.btn_nc.set_mode(False)
        self.btn_nc.get_style_context().add_class("seg-btn")
        self.btn_nc.connect("toggled", self._on_anc_mode_toggled)

        self.btn_asm = Gtk.RadioButton.new_with_label_from_widget(self.btn_nc, "🎧 Umgebungsgeräusche")
        self.btn_asm.set_mode(False)
        self.btn_asm.get_style_context().add_class("seg-btn")
        self.btn_asm.connect("toggled", self._on_anc_mode_toggled)

        self.btn_anc_off = Gtk.RadioButton.new_with_label_from_widget(self.btn_nc, "○ Aus")
        self.btn_anc_off.set_mode(False)
        self.btn_anc_off.get_style_context().add_class("seg-btn")
        self.btn_anc_off.connect("toggled", self._on_anc_mode_toggled)

        for b in (self.btn_nc, self.btn_asm, self.btn_anc_off):
            btn_row.pack_start(b, True, True, 0)

        self.asm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.asm_box.get_style_context().add_class("sub-panel")
        anc_card.pack_start(self.asm_box, False, False, 0)

        lvl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lvl_hdr.pack_start(Gtk.Label(label="Transparenz-Stufe", xalign=0), True, True, 0)
        self.asm_lvl_label = Gtk.Label(label="20")
        self.asm_lvl_label.get_style_context().add_class("eq-val")
        lvl_hdr.pack_end(self.asm_lvl_label, False, False, 0)
        self.asm_box.pack_start(lvl_hdr, False, False, 0)

        self.asm_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 20, 1)
        self.asm_scale.set_draw_value(False)
        self.asm_scale.connect("value-changed", self._on_asm_scale_changed)
        self.asm_box.pack_start(self.asm_scale, False, False, 0)

        voice_row, self.voice_focus_switch = self._make_switch_row(
            "Fokus auf Stimme",
            "Hebt menschliche Stimmen im Umgebungsmodus hervor",
            self._on_voice_focus_toggled,
        )
        self.asm_box.pack_start(voice_row, False, False, 0)

        # NC/AMB physical button cycle (0x69 / 0x68 0x30)
        cycle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        c_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ct = Gtk.Label(label="NC/AMB-Tastenzyklus am Kopfhörer", xalign=0)
        ct.get_style_context().add_class("row-title")
        cs = Gtk.Label(label="Legt fest, durch welche Modi die physische Taste schaltet", xalign=0)
        cs.get_style_context().add_class("row-sub")
        c_txt.pack_start(ct, False, False, 0)
        c_txt.pack_start(cs, False, False, 0)
        self.nc_toggle_combo = Gtk.ComboBoxText()
        for mid, label in NC_AMB_TOGGLE_MODES.items():
            self.nc_toggle_combo.append(str(mid), label)
        self.nc_toggle_combo.set_valign(Gtk.Align.CENTER)
        self.nc_toggle_combo.connect("changed", self._on_nc_toggle_cycle_changed)
        cycle_row.pack_start(c_txt, True, True, 0)
        cycle_row.pack_end(self.nc_toggle_combo, False, False, 0)
        anc_card.pack_start(cycle_row, False, False, 0)
        anc_card.pack_start(self._make_divider(), False, False, 0)

        # Auto-Ambient on Call / Mic
        auto_amb_row, self.auto_ambient_switch = self._make_switch_row(
            "Auto-Ambient bei Calls / Mikrofon",
            "Wechselt bei Discord/Meet/Telefonaten automatisch auf Umgebungsgeräusche + Stimme",
            self._on_auto_ambient_toggled,
        )
        self.auto_ambient_switch.set_active(bool(self._config.get("auto_ambient_on_call", False)))
        anc_card.pack_start(auto_amb_row, False, False, 0)

        # PipeWire Bluetooth Codec / Audio Profile Switcher
        codec_card = self._make_card("Bluetooth-Codec & Audio-Profil (Linux PipeWire)")
        page.pack_start(codec_card, False, False, 0)

        codec_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.pipewire_codec_combo = Gtk.ComboBoxText()
        self.pipewire_codec_combo.connect("changed", self._on_pipewire_codec_changed)
        codec_row.pack_start(self.pipewire_codec_combo, True, True, 0)

        codec_ref_btn = Gtk.Button(label="Neu laden")
        codec_ref_btn.get_style_context().add_class("action-btn")
        codec_ref_btn.connect("clicked", lambda _: self._refresh_audio_profiles())
        codec_row.pack_end(codec_ref_btn, False, False, 0)
        codec_card.pack_start(codec_row, False, False, 0)

        codec_hint = Gtk.Label(
            label="Tipp: SBC-XQ bietet deutlich höhere Klangqualität als SBC. Für LDAC muss Multipoint ggf. deaktiviert sein.",
            xalign=0,
        )
        codec_hint.set_line_wrap(True)
        codec_hint.get_style_context().add_class("row-sub")
        codec_card.pack_start(codec_hint, False, False, 0)

        # Playback & Volume
        play_card = self._make_card("Wiedergabe & Lautstärke")
        page.pack_start(play_card, False, False, 0)

        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ctrl_row.set_halign(Gtk.Align.CENTER)
        play_card.pack_start(ctrl_row, False, False, 0)

        for label, code, is_main in [
            ("⏮ Zurück", 0x03, False),
            ("▶ Play", 0x07, True),
            ("⏸ Pause", 0x01, True),
            ("Weiter ⏭", 0x02, False),
        ]:
            b = Gtk.Button(label=label)
            b.get_style_context().add_class("transport-btn")
            if is_main:
                b.get_style_context().add_class("transport-btn-main")
            b.connect("clicked", lambda _, c=code: self._run_bg(self._client.send_playback_control, c))
            ctrl_row.pack_start(b, False, False, 0)

        vol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vol_hdr.pack_start(Gtk.Label(label="Musik-Lautstärke", xalign=0), True, True, 0)
        self.music_vol_lbl = Gtk.Label(label="0 / 31")
        self.music_vol_lbl.get_style_context().add_class("eq-val")
        vol_hdr.pack_end(self.music_vol_lbl, False, False, 0)
        play_card.pack_start(vol_hdr, False, False, 0)

        self.music_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 31, 1)
        self.music_vol_scale.set_draw_value(False)
        self.music_vol_scale.connect("value-changed", self._on_music_vol_changed)
        play_card.pack_start(self.music_vol_scale, False, False, 0)

        cvol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cvol_hdr.pack_start(Gtk.Label(label="Anruf-Lautstärke", xalign=0), True, True, 0)
        self.call_vol_lbl = Gtk.Label(label="0 / 16")
        self.call_vol_lbl.get_style_context().add_class("eq-val")
        cvol_hdr.pack_end(self.call_vol_lbl, False, False, 0)
        play_card.pack_start(cvol_hdr, False, False, 0)

        self.call_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 16, 1)
        self.call_vol_scale.set_draw_value(False)
        self.call_vol_scale.connect("value-changed", self._on_call_vol_changed)
        play_card.pack_start(self.call_vol_scale, False, False, 0)

        # Audio Quality (DSEE & Connection Priority)
        aq_card = self._make_card("Klangqualität (Kopfhörer-DSP)")
        page.pack_start(aq_card, False, False, 0)

        dsee_row, self.dsee_switch = self._make_switch_row(
            "DSEE (Digital Sound Enhancement Engine)",
            "Skaliert komprimierte Musik in Echtzeit hoch (Auto / Aus)",
            self._on_dsee_toggled,
        )
        aq_card.pack_start(dsee_row, False, False, 0)
        aq_card.pack_start(self._make_divider(), False, False, 0)

        prio_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        p_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        p_t = Gtk.Label(label="Bluetooth-Verbindungspriorität", xalign=0)
        p_t.get_style_context().add_class("row-title")
        p_s = Gtk.Label(label="Klangqualität oder stabile Verbindung", xalign=0)
        p_s.get_style_context().add_class("row-sub")
        p_txt.pack_start(p_t, False, False, 0)
        p_txt.pack_start(p_s, False, False, 0)
        self.prio_combo = Gtk.ComboBoxText()
        self.prio_combo.append("0", "Klangqualität")
        self.prio_combo.append("1", "Stabile Verbindung")
        self.prio_combo.set_valign(Gtk.Align.CENTER)
        self.prio_combo.connect("changed", self._on_prio_changed)
        prio_row.pack_start(p_txt, True, True, 0)
        prio_row.pack_end(self.prio_combo, False, False, 0)
        aq_card.pack_start(prio_row, False, False, 0)

        return page

    def _build_eq_tab(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)

        # Local Unlimited Sound Profiles
        prof_card = self._make_card("Komplett-Profile (EQ + ULT + ANC + DSEE)")
        page.pack_start(prof_card, False, False, 0)

        prof_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.profile_combo = Gtk.ComboBoxText()
        prof_row.pack_start(self.profile_combo, True, True, 0)

        apply_btn = Gtk.Button(label="Anwenden")
        apply_btn.get_style_context().add_class("primary-btn")
        apply_btn.connect("clicked", self._on_apply_profile_clicked)
        prof_row.pack_start(apply_btn, False, False, 0)

        save_btn = Gtk.Button(label="Speichern…")
        save_btn.get_style_context().add_class("action-btn")
        save_btn.connect("clicked", self._on_save_profile_clicked)
        prof_row.pack_start(save_btn, False, False, 0)

        del_btn = Gtk.Button(label="Löschen")
        del_btn.get_style_context().add_class("danger-btn")
        del_btn.connect("clicked", self._on_delete_profile_clicked)
        prof_row.pack_start(del_btn, False, False, 0)
        prof_card.pack_start(prof_row, False, False, 0)

        # ULT Power Sound Card
        ult_card = self._make_card("ULT Power Sound")
        page.pack_start(ult_card, False, False, 0)

        ult_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ult_row.set_homogeneous(True)
        ult_card.pack_start(ult_row, False, False, 0)

        def _make_ult_btn(group: Optional[Gtk.RadioButton], title: str, sub: str, css_cls: str) -> Gtk.RadioButton:
            btn = Gtk.RadioButton(group=group)
            btn.set_mode(False)
            btn.get_style_context().add_class("ult-btn")
            btn.get_style_context().add_class(css_cls)
            lbl = Gtk.Label()
            lbl.set_justify(Gtk.Justification.CENTER)
            if sub:
                lbl.set_markup(f"<b>{title}</b>\n<span size='small' alpha='78%'>{sub}</span>")
            else:
                lbl.set_markup(f"<b>{title}</b>\n<span size='small' alpha='70%'>Neutral</span>")
            btn.add(lbl)
            btn.connect("toggled", self._on_ult_toggled)
            return btn

        self.btn_ult0 = _make_ult_btn(None, "ULT Aus", "", "ult-btn-off")
        self.btn_ult1 = _make_ult_btn(self.btn_ult0, "ULT 1", "Deep Bass", "ult-btn-1")
        self.btn_ult2 = _make_ult_btn(self.btn_ult0, "ULT 2", "Attack Bass", "ult-btn-2")

        for b in (self.btn_ult0, self.btn_ult1, self.btn_ult2):
            ult_row.pack_start(b, True, True, 0)

        # Equalizer Card
        eq_card = self._make_card("Equalizer (5-Band + Clear Bass)")
        page.pack_start(eq_card, False, False, 0)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        preset_row.pack_start(Gtk.Label(label="Kopfhörer-Preset:", xalign=0), False, False, 0)
        self.eq_preset_combo = Gtk.ComboBoxText()
        for pid in [0x00, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0xA0, 0xA1, 0xA2]:
            self.eq_preset_combo.append(str(pid), EQ_PRESET_NAMES.get(pid, f"Preset 0x{pid:02X}"))
        self.eq_preset_combo.connect("changed", self._on_eq_preset_changed)
        preset_row.pack_start(self.eq_preset_combo, True, True, 0)

        reset_eq_btn = Gtk.Button(label="Flat (0 dB)")
        reset_eq_btn.get_style_context().add_class("action-btn")
        reset_eq_btn.connect("clicked", self._on_eq_flat_clicked)
        preset_row.pack_end(reset_eq_btn, False, False, 0)
        eq_card.pack_start(preset_row, False, False, 0)

        self.eq_curve = EqCurveWidget()
        eq_card.pack_start(self.eq_curve, False, False, 0)

        sliders_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sliders_box.set_homogeneous(True)
        eq_card.pack_start(sliders_box, False, False, 0)

        self.eq_scales: List[Gtk.Scale] = []
        self.eq_val_labels: List[Gtk.Label] = []
        self.eq_freq_labels: List[Gtk.Label] = []
        default_freqs = ["Clear Bass", "400 Hz", "1 kHz", "2.5 kHz", "6.3 kHz", "16 kHz"]

        for idx, freq in enumerate(default_freqs):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            v_lbl = Gtk.Label(label="0")
            v_lbl.get_style_context().add_class("eq-val")
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -10, 10, 1)
            scale.set_inverted(True)
            scale.set_draw_value(False)
            scale.set_size_request(36, 145)
            scale.set_value(0)
            scale.connect("value-changed", self._on_eq_band_changed, idx)

            f_lbl = Gtk.Label(label=freq)
            f_lbl.get_style_context().add_class("eq-freq")

            col.pack_start(v_lbl, False, False, 0)
            col.pack_start(scale, True, True, 0)
            col.pack_start(f_lbl, False, False, 0)
            sliders_box.pack_start(col, True, True, 0)

            self.eq_val_labels.append(v_lbl)
            self.eq_scales.append(scale)
            self.eq_freq_labels.append(f_lbl)

        return page

    def _build_devices_tab(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)

        mp_card = self._make_card("Multipoint-Verbindung")
        page.pack_start(mp_card, False, False, 0)

        mp_row, self.multipoint_switch = self._make_switch_row(
            "Gleichzeitig mit 2 Geräten verbinden",
            "Nahtloser Wechsel zwischen PC und Smartphone",
            self._on_multipoint_toggled,
        )
        mp_card.pack_start(mp_row, False, False, 0)

        pair_row, self.pairing_switch = self._make_switch_row(
            "Bluetooth-Kopplungsmodus",
            "Versetzt die Kopfhörer in den Pairing-Modus für ein neues Gerät",
            self._on_pairing_toggled,
        )
        mp_card.pack_start(pair_row, False, False, 0)

        list_card = self._make_card("Gekoppelte & verbundene Geräte")
        page.pack_start(list_card, False, False, 0)

        self.devices_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        list_card.pack_start(self.devices_list_box, False, False, 0)

        return page

    def _build_system_tab(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)

        ctrl_card = self._make_card("Bedienung & Sensoren")
        page.pack_start(ctrl_card, False, False, 0)

        r1, self.touch_panel_switch = self._make_switch_row(
            "Touch-Sensor-Bedienfeld",
            "Aktiviert oder sperrt das Touchpad an der rechten Ohrmuschel",
            self._on_touch_panel_toggled,
        )
        r2, self.pause_removed_switch = self._make_switch_row(
            "Pause beim Abnehmen",
            "Pausiert die Wiedergabe automatisch, wenn du die Kopfhörer absetzt",
            self._on_pause_removed_toggled,
        )
        r3, self.auto_off_switch = self._make_switch_row(
            "Automatisch ausschalten",
            "Schaltet die Kopfhörer aus, wenn sie abgenommen werden",
            self._on_auto_off_toggled,
        )
        r4, self.sidetone_switch = self._make_switch_row(
            "Stimme bei Anrufen erfassen (Sidetone)",
            "Lässt dich deine eigene Stimme während Telefonaten natürlicher hören",
            self._on_sidetone_toggled,
        )
        r5, self.batt_notif_switch = self._make_switch_row(
            "Desktop-Akku-Benachrichtigungen",
            "Zeigt Cinnamon-Meldungen bei 20 %, 10 % Akku und wenn voll geladen",
            self._on_batt_notif_toggled,
        )
        self.batt_notif_switch.set_active(bool(self._config.get("battery_notifications", True)))
        rows = (r1, r2, r3, r4, r5)
        for idx, r in enumerate(rows):
            ctrl_card.pack_start(r, False, False, 0)
            if idx < len(rows) - 1:
                ctrl_card.pack_start(self._make_divider(), False, False, 0)

        vg_card = self._make_card("Benachrichtigungen & Sprachführung")
        page.pack_start(vg_card, False, False, 0)

        vg_row, self.vg_switch = self._make_switch_row(
            "Sprachführung & Hinweistöne",
            "Akustische Ansagen für Moduswechsel, Akku & Bluetooth",
            self._on_vg_toggled,
        )
        vg_card.pack_start(vg_row, False, False, 0)

        vg_lang_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vg_lang_row.pack_start(Gtk.Label(label="Aktuelle Sprache:", xalign=0), True, True, 0)
        self.vg_lang_label = Gtk.Label(label="—")
        self.vg_lang_label.get_style_context().add_class("row-sub")
        vg_lang_row.pack_end(self.vg_lang_label, False, False, 0)
        vg_card.pack_start(vg_lang_row, False, False, 0)

        vg_vol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vg_vol_hdr.pack_start(Gtk.Label(label="Lautstärke der Sprachführung", xalign=0), True, True, 0)
        self.vg_vol_label = Gtk.Label(label="0")
        self.vg_vol_label.get_style_context().add_class("eq-val")
        vg_vol_hdr.pack_end(self.vg_vol_label, False, False, 0)
        vg_card.pack_start(vg_vol_hdr, False, False, 0)

        self.vg_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -2, 2, 1)
        self.vg_vol_scale.set_draw_value(False)
        self.vg_vol_scale.connect("value-changed", self._on_vg_vol_changed)
        vg_card.pack_start(self.vg_vol_scale, False, False, 0)

        pwr_card = self._make_card("Energie")
        page.pack_start(pwr_card, False, False, 0)

        pwr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        pwr_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pt = Gtk.Label(label="Kopfhörer ausschalten", xalign=0)
        pt.get_style_context().add_class("row-title")
        ps = Gtk.Label(label="Schaltet die verbundenen Kopfhörer sofort aus", xalign=0)
        ps.get_style_context().add_class("row-sub")
        pwr_txt.pack_start(pt, False, False, 0)
        pwr_txt.pack_start(ps, False, False, 0)
        pwr_btn = Gtk.Button(label="Ausschalten")
        pwr_btn.get_style_context().add_class("danger-btn")
        pwr_btn.connect("clicked", self._on_power_off_clicked)
        pwr_row.pack_start(pwr_txt, True, True, 0)
        pwr_row.pack_end(pwr_btn, False, False, 0)
        pwr_card.pack_start(pwr_row, False, False, 0)

        return page

    def _build_agent_tab(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)

        # Agent Mode control card
        agent_card = self._make_card("Agenten-Modus (Live-Steuerung)")
        page.pack_start(agent_card, False, False, 0)

        am_row, self.agent_mode_switch = self._make_switch_row(
            "Agenten-Modus aktivieren",
            "Erlaubt KI-Agenten / CLI-Befehlen, Funktionen live über den lokalen Benutzer-Socket anzuwenden",
            self._on_agent_mode_toggled,
        )
        self.agent_mode_switch.set_active(bool(self._config.get("agent_mode_enabled", True)))
        agent_card.pack_start(am_row, False, False, 0)

        sock_lbl = Gtk.Label(label=f"Socket: {self._agent_server.socket_path}", xalign=0)
        sock_lbl.set_selectable(True)
        sock_lbl.get_style_context().add_class("mono-box")
        agent_card.pack_start(sock_lbl, False, False, 0)

        # Live Activity Log
        log_card = self._make_card("Live-Aktivitätsprotokoll")
        page.pack_start(log_card, False, False, 0)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_min_content_height(175)
        log_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)

        self.agent_log_buf = Gtk.TextBuffer()
        self.agent_log_view = Gtk.TextView(buffer=self.agent_log_buf)
        self.agent_log_view.set_editable(False)
        self.agent_log_view.set_cursor_visible(False)
        self.agent_log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.agent_log_view.set_left_margin(8)
        self.agent_log_view.set_right_margin(8)
        self.agent_log_view.set_top_margin(6)
        self.agent_log_view.set_bottom_margin(6)
        self.agent_log_view.get_style_context().add_class("agent-log")
        log_scroll.add(self.agent_log_view)
        log_card.pack_start(log_scroll, True, True, 0)

        clear_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        clear_btn = Gtk.Button(label="Protokoll leeren")
        clear_btn.get_style_context().add_class("action-btn")
        clear_btn.connect("clicked", lambda _: self.agent_log_buf.set_text(""))
        clear_row.pack_end(clear_btn, False, False, 0)
        log_card.pack_start(clear_row, False, False, 0)

        # Global Hotkey Commands card
        hk_card = self._make_card("Globale Cinnamon-Tastenkürzel")
        page.pack_start(hk_card, False, False, 0)

        hk_hint = Gtk.Label(
            label="Kopiere einen Befehl und trage ihn unter Systemeinstellungen → Tastatur → Tastenkombinationen → Benutzerdefinierte Tastenkombination ein:",
            xalign=0,
        )
        hk_hint.set_line_wrap(True)
        hk_hint.get_style_context().add_class("row-sub")
        hk_card.pack_start(hk_hint, False, False, 0)

        hotkeys = [
            ("ANC / Ambient / Aus umschalten", f"{CTL_PATH} --hotkey toggle-anc"),
            ("ULT-Stufe wechseln (Aus / 1 / 2)", f"{CTL_PATH} --hotkey cycle-ult"),
            ("Profil: Fokus / Arbeit", f'{CTL_PATH} --hotkey profile apply "Fokus / Arbeit"'),
            ("Profil: Bass Power (ULT 2)", f'{CTL_PATH} --hotkey profile apply "Bass Power (ULT 2)"'),
        ]
        for title, cmd in hotkeys:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class("device-row")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tl = Gtk.Label(label=title, xalign=0)
            tl.get_style_context().add_class("row-title")
            cl = Gtk.Label(label=cmd, xalign=0)
            cl.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
            cl.get_style_context().add_class("row-sub")
            col.pack_start(tl, False, False, 0)
            col.pack_start(cl, False, False, 0)
            row.pack_start(col, True, True, 0)

            cp_btn = Gtk.Button(label="Kopieren")
            cp_btn.get_style_context().add_class("action-btn")
            cp_btn.connect("clicked", self._on_copy_cmd, cmd, title)
            row.pack_end(cp_btn, False, False, 0)
            hk_card.pack_start(row, False, False, 0)

        return page

    # --- Tray ---

    def _setup_tray(self) -> None:
        if AppIndicator is None:
            return
        try:
            icon = ICON_PATH if os.path.exists(ICON_PATH) else "audio-headphones"
            ind = AppIndicator.Indicator.new(
                "sony-sound-connect-desktop",
                icon,
                AppIndicator.IndicatorCategory.HARDWARE,
            )
            ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            menu = Gtk.Menu()

            self._tray_battery_item = Gtk.MenuItem(label="Sony ULT WEAR — Nicht verbunden")
            self._tray_battery_item.set_sensitive(False)
            menu.append(self._tray_battery_item)
            menu.append(Gtk.SeparatorMenuItem())

            for label, args in [
                ("Noise Cancelling", (True, 0)),
                ("Umgebungsgeräusche", (True, 1)),
                ("ANC / Ambient Aus", (False, 0)),
            ]:
                mi = Gtk.MenuItem(label=label)
                mi.connect(
                    "activate",
                    lambda _, a=args: self._run_bg(
                        self._client.set_ambient_sound_control,
                        a[0],
                        a[1],
                        self._client.state.asm_voice_focus,
                        self._client.state.asm_level,
                    ),
                )
                menu.append(mi)

            menu.append(Gtk.SeparatorMenuItem())
            for label, ult in [("ULT Aus", 0), ("ULT 1 (Deep Bass)", 1), ("ULT 2 (Attack Bass)", 2)]:
                mi = Gtk.MenuItem(label=label)
                mi.connect(
                    "activate",
                    lambda _, u=ult: self._run_bg(
                        self._client.set_eq_and_ult,
                        self._client.state.eq_preset_id,
                        u,
                        self._client.state.eq_bands,
                    ),
                )
                menu.append(mi)

            menu.append(Gtk.SeparatorMenuItem())
            prof_root = Gtk.MenuItem(label="Profile")
            self._tray_profiles_submenu = Gtk.Menu()
            prof_root.set_submenu(self._tray_profiles_submenu)
            menu.append(prof_root)

            menu.append(Gtk.SeparatorMenuItem())
            show_item = Gtk.MenuItem(label="Fenster anzeigen")
            show_item.connect("activate", lambda _: self.present())
            menu.append(show_item)

            quit_item = Gtk.MenuItem(label="Beenden")
            quit_item.connect("activate", lambda _: self._quit_app())
            menu.append(quit_item)

            menu.show_all()
            ind.set_menu(menu)
            self._indicator = ind
        except Exception:
            self._indicator = None

    def _on_delete_event(self, *_args) -> bool:
        self._quit_app()
        return False

    def _quit_app(self) -> None:
        self._agent_server.stop()
        self._client.disconnect()
        Gtk.main_quit()

    # --- Agent Mode RPC Handler ---

    def _append_agent_log(self, source: str, message: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] [{source.upper()}] {message}\n"

        def do_append():
            end_iter = self.agent_log_buf.get_end_iter()
            self.agent_log_buf.insert(end_iter, line)
            mark = self.agent_log_buf.create_mark(None, self.agent_log_buf.get_end_iter(), False)
            self.agent_log_view.scroll_mark_onscreen(mark)
            return False

        GLib.idle_add(do_append)

    def _update_agent_badge(self) -> None:
        enabled = bool(self._config.get("agent_mode_enabled", True))
        ctx = self.agent_badge.get_style_context()
        ctx.remove_class("pill-agent-on")
        ctx.remove_class("pill-agent-off")
        if enabled:
            self.agent_badge.set_text("Agent: Aktiv")
            ctx.add_class("pill-agent-on")
        else:
            self.agent_badge.set_text("Agent: Aus")
            ctx.add_class("pill-agent-off")

    def _handle_rpc_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        cmd = str(req.get("cmd", "")).strip()
        args = req.get("args") or {}
        source = str(req.get("source", "agent")).strip().lower()

        read_only_cmds = {"ping", "status", "list_profiles", "list_codecs"}
        if cmd not in read_only_cmds and source == "agent":
            if not self._config.get("agent_mode_enabled", True):
                self._append_agent_log(source, f"BLOCKIERT: {cmd} (Agenten-Modus deaktiviert)")
                return {"ok": False, "error": "Agenten-Modus ist in der App deaktiviert."}

        if cmd == "ping":
            return {"ok": True, "result": "pong", "agent_mode": bool(self._config.get("agent_mode_enabled", True))}

        if cmd == "connect":
            mac = str(args.get("mac", "")).strip()
            if not mac:
                devs = discover_sony_devices()
                if not devs:
                    return {"ok": False, "error": "Keine gekoppelten Sony-Kopfhörer gefunden."}
                chosen = next((d for d in devs if d[3]), devs[0])
                mac = chosen[0]
            try:
                self._client.connect(mac, None)
                self._refresh_audio_profiles()
                self._append_agent_log(source, f"connect({mac}) -> Verbunden ({self._client.state.model_name})")
                return {"ok": True, "state": self._client.state_to_dict()}
            except Exception as exc:
                self._append_agent_log(source, f"connect({mac}) -> Fehler: {exc}")
                return {"ok": False, "error": str(exc)}

        if cmd == "disconnect":
            self._client.disconnect()
            self._append_agent_log(source, "disconnect() -> Getrennt")
            return {"ok": True, "result": "Getrennt"}

        if cmd == "status":
            card, profs, active = get_audio_profiles(self._client.state.mac)
            return {
                "ok": True,
                "result": {
                    "headphones": self._client.state_to_dict(),
                    "agent_mode_enabled": bool(self._config.get("agent_mode_enabled", True)),
                    "auto_ambient_on_call": bool(self._config.get("auto_ambient_on_call", False)),
                    "auto_ambient_call_active": self._call_auto_engaged,
                    "battery_notifications": bool(self._config.get("battery_notifications", True)),
                    "pipewire_card": card,
                    "pipewire_active_profile": active,
                    "pipewire_profiles": [{"name": p.name, "description": p.description} for p in profs],
                    "profiles": list(self._config.get("profiles", {}).keys()),
                },
            }

        if cmd == "list_profiles":
            return {"ok": True, "result": self._config.get("profiles", {})}

        if cmd == "list_codecs":
            card, profs, active = get_audio_profiles(self._client.state.mac)
            return {
                "ok": True,
                "result": {
                    "card": card,
                    "active": active,
                    "profiles": [{"name": p.name, "description": p.description} for p in profs],
                },
            }

        if cmd == "set_codec":
            prof = str(args.get("profile", "")).strip()
            if not prof:
                return {"ok": False, "error": "Profilname fehlt"}
            ok, msg = set_audio_profile(self._client.state.mac, prof)
            self._append_agent_log(source, f"set_codec({prof}) -> {'OK' if ok else msg}")
            if ok:
                time.sleep(0.35)
                self._refresh_audio_profiles()
                if self._client.state.connected:
                    self._client.request(0x0C, b"\x12\x02", timeout=0.6)
            return {"ok": ok, "result": msg}

        if cmd == "notify":
            title = str(args.get("title", "Sony Sound Connect"))
            body = str(args.get("body", ""))
            send_notification(title, body)
            self._append_agent_log(source, f"notify({title}: {body})")
            return {"ok": True, "result": "Benachrichtigung gesendet"}

        if cmd == "save_profile":
            name = str(args.get("name", "")).strip()
            if not name:
                return {"ok": False, "error": "Profilname fehlt"}
            self._save_current_as_profile(name)
            self._append_agent_log(source, f"save_profile({name})")
            return {"ok": True, "result": f"Profil '{name}' gespeichert"}

        if cmd == "delete_profile":
            name = str(args.get("name", "")).strip()
            profs = self._config.get("profiles", {})
            if name not in profs:
                return {"ok": False, "error": f"Profil '{name}' nicht gefunden"}
            del profs[name]
            save_config(self._config)
            GLib.idle_add(self._refresh_profiles_ui)
            self._append_agent_log(source, f"delete_profile({name})")
            return {"ok": True, "result": f"Profil '{name}' gelöscht"}

        # Commands below require connected headphones (except local app settings)
        if cmd == "set_setting":
            key = str(args.get("key", ""))
            val = args.get("value")
            if key == "auto_ambient_on_call":
                self._config["auto_ambient_on_call"] = bool(val)
                save_config(self._config)
                GLib.idle_add(self._sync_config_switches)
                self._append_agent_log(source, f"set_setting(auto_ambient_on_call={bool(val)})")
                return {"ok": True, "result": bool(val)}
            if key == "battery_notifications":
                self._config["battery_notifications"] = bool(val)
                save_config(self._config)
                GLib.idle_add(self._sync_config_switches)
                self._append_agent_log(source, f"set_setting(battery_notifications={bool(val)})")
                return {"ok": True, "result": bool(val)}

        if not self._client.state.connected:
            return {"ok": False, "error": "Kopfhörer sind nicht verbunden."}

        s = self._client.state

        if cmd == "set_anc":
            mode_str = str(args.get("mode", "nc")).lower()
            lvl = int(args.get("level", s.asm_level)) if args.get("level") is not None else s.asm_level
            vf = bool(args.get("voice_focus")) if args.get("voice_focus") is not None else s.asm_voice_focus
            if mode_str == "nc":
                self._client.set_ambient_sound_control(True, 0, vf, lvl)
            elif mode_str == "ambient":
                self._client.set_ambient_sound_control(True, 1, vf, lvl)
            elif mode_str == "off":
                self._client.set_ambient_sound_control(False, 0, vf, lvl)
            else:
                return {"ok": False, "error": f"Unbekannter ANC-Modus: {mode_str}"}
            self._append_agent_log(source, f"set_anc(mode={mode_str}, level={lvl}, voice={vf})")
            return {"ok": True, "state": self._client.state_to_dict()}

        if cmd == "toggle_anc":
            if not s.nc_asm_on:
                nxt = ("nc", True, 0)
            elif s.nc_asm_mode == 0:
                nxt = ("ambient", True, 1)
            else:
                nxt = ("off", False, 0)
            self._client.set_ambient_sound_control(nxt[1], nxt[2], s.asm_voice_focus, s.asm_level)
            self._append_agent_log(source, f"toggle_anc -> {nxt[0]}")
            if source == "hotkey":
                lbl = {"nc": "Noise Cancelling", "ambient": f"Umgebungsgeräusche (Stufe {s.asm_level})", "off": "ANC Aus"}[nxt[0]]
                send_notification(s.model_name, lbl)
            return {"ok": True, "result": nxt[0]}

        if cmd == "set_ult":
            ult = int(args.get("mode", 0))
            if ult not in (0, 1, 2):
                return {"ok": False, "error": "ULT-Modus muss 0, 1 oder 2 sein"}
            self._client.set_eq_and_ult(s.eq_preset_id, ult, s.eq_bands)
            self._append_agent_log(source, f"set_ult({ULT_MODE_NAMES[ult]})")
            return {"ok": True, "state": self._client.state_to_dict()}

        if cmd == "cycle_ult":
            nxt = (s.ult_mode + 1) % 3
            self._client.set_eq_and_ult(s.eq_preset_id, nxt, s.eq_bands)
            self._append_agent_log(source, f"cycle_ult -> {ULT_MODE_NAMES[nxt]}")
            if source == "hotkey":
                send_notification(s.model_name, f"ULT Power Sound: {ULT_MODE_NAMES[nxt]}")
            return {"ok": True, "result": ULT_MODE_NAMES[nxt]}

        if cmd == "set_eq":
            pid = args.get("preset_id")
            bands = args.get("bands")
            ult = int(args["ult_mode"]) if args.get("ult_mode") is not None else s.ult_mode
            if bands is not None:
                if not isinstance(bands, list) or len(bands) != 6:
                    return {"ok": False, "error": "bands muss eine Liste aus 6 Ganzzahlen (-10..+10) sein"}
                pid_use = int(pid) if pid is not None else (0xA0 if s.eq_preset_id == 0x00 else s.eq_preset_id)
                self._client.set_eq_and_ult(pid_use, ult, [int(x) for x in bands])
            else:
                pid_use = int(pid) if pid is not None else s.eq_preset_id
                self._client.set_eq_and_ult(pid_use, ult, None)
            self._append_agent_log(source, f"set_eq(preset=0x{pid_use:02X}, ult={ult}, bands={bands})")
            return {"ok": True, "state": self._client.state_to_dict()}

        if cmd == "apply_profile":
            name = str(args.get("name", "")).strip()
            ok, msg = self._apply_profile_by_name(name)
            self._append_agent_log(source, f"apply_profile({name}) -> {'OK' if ok else msg}")
            if ok and source == "hotkey":
                send_notification(s.model_name, f"Profil aktiviert: {name}")
            return {"ok": ok, "result": msg, "state": self._client.state_to_dict() if ok else None}

        if cmd == "set_volume":
            if args.get("music") is not None:
                self._client.set_music_volume(int(args["music"]))
            if args.get("call") is not None:
                self._client.set_call_volume(int(args["call"]))
            self._schedule_ui_update(self._client.state)
            self._append_agent_log(source, f"set_volume(music={args.get('music')}, call={args.get('call')})")
            return {"ok": True, "state": self._client.state_to_dict()}

        if cmd == "playback":
            act = str(args.get("action", "")).lower()
            cmap = {"play": 0x07, "pause": 0x01, "next": 0x02, "prev": 0x03}
            if act not in cmap:
                return {"ok": False, "error": f"Unbekannte Playback-Aktion: {act}"}
            self._client.send_playback_control(cmap[act])
            self._append_agent_log(source, f"playback({act})")
            return {"ok": True, "result": act}

        if cmd == "set_nc_button_cycle":
            m = int(args.get("mode", 2))
            if m not in NC_AMB_TOGGLE_MODES:
                return {"ok": False, "error": "Modus muss 1..4 sein"}
            self._client.set_nc_amb_toggle_mode(m)
            self._append_agent_log(source, f"set_nc_button_cycle({NC_AMB_TOGGLE_MODES[m]})")
            return {"ok": True, "result": NC_AMB_TOGGLE_MODES[m]}

        if cmd == "switch_source":
            target = str(args.get("target", "")).strip()
            mac = target
            if len(target) != 17:
                match = next(
                    (d for d in s.paired_devices if target.lower() in d.name.lower() or target.lower() in d.mac.lower()),
                    None,
                )
                if not match:
                    return {"ok": False, "error": f"Gerät '{target}' nicht in Kopplungsliste gefunden"}
                mac = match.mac
            self._client.switch_audio_source(mac)
            self._append_agent_log(source, f"switch_source({mac})")
            return {"ok": True, "result": f"Quellenwechsel gesendet an {mac}"}

        if cmd == "device_action":
            mac = str(args.get("mac", "")).strip()
            act = str(args.get("action", "")).lower()
            amap = {"disconnect": 0x00, "connect": 0x01, "unpair": 0x02}
            if act not in amap or len(mac) != 17:
                return {"ok": False, "error": "Ungültige MAC oder Aktion (connect/disconnect/unpair)"}
            self._client.control_multipoint_device(mac, amap[act])
            self._append_agent_log(source, f"device_action({mac}, {act})")
            return {"ok": True, "result": f"{act} gesendet für {mac}"}

        if cmd == "set_setting":
            key = str(args.get("key", ""))
            val = args.get("value")
            if key == "dsee":
                self._client.set_dsee(bool(val))
            elif key == "connection_priority":
                self._client.set_connection_priority(str(val).lower() in ("1", "stable", "true"))
            elif key == "multipoint":
                self._client.set_general_setting(0xD1, bool(val))
            elif key == "touch_panel":
                self._client.set_general_setting(0xD2, bool(val))
            elif key == "sidetone":
                self._client.set_general_setting(0xD3, bool(val))
            elif key == "pause_when_removed":
                self._client.set_pause_when_removed(bool(val))
            elif key == "auto_power_off":
                self._client.set_auto_power_off_when_removed(bool(val))
            elif key == "voice_guidance":
                self._client.set_voice_guidance_enabled(bool(val))
            elif key == "voice_guidance_volume":
                self._client.set_voice_guidance_volume(int(val))
            elif key == "pairing_mode":
                self._client.set_pairing_mode(bool(val))
            else:
                return {"ok": False, "error": f"Unbekannte Einstellung: {key}"}
            self._append_agent_log(source, f"set_setting({key}={val})")
            return {"ok": True, "state": self._client.state_to_dict()}

        return {"ok": False, "error": f"Unbekannter Befehl: {cmd}"}

    # --- Profiles & Audio Backend ---

    def _refresh_profiles_ui(self) -> bool:
        self._updating_ui = True
        try:
            current = self.profile_combo.get_active_id()
            self.profile_combo.remove_all()
            profs = self._config.get("profiles", {})
            for name in profs.keys():
                self.profile_combo.append(name, name)
            if current and current in profs:
                self.profile_combo.set_active_id(current)
            elif profs:
                self.profile_combo.set_active(0)

            # Mirror into Cinnamon tray submenu
            if self._tray_profiles_submenu is not None:
                for child in self._tray_profiles_submenu.get_children():
                    self._tray_profiles_submenu.remove(child)
                for name in profs.keys():
                    mi = Gtk.MenuItem(label=name)
                    mi.connect("activate", lambda _, n=name: self._run_bg(self._apply_profile_by_name, n))
                    self._tray_profiles_submenu.append(mi)
                self._tray_profiles_submenu.show_all()
        finally:
            self._updating_ui = False
        return False

    def _apply_profile_by_name(self, name: str) -> Tuple[bool, str]:
        profs = self._config.get("profiles", {})
        p = profs.get(name)
        if not p:
            return False, f"Profil '{name}' nicht gefunden."
        if not self._client.state.connected:
            return False, "Kopfhörer nicht verbunden."

        anc_mode = str(p.get("anc_mode", "nc"))
        asm_level = int(p.get("asm_level", 16))
        asm_vf = bool(p.get("asm_voice_focus", False))
        if anc_mode == "nc":
            self._client.set_ambient_sound_control(True, 0, asm_vf, asm_level)
        elif anc_mode == "ambient":
            self._client.set_ambient_sound_control(True, 1, asm_vf, asm_level)
        else:
            self._client.set_ambient_sound_control(False, 0, asm_vf, asm_level)

        ult_mode = int(p.get("ult_mode", 0))
        eq_pid = int(p.get("eq_preset_id", 0xA0))
        eq_bands = p.get("eq_bands")
        self._client.set_eq_and_ult(eq_pid, ult_mode, eq_bands if isinstance(eq_bands, list) else None)

        if "dsee" in p:
            self._client.set_dsee(bool(p["dsee"]))

        self._set_status(f"Profil angewendet: {name}")
        return True, f"Profil '{name}' angewendet"

    def _save_current_as_profile(self, name: str) -> None:
        s = self._client.state
        anc_mode = "off" if not s.nc_asm_on else ("nc" if s.nc_asm_mode == 0 else "ambient")
        profs = self._config.setdefault("profiles", {})
        profs[name] = {
            "anc_mode": anc_mode,
            "asm_level": s.asm_level,
            "asm_voice_focus": s.asm_voice_focus,
            "ult_mode": s.ult_mode,
            "eq_preset_id": 0xA0 if s.eq_preset_id == 0x00 and any(s.eq_bands) else s.eq_preset_id,
            "eq_bands": list(s.eq_bands),
            "dsee": s.dsee_setting == 1,
        }
        save_config(self._config)
        GLib.idle_add(self._refresh_profiles_ui)
        GLib.idle_add(self.profile_combo.set_active_id, name)

    def _refresh_audio_profiles(self) -> None:
        mac = self._client.state.mac

        def worker():
            _card, profs, active = get_audio_profiles(mac)
            self._audio_profiles = profs
            self._active_audio_profile = active

            def populate():
                self._updating_ui = True
                self.pipewire_codec_combo.remove_all()
                for p in profs:
                    self.pipewire_codec_combo.append(p.name, f"{p.description} [{p.name}]")
                if active:
                    self.pipewire_codec_combo.set_active_id(active)
                elif profs:
                    self.pipewire_codec_combo.set_active(0)
                self._updating_ui = False
                return False

            GLib.idle_add(populate)

        threading.Thread(target=worker, daemon=True).start()

    # --- Connection & Background Polling ---

    def _set_status(self, text: str) -> None:
        GLib.idle_add(self.status_label.set_text, text)

    def _run_bg(self, fn, *args) -> None:
        if not self._client.state.connected:
            self._set_status("Nicht mit Kopfhörern verbunden.")
            return

        def worker():
            try:
                fn(*args)
            except Exception as exc:
                self._set_status(f"Fehler: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _discover_and_connect(self, auto_connect: bool = False) -> None:
        self._set_status("Suche gekoppelte Sony-Kopfhörer…")

        def worker():
            devs = discover_sony_devices()
            self._discovered = devs

            def populate():
                self._updating_ui = True
                self.device_combo.remove_all()
                for mac, name, ch, is_conn in devs:
                    tag = "●" if is_conn else "○"
                    self.device_combo.append(mac, f"{tag} {name}")
                if devs:
                    self.device_combo.set_active(0)
                self._updating_ui = False
                return False

            GLib.idle_add(populate)

            if auto_connect and devs:
                chosen = next((d for d in devs if d[3]), devs[0])
                self._connect_device(chosen[0], chosen[2], chosen[1])
            elif not devs:
                self._set_status("Keine gekoppelten Sony-MDR-Kopfhörer gefunden.")

        threading.Thread(target=worker, daemon=True).start()

    def _connect_device(self, mac: str, channel: int, name: str = "") -> None:
        self._set_status(f"Verbinde mit {name or mac} (RFCOMM Kanal {channel})…")

        def worker():
            try:
                self._client.connect(mac, channel)
                self._set_status(
                    f"Verbunden mit {self._client.state.model_name} (FW {self._client.state.firmware_version})"
                )
                self._refresh_audio_profiles()
            except Exception as exc:
                self._set_status(f"Verbindung fehlgeschlagen: {exc}")
                self._schedule_ui_update(self._client.state)

        threading.Thread(target=worker, daemon=True).start()

    def _on_connect_toggle(self) -> None:
        if self._client.state.connected:
            self._client.disconnect()
            self._set_status("Verbindung getrennt.")
        else:
            active_mac = self.device_combo.get_active_id()
            if active_mac:
                match = next((d for d in self._discovered if d[0] == active_mac), None)
                if match:
                    self._connect_device(match[0], match[2], match[1])
                    return
            self._discover_and_connect(auto_connect=True)

    def _on_refresh_clicked(self) -> None:
        if self._client.state.connected:
            self._set_status("Lese aktuellen Status…")
            self._run_bg(self._refresh_and_report)
            self._refresh_audio_profiles()
        else:
            self._discover_and_connect(auto_connect=True)

    def _refresh_and_report(self) -> None:
        self._client.refresh_all()
        self._set_status(f"Status aktualisiert — {self._client.state.model_name}")

    def _poll_battery(self) -> bool:
        if self._client.state.connected:
            threading.Thread(target=self._client.refresh_battery, daemon=True).start()
        return True

    def _poll_call_status(self) -> bool:
        if not self._client.state.connected or not self._config.get("auto_ambient_on_call", False):
            return True

        def worker():
            active = is_call_or_mic_active(self._client.state.mac)
            s = self._client.state
            if active and not self._call_auto_engaged:
                self._call_auto_engaged = True
                self._saved_anc_before_call = (s.nc_asm_on, s.nc_asm_mode, s.asm_voice_focus, s.asm_level)
                lvl = int(self._config.get("auto_ambient_level", 16))
                self._client.set_ambient_sound_control(True, 1, True, lvl)
                self._append_agent_log("AUTO-CALL", f"Mikrofon/Call erkannt → Ambient (Stufe {lvl}, Stimme)")
                self._set_status("Auto-Ambient aktiv (Anruf / Mikrofon erkannt)")
            elif not active and self._call_auto_engaged:
                self._call_auto_engaged = False
                prev = self._saved_anc_before_call
                self._saved_anc_before_call = None
                if prev is not None:
                    self._client.set_ambient_sound_control(*prev)
                    self._append_agent_log("AUTO-CALL", "Call beendet → Vorheriger ANC-Modus wiederhergestellt")
                    self._set_status("Anruf beendet — vorherigen ANC-Modus wiederhergestellt")

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _check_battery_notifications(self, s: HeadphoneState) -> None:
        if not s.connected or s.battery_level < 0 or not self._config.get("battery_notifications", True):
            return
        lvl = s.battery_level
        if s.charging_status == 1:
            self._notified_low_20 = False
            self._notified_low_10 = False
            if lvl >= 100 and not self._notified_full:
                self._notified_full = True
                send_notification(s.model_name, "Akku ist vollständig geladen (100 %).")
        else:
            self._notified_full = False
            if lvl <= 10 and not self._notified_low_10:
                self._notified_low_10 = True
                send_notification(s.model_name, f"Akku kritisch niedrig: {lvl} %", urgency="critical")
            elif lvl <= 20 and not self._notified_low_20:
                self._notified_low_20 = True
                send_notification(s.model_name, f"Akku niedrig: {lvl} %")
            elif lvl > 25:
                self._notified_low_20 = False
                self._notified_low_10 = False

    def _sync_config_switches(self) -> bool:
        self._updating_ui = True
        try:
            self.agent_mode_switch.set_active(bool(self._config.get("agent_mode_enabled", True)))
            self.auto_ambient_switch.set_active(bool(self._config.get("auto_ambient_on_call", False)))
            self.batt_notif_switch.set_active(bool(self._config.get("battery_notifications", True)))
            self._update_agent_badge()
        finally:
            self._updating_ui = False
        return False

    # --- UI State Sync ---

    def _schedule_ui_update(self, state: HeadphoneState) -> None:
        self._check_battery_notifications(state)
        GLib.idle_add(self._apply_state_to_ui, state)

    def _apply_state_to_ui(self, s: HeadphoneState) -> bool:
        self._updating_ui = True
        try:
            self.connect_btn.set_label("Trennen" if s.connected else "Verbinden")
            c_ctx = self.connect_btn.get_style_context()
            c_ctx.remove_class("connect-btn-connected")
            c_ctx.remove_class("connect-btn-disconnected")
            c_ctx.add_class("connect-btn-connected" if s.connected else "connect-btn-disconnected")

            for dot in (self.conn_dot, self.status_dot):
                d_ctx = dot.get_style_context()
                d_ctx.remove_class("dot-online")
                d_ctx.remove_class("dot-offline")
                d_ctx.add_class("dot-online" if s.connected else "dot-offline")

            self.model_label.set_text(s.model_name if s.connected else "Nicht verbunden")
            if s.connected:
                fw = f"Firmware {s.firmware_version}" if s.firmware_version else ""
                self.sub_label.set_text(f"{s.mac}  •  RFCOMM Ch. {s.channel}  •  {fw}".strip(" •"))
            else:
                self.sub_label.set_text("Kopfhörer verbinden, um Einstellungen zu steuern")

            self.hero_visual.update_state(s.connected, s.ult_mode, s.nc_asm_on, s.nc_asm_mode)
            self.battery_gauge.update_battery(s.connected, s.battery_level, s.charging_status == 1)

            self.codec_badge.set_text(f"Codec: {s.codec if s.connected else '—'}")
            self.ult_badge.set_text("ULT: Aus" if s.ult_mode == 0 else f"ULT {s.ult_mode}")
            dsee_txt = "Aktiv" if s.dsee_active else ("Auto" if s.dsee_setting == 1 else "Aus")
            self.dsee_badge.set_text(f"DSEE: {dsee_txt}")
            self._update_agent_badge()

            # Tray update
            if self._tray_battery_item:
                if s.connected:
                    batt_str = f"{s.battery_level}%" if s.battery_level >= 0 else "—"
                    mode_str = "Aus" if not s.nc_asm_on else ("ANC" if s.nc_asm_mode == 0 else f"Ambient {s.asm_level}")
                    self._tray_battery_item.set_label(f"{s.model_name} • {batt_str} • {mode_str}")
                    if self._indicator:
                        self._indicator.set_label(f" {batt_str}", " 100%")
                else:
                    self._tray_battery_item.set_label("Sony Sound Connect — Getrennt")
                    if self._indicator:
                        self._indicator.set_label("", "")

            # ANC / Ambient controls
            if not s.nc_asm_on:
                self.btn_anc_off.set_active(True)
            elif s.nc_asm_mode == 0:
                self.btn_nc.set_active(True)
            else:
                self.btn_asm.set_active(True)

            self.asm_scale.set_value(s.asm_level)
            self.asm_lvl_label.set_text(str(s.asm_level))
            self.voice_focus_switch.set_active(s.asm_voice_focus)
            self.asm_box.set_sensitive(s.connected and s.nc_asm_on and s.nc_asm_mode == 1)
            self.nc_toggle_combo.set_active_id(str(s.nc_amb_toggle_mode))

            # Volume
            self.music_vol_scale.set_range(0, max(1, s.music_volume_max))
            self.music_vol_scale.set_value(s.music_volume)
            self.music_vol_lbl.set_text(f"{s.music_volume} / {s.music_volume_max}")

            self.call_vol_scale.set_range(0, max(1, s.call_volume_max))
            self.call_vol_scale.set_value(s.call_volume)
            self.call_vol_lbl.set_text(f"{s.call_volume} / {s.call_volume_max}")

            # Audio quality
            self.dsee_switch.set_active(s.dsee_setting == 1)
            self.prio_combo.set_active_id(str(s.connection_priority))

            # ULT Mode
            if s.ult_mode == 1:
                self.btn_ult1.set_active(True)
            elif s.ult_mode == 2:
                self.btn_ult2.set_active(True)
            else:
                self.btn_ult0.set_active(True)

            # EQ
            self.eq_preset_combo.set_active_id(str(s.eq_preset_id))
            for idx in range(min(len(self.eq_scales), len(s.eq_bands))):
                val = s.eq_bands[idx]
                self.eq_scales[idx].set_value(val)
                self.eq_val_labels[idx].set_text(f"{val:+d}" if val != 0 else "0")
            for idx in range(min(len(self.eq_freq_labels), len(s.eq_band_labels))):
                self.eq_freq_labels[idx].set_text(s.eq_band_labels[idx])
            self.eq_curve.update_data(s.eq_bands, s.ult_mode)

            # System & General Settings
            self.multipoint_switch.set_active(s.multipoint_enabled)
            self.touch_panel_switch.set_active(s.touch_panel_enabled)
            self.sidetone_switch.set_active(s.sidetone_enabled)
            self.pause_removed_switch.set_active(s.pause_when_removed)
            self.auto_off_switch.set_active(s.auto_power_off_when_removed)
            self.pairing_switch.set_active(s.pairing_mode)

            # Voice guidance
            self.vg_switch.set_active(s.voice_guidance_enabled)
            self.vg_lang_label.set_text(
                VOICE_GUIDANCE_LANGUAGES.get(s.voice_guidance_language, f"0x{s.voice_guidance_language:02X}")
            )
            self.vg_vol_scale.set_value(s.voice_guidance_volume)
            self.vg_vol_label.set_text(f"{s.voice_guidance_volume:+d}" if s.voice_guidance_volume != 0 else "0")

            # Paired devices list
            if s.last_peripheral_result:
                self.status_label.set_text(s.last_peripheral_result)
                s.last_peripheral_result = ""

            for child in self.devices_list_box.get_children():
                self.devices_list_box.remove(child)
            if not s.paired_devices:
                empty = Gtk.Label(label="Keine Multipoint-Geräte gemeldet.", xalign=0)
                empty.get_style_context().add_class("row-sub")
                self.devices_list_box.pack_start(empty, False, False, 0)
            else:
                for dev in s.paired_devices:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    row.get_style_context().add_class("device-row")
                    if dev.connected:
                        row.get_style_context().add_class("device-row-connected")
                    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    n_lbl = Gtk.Label(label=dev.name, xalign=0)
                    n_lbl.get_style_context().add_class("row-title")
                    st_txt = "● Verbunden" if dev.connected else "○ Getrennt"
                    m_lbl = Gtk.Label(label=f"{dev.mac}  •  {st_txt}", xalign=0)
                    m_lbl.get_style_context().add_class("row-sub")
                    info.pack_start(n_lbl, False, False, 0)
                    info.pack_start(m_lbl, False, False, 0)
                    row.pack_start(info, True, True, 0)

                    unpair_btn = Gtk.Button(label="Entkoppeln")
                    unpair_btn.get_style_context().add_class("danger-btn")
                    unpair_btn.connect(
                        "clicked",
                        lambda _, mac=dev.mac, name=dev.name: self._on_unpair_device_clicked(mac, name),
                    )
                    row.pack_end(unpair_btn, False, False, 0)

                    act_btn = Gtk.Button(label="Trennen" if dev.connected else "Verbinden")
                    act_btn.get_style_context().add_class("action-btn")
                    act_code = 0x00 if dev.connected else 0x01
                    act_btn.connect(
                        "clicked",
                        lambda _, mac=dev.mac, ac=act_code, name=dev.name: self._on_toggle_device_clicked(
                            mac, ac, name
                        ),
                    )
                    row.pack_end(act_btn, False, False, 0)

                    if dev.connected:
                        src_btn = Gtk.Button(label="▶ Audio")
                        src_btn.get_style_context().add_class("primary-btn")
                        src_btn.set_tooltip_text("Aktive Audiowiedergabe auf dieses Gerät umschalten")
                        src_btn.connect(
                            "clicked",
                            lambda _, mac=dev.mac, name=dev.name: self._on_switch_source_clicked(mac, name),
                        )
                        row.pack_end(src_btn, False, False, 0)

                    self.devices_list_box.pack_start(row, False, False, 0)
            self.devices_list_box.show_all()

        finally:
            self._updating_ui = False
        return False

    # --- UI Event Handlers ---

    def _on_anc_mode_toggled(self, btn: Gtk.RadioButton) -> None:
        if self._updating_ui or not btn.get_active():
            return
        if btn is self.btn_nc:
            enabled, mode = True, 0
        elif btn is self.btn_asm:
            enabled, mode = True, 1
        else:
            enabled, mode = False, 0
        self.asm_box.set_sensitive(self._client.state.connected and enabled and mode == 1)
        self._run_bg(
            self._client.set_ambient_sound_control,
            enabled,
            mode,
            self.voice_focus_switch.get_active(),
            int(self.asm_scale.get_value()),
        )

    def _on_asm_scale_changed(self, scale: Gtk.Scale) -> None:
        lvl = int(round(scale.get_value()))
        self.asm_lvl_label.set_text(str(lvl))
        if self._updating_ui:
            return
        if self._asm_timer_id is not None:
            GLib.source_remove(self._asm_timer_id)

        def send():
            self._asm_timer_id = None
            self._run_bg(
                self._client.set_ambient_sound_control,
                True,
                1,
                self.voice_focus_switch.get_active(),
                lvl,
            )
            return False

        self._asm_timer_id = GLib.timeout_add(90, send)

    def _on_voice_focus_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        self._run_bg(
            self._client.set_ambient_sound_control,
            True,
            1,
            sw.get_active(),
            int(round(self.asm_scale.get_value())),
        )

    def _on_nc_toggle_cycle_changed(self, combo: Gtk.ComboBoxText) -> None:
        if not self._updating_ui and combo.get_active_id() is not None:
            self._run_bg(self._client.set_nc_amb_toggle_mode, int(combo.get_active_id()))

    def _on_auto_ambient_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        self._config["auto_ambient_on_call"] = sw.get_active()
        save_config(self._config)
        self._set_status("Auto-Ambient bei Calls: " + ("Ein" if sw.get_active() else "Aus"))

    def _on_pipewire_codec_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_ui:
            return
        pid = combo.get_active_id()
        if not pid or pid == self._active_audio_profile:
            return
        self._set_status(f"Wechsle Bluetooth-Codec auf {pid}…")

        def worker():
            ok, msg = set_audio_profile(self._client.state.mac, pid)
            self._set_status(msg)
            if ok:
                self._active_audio_profile = pid
                time.sleep(0.4)
                if self._client.state.connected:
                    self._client.request(0x0C, b"\x12\x02", timeout=0.6)

        threading.Thread(target=worker, daemon=True).start()

    def _on_music_vol_changed(self, scale: Gtk.Scale) -> None:
        val = int(round(scale.get_value()))
        self.music_vol_lbl.set_text(f"{val} / {self._client.state.music_volume_max}")
        if self._updating_ui:
            return
        if self._vol_timer_id is not None:
            GLib.source_remove(self._vol_timer_id)

        def send():
            self._vol_timer_id = None
            self._run_bg(self._client.set_music_volume, val)
            return False

        self._vol_timer_id = GLib.timeout_add(80, send)

    def _on_call_vol_changed(self, scale: Gtk.Scale) -> None:
        val = int(round(scale.get_value()))
        self.call_vol_lbl.set_text(f"{val} / {self._client.state.call_volume_max}")
        if self._updating_ui:
            return
        if self._call_vol_timer_id is not None:
            GLib.source_remove(self._call_vol_timer_id)

        def send():
            self._call_vol_timer_id = None
            self._run_bg(self._client.set_call_volume, val)
            return False

        self._call_vol_timer_id = GLib.timeout_add(80, send)

    def _on_apply_profile_clicked(self, _btn) -> None:
        name = self.profile_combo.get_active_id()
        if name:
            self._run_bg(self._apply_profile_by_name, name)

    def _on_save_profile_clicked(self, _btn) -> None:
        dlg = Gtk.Dialog(title="Aktuelle Einstellungen als Profil speichern", transient_for=self, flags=0)
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, Gtk.STOCK_SAVE, Gtk.ResponseType.OK)
        box = dlg.get_content_area()
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(14)
        box.set_margin_end(14)
        box.set_spacing(8)
        box.add(Gtk.Label(label="Profilname (speichert EQ, ULT, ANC & DSEE):", xalign=0))
        entry = Gtk.Entry()
        entry.set_placeholder_text("z. B. Mein Techno-Mix")
        entry.set_activates_default(True)
        dlg.set_default_response(Gtk.ResponseType.OK)
        box.add(entry)
        dlg.show_all()
        resp = dlg.run()
        name = entry.get_text().strip()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK and name:
            self._save_current_as_profile(name)
            self._set_status(f"Profil '{name}' gespeichert.")

    def _on_delete_profile_clicked(self, _btn) -> None:
        name = self.profile_combo.get_active_id()
        profs = self._config.get("profiles", {})
        if name and name in profs:
            del profs[name]
            save_config(self._config)
            self._refresh_profiles_ui()
            self._set_status(f"Profil '{name}' gelöscht.")

    def _on_ult_toggled(self, btn: Gtk.RadioButton) -> None:
        if self._updating_ui or not btn.get_active():
            return
        ult = 0 if btn is self.btn_ult0 else (1 if btn is self.btn_ult1 else 2)
        bands = [int(round(sc.get_value())) for sc in self.eq_scales]
        self.eq_curve.update_data(bands, ult)
        self._run_bg(self._client.set_eq_and_ult, self._client.state.eq_preset_id, ult, bands)

    def _on_eq_preset_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_ui:
            return
        aid = combo.get_active_id()
        if aid is None:
            return
        pid = int(aid)
        self._run_bg(self._client.set_eq_and_ult, pid, self._client.state.ult_mode, None)

    def _on_eq_band_changed(self, scale: Gtk.Scale, idx: int) -> None:
        val = int(round(scale.get_value()))
        self.eq_val_labels[idx].set_text(f"{val:+d}" if val != 0 else "0")
        bands = [int(round(sc.get_value())) for sc in self.eq_scales]
        self.eq_curve.update_data(bands, self._client.state.ult_mode)
        if self._updating_ui:
            return
        if self._eq_timer_id is not None:
            GLib.source_remove(self._eq_timer_id)

        def send():
            self._eq_timer_id = None
            pid = self._client.state.eq_preset_id
            if pid == 0x00:
                pid = 0xA0
            self._run_bg(self._client.set_eq_and_ult, pid, self._client.state.ult_mode, bands)
            return False

        self._eq_timer_id = GLib.timeout_add(120, send)

    def _on_eq_flat_clicked(self, _btn) -> None:
        zeros = [0] * len(self.eq_scales)
        self._updating_ui = True
        for i, sc in enumerate(self.eq_scales):
            sc.set_value(0)
            self.eq_val_labels[i].set_text("0")
        self.eq_curve.update_data(zeros, self._client.state.ult_mode)
        self._updating_ui = False
        pid = self._client.state.eq_preset_id
        if pid == 0x00:
            pid = 0xA0
        self._run_bg(self._client.set_eq_and_ult, pid, self._client.state.ult_mode, zeros)

    def _on_dsee_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_dsee, sw.get_active())

    def _on_prio_changed(self, combo: Gtk.ComboBoxText) -> None:
        if not self._updating_ui and combo.get_active_id() is not None:
            self._run_bg(self._client.set_connection_priority, combo.get_active_id() == "1")

    def _on_multipoint_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_general_setting, 0xD1, sw.get_active())

    def _on_touch_panel_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_general_setting, 0xD2, sw.get_active())

    def _on_sidetone_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_general_setting, 0xD3, sw.get_active())

    def _on_pause_removed_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_pause_when_removed, sw.get_active())

    def _on_auto_off_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_auto_power_off_when_removed, sw.get_active())

    def _on_batt_notif_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._config["battery_notifications"] = sw.get_active()
            save_config(self._config)

    def _on_pairing_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_pairing_mode, sw.get_active())

    def _on_vg_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_voice_guidance_enabled, sw.get_active())

    def _on_vg_vol_changed(self, scale: Gtk.Scale) -> None:
        v = int(round(scale.get_value()))
        self.vg_vol_label.set_text(f"{v:+d}" if v != 0 else "0")
        if not self._updating_ui:
            self._run_bg(self._client.set_voice_guidance_volume, v)

    def _on_agent_mode_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        enabled = sw.get_active()
        self._config["agent_mode_enabled"] = enabled
        save_config(self._config)
        self._update_agent_badge()
        self._append_agent_log("SYSTEM", "Agenten-Modus AKTIVIERT" if enabled else "Agenten-Modus GESPERRT")
        self._set_status("Agenten-Modus: " + ("Aktiv" if enabled else "Deaktiviert"))

    def _on_copy_cmd(self, _btn, cmd: str, title: str) -> None:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(cmd, -1)
        self._set_status(f"Befehl kopiert ({title})")

    def _on_switch_source_clicked(self, mac: str, name: str) -> None:
        self._set_status(f"Wechsle Audioquelle auf {name}…")
        self._run_bg(self._client.switch_audio_source, mac)

    def _on_toggle_device_clicked(self, mac: str, action: int, name: str) -> None:
        verb = "Trenne" if action == 0x00 else "Verbinde"
        self._set_status(f"{verb} {name}…")
        self._run_bg(self._client.control_multipoint_device, mac, action)

    def _on_unpair_device_clicked(self, mac: str, name: str) -> None:
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"„{name}“ wirklich entkoppeln?",
        )
        dlg.format_secondary_text(
            f"Das Gerät ({mac}) wird aus der Kopplungsliste der Kopfhörer entfernt."
        )
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK:
            self._set_status(f"Entkopple {name}…")
            self._run_bg(self._client.control_multipoint_device, mac, 0x02)

    def _on_power_off_clicked(self, _btn) -> None:
        if not self._client.state.connected:
            return
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"{self._client.state.model_name} wirklich ausschalten?",
        )
        dlg.format_secondary_text("Die Bluetooth-Verbindung wird dadurch sofort getrennt.")
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK:
            self._run_bg(self._client.power_off_headphones)


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    GLib.set_prgname("sony-sound-connect")
    GLib.set_application_name("Sony Sound Connect Desktop")
    if os.path.exists(ICON_PATH):
        try:
            Gtk.Window.set_default_icon_from_file(ICON_PATH)
        except Exception:
            Gtk.Window.set_default_icon_name("audio-headphones")
    win = SoundConnectWindow()
    win.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
