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
import shutil
import signal
import subprocess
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

from agent_server import AgentControlServer, default_socket_path, send_rpc
from desktop_integration import (
    get_audio_profiles,
    is_call_or_mic_active,
    load_config,
    save_config,
    send_notification,
    set_audio_profile,
)
from mdr_protocol import (
    CUSTOM_EQ_PRESETS,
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
    background-color: #080A10;
    color: #F1F5FB;
    font-family: "Noto Sans", sans-serif;
}

headerbar {
    background-color: #0C0F18;
    background-image: linear-gradient(180deg, #111623 0%, #0B0E16 100%);
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
    box-shadow: none;
    color: #F8FAFC;
    padding: 6px 12px;
}

headerbar .title {
    font-size: 14px;
    font-weight: 800;
    color: #F8FAFC;
    letter-spacing: 0.2px;
}

headerbar .subtitle {
    font-size: 11px;
    color: #7D8BA5;
}

.sidebar-panel {
    background-color: #0C1019;
    background-image: linear-gradient(180deg, #0F1421 0%, #0A0D15 100%);
    border-right: 1px solid rgba(255, 255, 255, 0.07);
    padding: 16px 14px;
}

.workspace-bg {
    background-color: #080A10;
    background-image: radial-gradient(ellipse at top right, rgba(56, 189, 248, 0.05), transparent 55%),
                      radial-gradient(ellipse at bottom left, rgba(99, 102, 241, 0.05), transparent 55%);
}

.card {
    background-color: #111622;
    background-image: linear-gradient(180deg, #151B2A 0%, #101520 100%);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 18px;
    padding: 18px 20px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
}

.hero-card {
    background-color: #131928;
    background-image: linear-gradient(145deg, #192238 0%, #111623 55%, #1E1733 100%);
    border: 1px solid rgba(110, 155, 255, 0.22);
    border-radius: 18px;
    padding: 16px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.42);
}

.sub-panel {
    background-color: rgba(8, 11, 18, 0.65);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 14px;
    padding: 14px 16px;
}

.row-divider {
    background-color: rgba(255, 255, 255, 0.06);
    min-height: 1px;
    margin: 4px 0;
}

.section-accent {
    background-color: transparent;
    background-image: linear-gradient(180deg, #38BDF8, #6366F1);
    border-radius: 999px;
    min-width: 3px;
    min-height: 14px;
}

.section-title {
    font-size: 11px;
    font-weight: 800;
    color: #93A5C4;
    letter-spacing: 1.1px;
}

.page-title {
    font-size: 22px;
    font-weight: 800;
    color: #F8FAFC;
    letter-spacing: -0.2px;
}

.page-subtitle {
    font-size: 12.5px;
    color: #7D8DA8;
}

.hero-title {
    font-size: 17px;
    font-weight: 800;
    color: #FFFFFF;
}

.hero-sub {
    font-size: 11.5px;
    color: #8898B3;
}

.batt-title {
    font-size: 13px;
    font-weight: 700;
    color: #EAF0FA;
}

.batt-sub {
    font-size: 11px;
    color: #8191AC;
}

.status-dot {
    min-width: 9px;
    min-height: 9px;
    border-radius: 999px;
}

.dot-online {
    background-color: #34D399;
    box-shadow: 0 0 10px rgba(52, 211, 153, 0.85);
}

.dot-offline {
    background-color: #64748B;
}

.pill-badge {
    background-color: rgba(24, 31, 46, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 10.5px;
    font-weight: 700;
    color: #DCE6F7;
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
    background-color: rgba(20, 36, 62, 0.9);
    border-color: rgba(74, 134, 232, 0.40);
    color: #84BFFF;
}

.pill-ult {
    background-color: transparent;
    background-image: linear-gradient(90deg, rgba(64, 39, 128, 0.75), rgba(20, 62, 92, 0.75));
    border-color: rgba(139, 92, 246, 0.50);
    color: #D2C7FF;
}

.pill-agent-on {
    background-color: rgba(16, 46, 40, 0.9);
    border-color: rgba(45, 168, 132, 0.45);
    color: #5CE6BE;
}

.pill-agent-off {
    background-color: rgba(30, 34, 46, 0.9);
    border-color: rgba(82, 92, 118, 0.45);
    color: #8A95AC;
}

.nav-item {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 13px;
    color: #8E9CB6;
    padding: 10px 12px;
    box-shadow: none;
    transition: all 140ms ease;
}

.nav-item:hover {
    background-color: rgba(255, 255, 255, 0.045);
    border-color: rgba(255, 255, 255, 0.06);
    color: #E5ECF7;
}

.nav-item:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, rgba(56, 189, 248, 0.16), rgba(99, 102, 241, 0.22));
    border: 1px solid rgba(100, 155, 255, 0.34);
    color: #FFFFFF;
    box-shadow: 0 4px 16px rgba(37, 99, 235, 0.14);
}

.nav-item-title {
    font-size: 13px;
    font-weight: 700;
}

.nav-item-sub {
    font-size: 10.5px;
    color: #7787A3;
}

.seg-group {
    background-color: #0B0E16;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 14px;
    padding: 5px;
}

.seg-btn {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 10px;
    color: #93A5C2;
    font-weight: 700;
    padding: 10px 12px;
    box-shadow: none;
    transition: all 140ms ease;
}

.seg-btn:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #FFFFFF;
}

.seg-btn:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #2563EB, #4F46E5);
    border-color: rgba(125, 180, 255, 0.55);
    color: #FFFFFF;
    box-shadow: 0 4px 14px rgba(59, 130, 246, 0.32);
}

.ult-btn {
    background-color: #161C2B;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
    color: #B4C0D6;
    font-weight: 700;
    padding: 14px 14px;
    box-shadow: none;
    transition: all 140ms ease;
}

.ult-btn:hover {
    background-color: #1F273B;
    border-color: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
}

.ult-btn-1:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #0284C7, #2563EB);
    border-color: #38BDF8;
    color: #FFFFFF;
    box-shadow: 0 6px 20px rgba(14, 165, 233, 0.32);
}

.ult-btn-2:checked {
    background-color: transparent;
    background-image: linear-gradient(135deg, #7C3AED, #EC4899);
    border-color: #E879F9;
    color: #FFFFFF;
    box-shadow: 0 6px 20px rgba(217, 70, 239, 0.32);
}

.ult-btn-off:checked {
    background-color: #273045;
    background-image: none;
    border-color: #556488;
    color: #FFFFFF;
}

.profile-chip {
    background-color: #181F30;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px;
    color: #D7E1F2;
    font-size: 12px;
    font-weight: 600;
    padding: 6px 13px;
    box-shadow: none;
    transition: all 120ms ease;
}

.profile-chip:hover {
    background-color: #232D45;
    border-color: rgba(96, 165, 250, 0.45);
    color: #FFFFFF;
}

.profile-chip-active {
    background-color: transparent;
    background-image: linear-gradient(135deg, rgba(56, 189, 248, 0.25), rgba(99, 102, 241, 0.30));
    border-color: rgba(96, 165, 250, 0.65);
    color: #FFFFFF;
}

.action-btn {
    background-color: #1A2130;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    color: #E2E8F0;
    padding: 7px 13px;
    font-weight: 600;
    box-shadow: none;
    transition: all 120ms ease;
}

.action-btn:hover {
    background-color: #242D42;
    border-color: rgba(255, 255, 255, 0.20);
    color: #FFFFFF;
}

.primary-btn {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #4F46E5);
    border: 1px solid rgba(125, 180, 255, 0.6);
    border-radius: 10px;
    color: #FFFFFF;
    padding: 7px 15px;
    font-weight: 700;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.30);
    transition: all 120ms ease;
}

.primary-btn:hover {
    background-image: linear-gradient(135deg, #60A5FA, #6366F1);
}

.connect-btn-connected {
    background-color: rgba(19, 43, 35, 0.95);
    background-image: none;
    border: 1px solid #246B54;
    border-radius: 10px;
    color: #6EE7B7;
    padding: 7px 15px;
    font-weight: 700;
    box-shadow: none;
}

.connect-btn-connected:hover {
    background-color: #19392E;
}

.connect-btn-disconnected {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #4F46E5);
    border: 1px solid rgba(125, 180, 255, 0.6);
    border-radius: 10px;
    color: #FFFFFF;
    padding: 7px 15px;
    font-weight: 700;
    box-shadow: 0 4px 12px rgba(37, 99, 235, 0.35);
}

.connect-btn-disconnected:hover {
    background-image: linear-gradient(135deg, #60A5FA, #6366F1);
}

.transport-btn {
    background-color: #1A2130;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    color: #E2E8F0;
    min-width: 48px;
    min-height: 40px;
    padding: 8px 16px;
    font-weight: 700;
    box-shadow: none;
    transition: all 120ms ease;
}

.transport-btn:hover {
    background-color: #252E44;
    border-color: rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
}

.transport-btn-main {
    background-color: transparent;
    background-image: linear-gradient(135deg, #3B82F6, #4F46E5);
    border-color: rgba(125, 180, 255, 0.65);
    color: #FFFFFF;
    min-width: 56px;
    box-shadow: 0 4px 14px rgba(59, 130, 246, 0.34);
}

.transport-btn-main:hover {
    background-image: linear-gradient(135deg, #60A5FA, #6366F1);
}

.danger-btn {
    background-color: #2E171B;
    background-image: none;
    border: 1px solid #632832;
    border-radius: 10px;
    color: #FF8E9B;
    padding: 7px 13px;
    font-weight: 700;
    box-shadow: none;
}

.danger-btn:hover {
    background-color: #411E24;
    border-color: #883542;
}

scale trough {
    background-color: #1A2131;
    border-radius: 999px;
    min-height: 8px;
    min-width: 8px;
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
    border: 2.5px solid #60A5FA;
    border-radius: 999px;
    min-width: 17px;
    min-height: 17px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.60);
}

scale slider:hover {
    border-color: #93C5FD;
}

switch {
    background-color: #1F2637;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 999px;
    min-width: 46px;
    min-height: 25px;
}

switch:checked {
    background-color: transparent;
    background-image: linear-gradient(90deg, #38BDF8, #6366F1);
    border-color: #60A5FA;
}

switch slider {
    background-color: #F8FAFC;
    background-image: none;
    border-radius: 999px;
    min-width: 19px;
    min-height: 19px;
    margin: 2px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.45);
}

combobox button {
    background-color: #181F2E;
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    color: #F0F4FA;
    padding: 7px 11px;
    box-shadow: none;
}

combobox button:hover {
    background-color: #212A3E;
    border-color: rgba(255, 255, 255, 0.22);
}

scrollbar slider {
    background-color: rgba(148, 163, 184, 0.22);
    border-radius: 999px;
    min-width: 6px;
    min-height: 24px;
    border: none;
}

scrollbar slider:hover {
    background-color: rgba(148, 163, 184, 0.42);
}

.row-title {
    font-size: 13.5px;
    font-weight: 600;
    color: #EEF2F8;
}

.row-sub {
    font-size: 11.5px;
    color: #8292AC;
}

.eq-val {
    font-size: 12px;
    font-weight: 800;
    color: #8FC0FF;
    background-color: rgba(56, 189, 248, 0.10);
    border: 1px solid rgba(56, 189, 248, 0.20);
    border-radius: 999px;
    padding: 2px 9px;
}

.eq-freq {
    font-size: 11px;
    font-weight: 700;
    color: #9BA8BF;
}

.eq-channel {
    background-color: rgba(9, 12, 20, 0.55);
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-radius: 14px;
    padding: 10px 6px;
}

.device-row {
    background-color: #161C2A;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
    padding: 12px 14px;
}

.device-row-connected {
    border-color: rgba(52, 211, 153, 0.40);
    background-image: linear-gradient(90deg, rgba(16, 185, 129, 0.10) 0%, #161C2A 50%);
}

.agent-log, .agent-log text {
    background-color: #070A10;
    color: #B8C7E0;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
}

.agent-log {
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
}

.card:disabled, .sub-panel:disabled {
    opacity: 0.56;
}

.sidebar-footer {
    background-color: rgba(14, 19, 31, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 14px;
    padding: 10px 12px;
}

.profile-summary {
    font-size: 11.5px;
    color: #8FA4C7;
}

.copied-btn {
    background-color: #132B23;
    background-image: none;
    border-color: #246B54;
    color: #6EE7B7;
}

.mono-box {
    background-color: #0B0F18;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 8px 12px;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 11px;
    color: #8FB4FF;
}

.status-bar {
    background-color: #0B0E16;
    border-top: 1px solid rgba(255, 255, 255, 0.07);
    padding: 7px 16px;
}

.status-text {
    font-size: 12px;
    color: #8A97B0;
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
    """High-detail Sony ULT WEAR hardware illustration with reactive ambient aura."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(196, 138)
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
            return (0.68, 0.33, 0.98), (0.94, 0.28, 0.62)
        if self.ult_mode == 1:
            return (0.06, 0.72, 0.96), (0.25, 0.52, 0.98)
        if self.anc_on and self.anc_mode == 0:
            return (0.23, 0.54, 0.98), (0.40, 0.45, 0.96)
        if self.anc_on and self.anc_mode == 1:
            return (0.08, 0.76, 0.54), (0.22, 0.85, 0.64)
        return (0.48, 0.58, 0.75), (0.36, 0.45, 0.62)

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        cx = w / 2.0
        cy = h / 2.0 + 4.0
        c1, c2 = self._accent_colors()

        # Layered radial aura
        glow_r = min(w, h) * 0.62
        glow = cairo.RadialGradient(cx, cy - 4.0, 6.0, cx, cy - 4.0, glow_r)
        alpha_main = 0.38 if self.connected else 0.14
        glow.add_color_stop_rgba(0.0, c1[0], c1[1], c1[2], alpha_main)
        glow.add_color_stop_rgba(0.50, c2[0], c2[1], c2[2], alpha_main * 0.48)
        glow.add_color_stop_rgba(1.0, c2[0], c2[1], c2[2], 0.0)
        cr.set_source(glow)
        cr.arc(cx, cy - 4.0, glow_r, 0.0, 2.0 * math.pi)
        cr.fill()

        # Acoustic soundwave arcs when ANC / Ambient is active
        if self.connected and self.anc_on:
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for rad, alpha in [(52.0, 0.48), (61.0, 0.24), (70.0, 0.11)]:
                cr.set_line_width(1.8)
                cr.set_source_rgba(c1[0], c1[1], c1[2], alpha)
                cr.arc(cx - 12.0, cy + 10.0, rad, math.pi * 0.80, math.pi * 1.20)
                cr.stroke()
                cr.arc(cx + 12.0, cy + 10.0, rad, -math.pi * 0.20, math.pi * 0.20)
                cr.stroke()

        # Outer headband metallic arch
        band_r = 41.0
        band_cy = cy + 3.0
        cr.set_line_cap(cairo.LINE_CAP_ROUND)

        # Outer accent halo on headband
        cr.set_line_width(12.0)
        band_halo = cairo.LinearGradient(cx - band_r, band_cy - band_r, cx + band_r, band_cy)
        band_halo.add_color_stop_rgba(0.0, c1[0], c1[1], c1[2], 0.18 if self.connected else 0.05)
        band_halo.add_color_stop_rgba(1.0, c2[0], c2[1], c2[2], 0.18 if self.connected else 0.05)
        cr.set_source(band_halo)
        cr.arc(cx, band_cy, band_r, math.pi * 1.03, math.pi * 1.97)
        cr.stroke()

        # Headband structural body
        cr.set_line_width(9.5)
        band_grad = cairo.LinearGradient(cx - band_r, band_cy - band_r, cx + band_r, band_cy)
        if self.connected:
            band_grad.add_color_stop_rgb(0.0, 0.20, 0.25, 0.34)
            band_grad.add_color_stop_rgb(0.5, 0.65, 0.72, 0.84)
            band_grad.add_color_stop_rgb(1.0, 0.20, 0.25, 0.34)
        else:
            band_grad.add_color_stop_rgb(0.0, 0.16, 0.19, 0.25)
            band_grad.add_color_stop_rgb(0.5, 0.33, 0.37, 0.45)
            band_grad.add_color_stop_rgb(1.0, 0.16, 0.19, 0.25)
        cr.set_source(band_grad)
        cr.arc(cx, band_cy, band_r, math.pi * 1.03, math.pi * 1.97)
        cr.stroke()

        # Inner glowing accent strip along headband
        cr.set_line_width(2.6)
        accent_grad = cairo.LinearGradient(cx - band_r, 0.0, cx + band_r, 0.0)
        accent_grad.add_color_stop_rgba(0.0, c1[0], c1[1], c1[2], 0.90 if self.connected else 0.35)
        accent_grad.add_color_stop_rgba(1.0, c2[0], c2[1], c2[2], 0.90 if self.connected else 0.35)
        cr.set_source(accent_grad)
        cr.arc(cx, band_cy + 1.5, band_r - 5.0, math.pi * 1.12, math.pi * 1.88)
        cr.stroke()

        # Earcups & plush cushions
        cup_y = cy - 2.0
        cup_h = 42.0
        cup_w = 18.0
        shell_c = (0.88, 0.92, 0.98) if self.connected else (0.46, 0.51, 0.60)
        cush_c = (0.10, 0.13, 0.19)

        for side in (-1, 1):
            if side == -1:
                cush_x = cx - 35.5
                cup_x = cx - 49.0
                strip_x = cup_x + 4.0
            else:
                cush_x = cx + 26.5
                cup_x = cx + 31.0
                strip_x = cup_x + cup_w - 8.5

            # Ear cushion
            _draw_rounded_rect(cr, cush_x, cup_y + 4.0, 9.0, cup_h - 8.0, 4.5)
            cr.set_source_rgb(*cush_c)
            cr.fill()

            # Metallic earcup shell
            _draw_rounded_rect(cr, cup_x, cup_y, cup_w, cup_h, 9.0)
            cup_grad = cairo.LinearGradient(cup_x, cup_y, cup_x + cup_w, cup_y + cup_h)
            cup_grad.add_color_stop_rgb(
                0.0,
                min(1.0, shell_c[0] + 0.08),
                min(1.0, shell_c[1] + 0.08),
                min(1.0, shell_c[2] + 0.05),
            )
            cup_grad.add_color_stop_rgb(1.0, shell_c[0] * 0.56, shell_c[1] * 0.60, shell_c[2] * 0.68)
            cr.set_source(cup_grad)
            cr.fill_preserve()
            cr.set_source_rgba(0.04, 0.06, 0.10, 0.80)
            cr.set_line_width(1.2)
            cr.stroke()

            # ULT / LED light bar
            _draw_rounded_rect(cr, strip_x, cup_y + 8.5, 4.5, cup_h - 17.0, 2.2)
            cr.set_source(accent_grad)
            cr.fill()

        return False


class BatteryGaugeWidget(Gtk.DrawingArea):
    """Circular battery ring gauge with percentage and charging indicator."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(66, 66)
        self.connected: bool = False
        self.level: int = -1
        self.charging_status: int = 0
        self.connect("draw", self._on_draw)

    def update_battery(self, connected: bool, level: int, charging_status: int) -> None:
        self.connected = connected
        self.level = level
        self.charging_status = charging_status
        self.queue_draw()

    def _on_draw(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = float(widget.get_allocated_width())
        h = float(widget.get_allocated_height())
        cx = w / 2.0
        cy = h / 2.0
        radius = min(w, h) / 2.0 - 6.0

        # Background track
        cr.set_line_width(5.0)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.08)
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
                cr.set_line_width(9.0)
                cr.set_source_rgba(rgb[0], rgb[1], rgb[2], 0.18)
                cr.arc(cx, cy, radius, start, end)
                cr.stroke()

                cr.set_line_width(5.0)
                cr.set_source_rgb(*rgb)
                cr.arc(cx, cy, radius, start, end)
                cr.stroke()

        cr.select_font_face("Noto Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        is_charging = self.charging_status == 1
        is_charged = self.charging_status == 3
        if has_val:
            txt = f"{pct}%"
            cr.set_font_size(13.0)
            ext = cr.text_extents(txt)
            ty = cy + ext.height / 2.0 - (3.5 if (is_charging or is_charged) else 0.0)
            cr.set_source_rgb(0.95, 0.97, 1.0)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, ty)
            cr.show_text(txt)

            if is_charging:
                bolt = "⚡"
                cr.set_font_size(10.0)
                b_ext = cr.text_extents(bolt)
                cr.set_source_rgb(0.99, 0.85, 0.35)
                cr.move_to(cx - b_ext.width / 2.0 - b_ext.x_bearing, cy + 14.0)
                cr.show_text(bolt)
            elif is_charged:
                chk = "✓"
                cr.set_font_size(10.0)
                c_ext = cr.text_extents(chk)
                cr.set_source_rgb(0.30, 0.90, 0.65)
                cr.move_to(cx - c_ext.width / 2.0 - c_ext.x_bearing, cy + 14.0)
                cr.show_text(chk)
        else:
            txt = "—"
            cr.set_font_size(14.0)
            ext = cr.text_extents(txt)
            cr.set_source_rgba(0.58, 0.64, 0.74, 0.85)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height / 2.0)
            cr.show_text(txt)

        return False


class EqCurveWidget(Gtk.DrawingArea):
    """Smooth Cairo frequency-response visualizer for the 6-band Sony EQ."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(-1, 210)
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
        pad_left = 44.0
        pad_right = 24.0
        pad_y = 20.0
        usable_w = max(10.0, w - pad_left - pad_right)
        usable_h = max(10.0, h - 2.0 * pad_y)
        mid_y = pad_y + usable_h / 2.0

        # Recessed studio canvas
        _draw_rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, 14.0)
        bg = cairo.LinearGradient(0.0, 0.0, 0.0, h)
        bg.add_color_stop_rgb(0.0, 0.05, 0.07, 0.11)
        bg.add_color_stop_rgb(1.0, 0.03, 0.05, 0.08)
        cr.set_source(bg)
        cr.fill_preserve()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.07)
        cr.set_line_width(1.0)
        cr.stroke()

        # Horizontal dB grid lines + labels
        cr.select_font_face("Noto Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10.0)
        grid_levels = [
            (0.0, "+10", 0.09),
            (0.25, "+5", 0.05),
            (0.5, "0 dB", 0.25),
            (0.75, "-5", 0.05),
            (1.0, "-10", 0.09),
        ]
        for frac, lbl, alpha in grid_levels:
            y = pad_y + usable_h * frac
            cr.set_line_width(1.2 if frac == 0.5 else 1.0)
            cr.set_source_rgba(0.62, 0.72, 0.90, alpha)
            cr.move_to(pad_left, y)
            cr.line_to(w - pad_right, y)
            cr.stroke()

            cr.set_source_rgba(0.58, 0.67, 0.82, 0.90 if frac == 0.5 else 0.58)
            ext = cr.text_extents(lbl)
            cr.move_to(pad_left - ext.width - 9.0, y + ext.height / 2.0 - 0.5)
            cr.show_text(lbl)

        vals = self.bands if len(self.bands) >= 2 else [0] * 6
        n = len(vals)
        pts = []
        for idx, val in enumerate(vals):
            x = pad_left + usable_w * (idx / (n - 1))
            y = mid_y - (max(-10, min(10, val)) / 10.0) * (usable_h * 0.45)
            pts.append((x, y))

            cr.set_line_width(1.0)
            cr.set_source_rgba(0.62, 0.72, 0.90, 0.06)
            cr.move_to(x, pad_y)
            cr.line_to(x, pad_y + usable_h)
            cr.stroke()

        if self.ult_mode == 2:
            stroke_rgb = (0.85, 0.36, 0.96)
            glow_rgb = (0.93, 0.28, 0.60)
        elif self.ult_mode == 1:
            stroke_rgb = (0.22, 0.76, 0.98)
            glow_rgb = (0.23, 0.51, 0.96)
        else:
            stroke_rgb = (0.36, 0.58, 0.98)
            glow_rgb = (0.42, 0.41, 0.96)

        def trace_spline() -> None:
            cr.move_to(pts[0][0], pts[0][1])
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                cx = (x0 + x1) / 2.0
                cr.curve_to(cx, y0, cx, y1, x1, y1)

        trace_spline()
        cr.line_to(pts[-1][0], mid_y)
        cr.line_to(pts[0][0], mid_y)
        cr.close_path()
        fill_grad = cairo.LinearGradient(0.0, pad_y, 0.0, pad_y + usable_h)
        fill_grad.add_color_stop_rgba(0.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.38)
        fill_grad.add_color_stop_rgba(0.5, glow_rgb[0], glow_rgb[1], glow_rgb[2], 0.09)
        fill_grad.add_color_stop_rgba(1.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.32)
        cr.set_source(fill_grad)
        cr.fill()

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        trace_spline()
        cr.set_source_rgba(glow_rgb[0], glow_rgb[1], glow_rgb[2], 0.24)
        cr.set_line_width(8.5)
        cr.stroke()

        trace_spline()
        line_grad = cairo.LinearGradient(pad_left, 0.0, w - pad_right, 0.0)
        line_grad.add_color_stop_rgb(0.0, stroke_rgb[0], stroke_rgb[1], stroke_rgb[2])
        line_grad.add_color_stop_rgb(1.0, glow_rgb[0], glow_rgb[1], glow_rgb[2])
        cr.set_source(line_grad)
        cr.set_line_width(2.8)
        cr.stroke()

        for x, y in pts:
            cr.arc(x, y, 8.0, 0.0, 2.0 * math.pi)
            cr.set_source_rgba(stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0.24)
            cr.fill()

            cr.arc(x, y, 4.3, 0.0, 2.0 * math.pi)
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
        self.set_default_size(1280, 820)
        self.set_size_request(900, 620)
        # Wayland ignores window positioning, so only center on X11.
        if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"):
            self.set_position(Gtk.WindowPosition.CENTER)

        self._apply_css()

        self._config: Dict[str, Any] = load_config()
        self._updating_ui = False
        self._is_fullscreen = False
        self._connecting = False
        self._manual_disconnect = False
        self._polling_reconnect = False
        self._polling_battery = False
        self._polling_call = False
        self._last_combo_presets: List[int] = []
        self._active_profile_name: Optional[str] = None
        self._discovered: List[Tuple[str, str, int, bool]] = []
        self._client = SonyMdrClient(on_state_changed=self._schedule_ui_update)

        # Debounce timers
        self._eq_timer_id: Optional[int] = None
        self._asm_timer_id: Optional[int] = None
        self._vol_timer_id: Optional[int] = None
        self._call_vol_timer_id: Optional[int] = None
        self._vg_vol_timer_id: Optional[int] = None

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
            self._apply_state_to_ui(self._client.state)
        finally:
            self._updating_ui = False
        self._setup_tray()
        self._refresh_profiles_ui()
        self._agent_server.start()
        self._append_agent_log("SYSTEM", f"Control-Socket bereit: {self._agent_server.socket_path}")

        self.connect("delete-event", self._on_delete_event)
        self.connect("key-press-event", self._on_key_press)
        self.connect("window-state-event", self._on_window_state_event)

        # Periodic battery poll (45s), Auto-Ambient call check (3s) & Auto-Reconnect (15s)
        GLib.timeout_add_seconds(45, self._poll_battery)
        GLib.timeout_add_seconds(3, self._poll_call_status)
        GLib.timeout_add_seconds(15, self._poll_auto_reconnect)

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

    @staticmethod
    def _make_icon_label(icon_name: str, text: str, spacing: int = 7) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
        box.set_halign(Gtk.Align.CENTER)
        img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        box.pack_start(img, False, False, 0)
        if text:
            box.pack_start(Gtk.Label(label=text), False, False, 0)
        return box

    def _build_ui(self) -> None:
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.set_title("Sony Sound Connect")
        hb.set_subtitle("Desktop Studio")
        self.set_titlebar(hb)

        if os.path.exists(ICON_PATH):
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(ICON_PATH, 22, 22, True)
                hb_icon = Gtk.Image.new_from_pixbuf(pix)
                hb_icon.set_margin_start(4)
                hb_icon.set_margin_end(4)
                hb.pack_start(hb_icon)
            except Exception:
                pass

        self.refresh_btn = Gtk.Button()
        self.refresh_btn.add(self._make_icon_label("view-refresh-symbolic", "Aktualisieren"))
        self.refresh_btn.get_style_context().add_class("action-btn")
        self.refresh_btn.connect("clicked", lambda _: self._on_refresh_clicked())
        hb.pack_start(self.refresh_btn)

        self.connect_btn = Gtk.Button(label="Verbinden")
        self.connect_btn.get_style_context().add_class("connect-btn-disconnected")
        self.connect_btn.connect("clicked", lambda _: self._on_connect_toggle())
        hb.pack_end(self.connect_btn)

        self.conn_spinner = Gtk.Spinner()
        self.conn_spinner.set_valign(Gtk.Align.CENTER)
        self.conn_spinner.set_no_show_all(True)
        hb.pack_end(self.conn_spinner)

        self.fullscreen_btn = Gtk.Button()
        self.fullscreen_btn_icon = Gtk.Image.new_from_icon_name("view-fullscreen-symbolic", Gtk.IconSize.BUTTON)
        self.fullscreen_btn.add(self.fullscreen_btn_icon)
        self.fullscreen_btn.set_tooltip_text("Vollbild umschalten (F11)")
        self.fullscreen_btn.get_style_context().add_class("action-btn")
        self.fullscreen_btn.connect("clicked", lambda _: self._toggle_fullscreen())
        hb.pack_end(self.fullscreen_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("main-bg")
        self.add(root)

        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.pack_start(shell, True, True, 0)

        # --- Left Sidebar Rail ---
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        sidebar.get_style_context().add_class("sidebar-panel")
        sidebar.set_size_request(312, -1)
        shell.pack_start(sidebar, False, False, 0)

        # Hardware Hero Card inside Sidebar
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.get_style_context().add_class("hero-card")
        sidebar.pack_start(hero, False, False, 0)

        self.hero_visual = HeadphoneHeroVisual()
        self.hero_visual.set_halign(Gtk.Align.CENTER)
        hero.pack_start(self.hero_visual, False, False, 0)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_row.set_halign(Gtk.Align.CENTER)
        self.conn_dot = Gtk.Box()
        self.conn_dot.get_style_context().add_class("status-dot")
        self.conn_dot.get_style_context().add_class("dot-offline")
        self.conn_dot.set_valign(Gtk.Align.CENTER)
        title_row.pack_start(self.conn_dot, False, False, 0)

        self.model_label = Gtk.Label(label="Suche Kopfhörer…")
        self.model_label.get_style_context().add_class("hero-title")
        self.model_label.set_ellipsize(3)
        title_row.pack_start(self.model_label, False, False, 0)

        self.sub_label = Gtk.Label(label="Nicht verbunden")
        self.sub_label.get_style_context().add_class("hero-sub")
        self.sub_label.set_line_wrap(True)
        self.sub_label.set_justify(Gtk.Justification.CENTER)

        hero.pack_start(title_row, False, False, 0)
        hero.pack_start(self.sub_label, False, False, 0)

        # Battery + Telemetry Sub-Panel
        batt_panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        batt_panel.get_style_context().add_class("sub-panel")
        hero.pack_start(batt_panel, False, False, 0)

        self.battery_gauge = BatteryGaugeWidget()
        self.battery_gauge.set_valign(Gtk.Align.CENTER)
        batt_panel.pack_start(self.battery_gauge, False, False, 0)

        batt_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        batt_info.set_valign(Gtk.Align.CENTER)
        self.batt_title_lbl = Gtk.Label(label="Akkustand", xalign=0)
        self.batt_title_lbl.get_style_context().add_class("batt-title")
        self.batt_sub_lbl = Gtk.Label(label="Nicht verbunden", xalign=0)
        self.batt_sub_lbl.get_style_context().add_class("batt-sub")
        self.batt_sub_lbl.set_line_wrap(True)
        batt_info.pack_start(self.batt_title_lbl, False, False, 0)
        batt_info.pack_start(self.batt_sub_lbl, False, False, 0)
        batt_panel.pack_start(batt_info, True, True, 0)

        # Telemetry badges (symmetric 2x2 Grid)
        badges = Gtk.Grid()
        badges.set_column_homogeneous(True)
        badges.set_row_spacing(6)
        badges.set_column_spacing(6)
        hero.pack_start(badges, False, False, 0)

        self.codec_badge = Gtk.Label(label="Codec: —")
        self.codec_badge.set_halign(Gtk.Align.FILL)
        self.codec_badge.set_xalign(0.5)
        self.codec_badge.get_style_context().add_class("pill-badge")
        self.codec_badge.get_style_context().add_class("pill-codec")
        badges.attach(self.codec_badge, 0, 0, 1, 1)

        self.ult_badge = Gtk.Label(label="ULT: Aus")
        self.ult_badge.set_halign(Gtk.Align.FILL)
        self.ult_badge.set_xalign(0.5)
        self.ult_badge.get_style_context().add_class("pill-badge")
        self.ult_badge.get_style_context().add_class("pill-ult")
        badges.attach(self.ult_badge, 1, 0, 1, 1)

        self.dsee_badge = Gtk.Label(label="DSEE: Aus")
        self.dsee_badge.set_halign(Gtk.Align.FILL)
        self.dsee_badge.set_xalign(0.5)
        self.dsee_badge.get_style_context().add_class("pill-badge")
        badges.attach(self.dsee_badge, 0, 1, 1, 1)

        self.agent_badge = Gtk.Label(label="Agent: Aktiv")
        self.agent_badge.set_halign(Gtk.Align.FILL)
        self.agent_badge.set_xalign(0.5)
        self.agent_badge.get_style_context().add_class("pill-badge")
        badges.attach(self.agent_badge, 1, 1, 1, 1)

        self.device_combo = Gtk.ComboBoxText()
        hero.pack_start(self.device_combo, False, False, 0)

        # Vertical Sidebar Navigation
        nav_hdr = Gtk.Label(label="STEUERUNG", xalign=0)
        nav_hdr.get_style_context().add_class("section-title")
        nav_hdr.set_margin_start(6)
        sidebar.pack_start(nav_hdr, False, False, 0)

        nav_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.pack_start(nav_box, True, True, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(170)

        nav_items = [
            ("sound", "Sound & ANC", "Umgebungsgeräusche & Audio", "audio-headphones-symbolic"),
            ("eq", "EQ & Profile", "Equalizer, ULT & Presets", "audio-x-generic-symbolic"),
            ("devices", "Geräte", "Multipoint & Kopplung", "bluetooth-symbolic"),
            ("system", "System", "Sensoren, Sprache & Energie", "preferences-system-symbolic"),
            ("agent", "Agent & Hotkeys", "Live-Socket & Tastenkürzel", "utilities-terminal-symbolic"),
        ]
        self._nav_buttons: Dict[str, Gtk.RadioButton] = {}
        first_nav: Optional[Gtk.RadioButton] = None
        for page_id, title, sub, icon_name in nav_items:
            btn = Gtk.RadioButton(group=first_nav)
            if first_nav is None:
                first_nav = btn
            btn.set_mode(False)
            btn.get_style_context().add_class("nav-item")

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
            ic = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.LARGE_TOOLBAR)
            ic.set_valign(Gtk.Align.CENTER)
            row.pack_start(ic, False, False, 0)

            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            t_lbl = Gtk.Label(label=title, xalign=0)
            t_lbl.get_style_context().add_class("nav-item-title")
            s_lbl = Gtk.Label(label=sub, xalign=0)
            s_lbl.get_style_context().add_class("nav-item-sub")
            txt.pack_start(t_lbl, False, False, 0)
            txt.pack_start(s_lbl, False, False, 0)
            row.pack_start(txt, True, True, 0)

            btn.add(row)
            btn.connect("toggled", self._on_nav_toggled, page_id)
            nav_box.pack_start(btn, False, False, 0)
            self._nav_buttons[page_id] = btn

        # Sidebar Footer Summary
        sb_footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sb_footer.get_style_context().add_class("sidebar-footer")
        sidebar.pack_end(sb_footer, False, False, 0)

        ar_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ar_k = Gtk.Label(label="Auto-Reconnect", xalign=0)
        ar_k.get_style_context().add_class("row-sub")
        self.sb_autoreconnect_lbl = Gtk.Label(label="Ein")
        self.sb_autoreconnect_lbl.get_style_context().add_class("pill-badge")
        ar_row.pack_start(ar_k, True, True, 0)
        ar_row.pack_end(self.sb_autoreconnect_lbl, False, False, 0)
        sb_footer.pack_start(ar_row, False, False, 0)

        ap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ap_k = Gtk.Label(label="Profil", xalign=0)
        ap_k.get_style_context().add_class("row-sub")
        self.sb_profile_lbl = Gtk.Label(label="—")
        self.sb_profile_lbl.set_ellipsize(3)
        self.sb_profile_lbl.get_style_context().add_class("pill-badge")
        ap_row.pack_start(ap_k, False, False, 0)
        ap_row.pack_end(self.sb_profile_lbl, False, False, 0)
        sb_footer.pack_start(ap_row, False, False, 0)

        # --- Right Main Workspace ---
        workspace = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        workspace.get_style_context().add_class("workspace-bg")
        shell.pack_start(workspace, True, True, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.stack)
        workspace.pack_start(scroll, True, True, 0)

        self.stack.add_named(self._build_sound_tab(), "sound")
        self.stack.add_named(self._build_eq_tab(), "eq")
        self.stack.add_named(self._build_devices_tab(), "devices")
        self.stack.add_named(self._build_system_tab(), "system")
        self.stack.add_named(self._build_agent_tab(), "agent")

        # Bottom Status Bar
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

        hint_lbl = Gtk.Label(label="F11: Vollbild umschalten")
        hint_lbl.get_style_context().add_class("status-text")
        status_bar.pack_end(hint_lbl, False, False, 0)
        root.pack_end(status_bar, False, False, 0)

        self._update_agent_badge()

    def _on_nav_toggled(self, btn: Gtk.RadioButton, page_id: str) -> None:
        if btn.get_active():
            self.stack.set_visible_child_name(page_id)

    def _make_divider(self) -> Gtk.Box:
        div = Gtk.Box()
        div.get_style_context().add_class("row-divider")
        return div

    def _make_page_shell(self, title: str, subtitle: str) -> Tuple[Gtk.Box, Gtk.Grid]:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        outer.set_margin_top(26)
        outer.set_margin_bottom(28)
        outer.set_margin_start(32)
        outer.set_margin_end(32)

        hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        t_lbl = Gtk.Label(label=title, xalign=0)
        t_lbl.get_style_context().add_class("page-title")
        s_lbl = Gtk.Label(label=subtitle, xalign=0)
        s_lbl.get_style_context().add_class("page-subtitle")
        hdr.pack_start(t_lbl, False, False, 0)
        hdr.pack_start(s_lbl, False, False, 0)
        outer.pack_start(hdr, False, False, 0)

        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(18)
        grid.set_row_spacing(18)
        outer.pack_start(grid, True, True, 0)
        return outer, grid

    def _make_card(self, title: str, icon_name: Optional[str] = None) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.get_style_context().add_class("card")
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        accent = Gtk.Box()
        accent.get_style_context().add_class("section-accent")
        accent.set_valign(Gtk.Align.CENTER)
        hdr.pack_start(accent, False, False, 0)
        if icon_name:
            ic = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
            ic.set_valign(Gtk.Align.CENTER)
            hdr.pack_start(ic, False, False, 0)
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

    def _make_kv_row(self, key: str, default_val: str = "—") -> Tuple[Gtk.Box, Gtk.Label]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        k_lbl = Gtk.Label(label=key, xalign=0)
        k_lbl.get_style_context().add_class("row-title")
        v_lbl = Gtk.Label(label=default_val)
        v_lbl.get_style_context().add_class("pill-badge")
        row.pack_start(k_lbl, True, True, 0)
        row.pack_end(v_lbl, False, False, 0)
        return row, v_lbl

    # --- Tabs ---

    def _build_sound_tab(self) -> Gtk.Box:
        page, grid = self._make_page_shell(
            "Sound & Umgebungsgeräusche",
            "Steuere Noise Cancelling, Transparenz, Wiedergabe und Kopfhörer-DSP in Echtzeit",
        )

        # Left column: Ambient Sound Control + Auto-Ambient
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(left_col, 0, 0, 1, 1)

        anc_card = self._make_card("Umgebungsgeräuschsteuerung", "audio-headphones-symbolic")
        left_col.pack_start(anc_card, False, False, 0)

        self.anc_hw_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        anc_card.pack_start(self.anc_hw_box, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_homogeneous(True)
        btn_row.get_style_context().add_class("seg-group")
        self.anc_hw_box.pack_start(btn_row, False, False, 0)

        self.btn_nc = Gtk.RadioButton(group=None)
        self.btn_nc.set_mode(False)
        self.btn_nc.add(self._make_icon_label("audio-volume-muted-symbolic", "Noise Cancelling"))
        self.btn_nc.get_style_context().add_class("seg-btn")
        self.btn_nc.connect("toggled", self._on_anc_mode_toggled)

        self.btn_asm = Gtk.RadioButton(group=self.btn_nc)
        self.btn_asm.set_mode(False)
        self.btn_asm.add(self._make_icon_label("audio-headphones-symbolic", "Umgebung"))
        self.btn_asm.get_style_context().add_class("seg-btn")
        self.btn_asm.connect("toggled", self._on_anc_mode_toggled)

        self.btn_anc_off = Gtk.RadioButton(group=self.btn_nc)
        self.btn_anc_off.set_mode(False)
        self.btn_anc_off.add(self._make_icon_label("media-playback-stop-symbolic", "Aus"))
        self.btn_anc_off.get_style_context().add_class("seg-btn")
        self.btn_anc_off.connect("toggled", self._on_anc_mode_toggled)

        for b in (self.btn_nc, self.btn_asm, self.btn_anc_off):
            btn_row.pack_start(b, True, True, 0)

        self.asm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.asm_box.get_style_context().add_class("sub-panel")
        self.anc_hw_box.pack_start(self.asm_box, False, False, 0)

        lvl_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lvl_t = Gtk.Label(label="Transparenz-Stufe", xalign=0)
        lvl_t.get_style_context().add_class("row-title")
        lvl_hdr.pack_start(lvl_t, True, True, 0)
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

        cycle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        c_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ct = Gtk.Label(label="NC/AMB-Tastenzyklus am Kopfhörer", xalign=0)
        ct.get_style_context().add_class("row-title")
        cs = Gtk.Label(label="Legt fest, durch welche Modi die physische Taste schaltet", xalign=0)
        cs.get_style_context().add_class("row-sub")
        cs.set_line_wrap(True)
        c_txt.pack_start(ct, False, False, 0)
        c_txt.pack_start(cs, False, False, 0)
        self.nc_toggle_combo = Gtk.ComboBoxText()
        for mid, label in NC_AMB_TOGGLE_MODES.items():
            self.nc_toggle_combo.append(str(mid), label)
        self.nc_toggle_combo.set_active_id("2")
        self.nc_toggle_combo.set_valign(Gtk.Align.CENTER)
        self.nc_toggle_combo.connect("changed", self._on_nc_toggle_cycle_changed)
        cycle_row.pack_start(c_txt, True, True, 0)
        cycle_row.pack_end(self.nc_toggle_combo, False, False, 0)
        self.anc_hw_box.pack_start(cycle_row, False, False, 0)

        # App-level Auto-Ambient Card (always interactive)
        auto_card = self._make_card("Auto-Ambient bei Calls / Mikrofon", "audio-input-microphone-symbolic")
        left_col.pack_start(auto_card, False, False, 0)

        auto_amb_row, self.auto_ambient_switch = self._make_switch_row(
            "Automatisch bei Anrufen aktivieren",
            "Wechselt bei Discord, Meet oder Telefonaten automatisch auf Umgebungsgeräusche + Stimme",
            self._on_auto_ambient_toggled,
        )
        auto_on = bool(self._config.get("auto_ambient_on_call", False))
        self.auto_ambient_switch.set_active(auto_on)
        auto_card.pack_start(auto_amb_row, False, False, 0)

        self.auto_amb_lvl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.auto_amb_lvl_box.get_style_context().add_class("sub-panel")
        auto_card.pack_start(self.auto_amb_lvl_box, False, False, 0)

        aa_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        aa_t = Gtk.Label(label="Call-Transparenz-Stufe", xalign=0)
        aa_t.get_style_context().add_class("row-title")
        aa_lvl_init = int(self._config.get("auto_ambient_level", 16))
        self.auto_amb_lvl_label = Gtk.Label(label=str(aa_lvl_init))
        self.auto_amb_lvl_label.get_style_context().add_class("eq-val")
        aa_hdr.pack_start(aa_t, True, True, 0)
        aa_hdr.pack_end(self.auto_amb_lvl_label, False, False, 0)
        self.auto_amb_lvl_box.pack_start(aa_hdr, False, False, 0)

        self.auto_amb_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 20, 1)
        self.auto_amb_scale.set_draw_value(False)
        self.auto_amb_scale.set_value(aa_lvl_init)
        self.auto_amb_scale.connect("value-changed", self._on_auto_ambient_level_changed)
        self.auto_amb_lvl_box.pack_start(self.auto_amb_scale, False, False, 0)
        self.auto_amb_lvl_box.set_sensitive(auto_on)

        # Right column: Playback & Audio Quality stacked
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(right_col, 1, 0, 1, 1)

        self.play_card = self._make_card("Wiedergabe & Lautstärke", "audio-speakers-symbolic")
        right_col.pack_start(self.play_card, False, False, 0)

        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ctrl_row.set_halign(Gtk.Align.CENTER)
        self.play_card.pack_start(ctrl_row, False, False, 0)

        self.play_btn: Optional[Gtk.Button] = None
        self.pause_btn: Optional[Gtk.Button] = None
        for icon_name, tooltip, code, role in [
            ("media-skip-backward-symbolic", "Zurück", 0x03, "prev"),
            ("media-playback-start-symbolic", "Wiedergabe", 0x07, "play"),
            ("media-playback-pause-symbolic", "Pause", 0x01, "pause"),
            ("media-skip-forward-symbolic", "Weiter", 0x02, "next"),
        ]:
            b = Gtk.Button()
            b.add(Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON))
            b.set_tooltip_text(tooltip)
            b.get_style_context().add_class("transport-btn")
            if role == "play":
                b.get_style_context().add_class("transport-btn-main")
                self.play_btn = b
            elif role == "pause":
                self.pause_btn = b
            b.connect("clicked", lambda _, c=code: self._run_bg(self._client.send_playback_control, c))
            ctrl_row.pack_start(b, False, False, 0)

        self.playback_state_lbl = Gtk.Label(label="Status: Bereit")
        self.playback_state_lbl.get_style_context().add_class("row-sub")
        self.playback_state_lbl.set_halign(Gtk.Align.CENTER)
        self.play_card.pack_start(self.playback_state_lbl, False, False, 0)

        self.play_card.pack_start(self._make_divider(), False, False, 0)

        vol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mv_t = Gtk.Label(label="Musik-Lautstärke", xalign=0)
        mv_t.get_style_context().add_class("row-title")
        vol_hdr.pack_start(mv_t, True, True, 0)
        self.music_vol_lbl = Gtk.Label(label="0 / 31")
        self.music_vol_lbl.get_style_context().add_class("eq-val")
        vol_hdr.pack_end(self.music_vol_lbl, False, False, 0)
        self.play_card.pack_start(vol_hdr, False, False, 0)

        self.music_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 31, 1)
        self.music_vol_scale.set_draw_value(False)
        self.music_vol_scale.connect("value-changed", self._on_music_vol_changed)
        self.play_card.pack_start(self.music_vol_scale, False, False, 0)

        cvol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cv_t = Gtk.Label(label="Anruf-Lautstärke", xalign=0)
        cv_t.get_style_context().add_class("row-title")
        cvol_hdr.pack_start(cv_t, True, True, 0)
        self.call_vol_lbl = Gtk.Label(label="0 / 16")
        self.call_vol_lbl.get_style_context().add_class("eq-val")
        cvol_hdr.pack_end(self.call_vol_lbl, False, False, 0)
        self.play_card.pack_start(cvol_hdr, False, False, 0)

        self.call_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 16, 1)
        self.call_vol_scale.set_draw_value(False)
        self.call_vol_scale.connect("value-changed", self._on_call_vol_changed)
        self.play_card.pack_start(self.call_vol_scale, False, False, 0)

        # Audio Quality (DSEE & Connection Priority)
        self.aq_card = self._make_card("Klangqualität (Kopfhörer-DSP)", "audio-x-generic-symbolic")
        right_col.pack_start(self.aq_card, False, False, 0)

        dsee_row, self.dsee_switch = self._make_switch_row(
            "DSEE (Digital Sound Enhancement Engine)",
            "Skaliert komprimierte Musik in Echtzeit hoch (Auto / Aus)",
            self._on_dsee_toggled,
        )
        self.aq_card.pack_start(dsee_row, False, False, 0)
        self.aq_card.pack_start(self._make_divider(), False, False, 0)

        prio_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        p_t = Gtk.Label(label="Bluetooth-Verbindungspriorität", xalign=0)
        p_t.get_style_context().add_class("row-title")
        p_s = Gtk.Label(label="Wähle zwischen maximaler Audio-Bitrate oder störungsfreier Reichweite", xalign=0)
        p_s.get_style_context().add_class("row-sub")
        p_s.set_line_wrap(True)
        prio_col.pack_start(p_t, False, False, 0)
        prio_col.pack_start(p_s, False, False, 0)

        prio_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        prio_row.set_homogeneous(True)
        prio_row.get_style_context().add_class("seg-group")

        self.btn_prio_quality = Gtk.RadioButton.new_with_label(None, "Klangqualität")
        self.btn_prio_quality.set_mode(False)
        self.btn_prio_quality.get_style_context().add_class("seg-btn")
        self.btn_prio_quality.connect("toggled", self._on_prio_toggled)

        self.btn_prio_stable = Gtk.RadioButton.new_with_label_from_widget(
            self.btn_prio_quality, "Stabile Verbindung"
        )
        self.btn_prio_stable.set_mode(False)
        self.btn_prio_stable.get_style_context().add_class("seg-btn")
        self.btn_prio_stable.connect("toggled", self._on_prio_toggled)

        prio_row.pack_start(self.btn_prio_quality, True, True, 0)
        prio_row.pack_start(self.btn_prio_stable, True, True, 0)
        prio_col.pack_start(prio_row, False, False, 0)
        self.aq_card.pack_start(prio_col, False, False, 0)

        return page

    def _build_eq_tab(self) -> Gtk.Box:
        page, grid = self._make_page_shell(
            "Equalizer & Sound-Profile",
            "Passe ULT Power Sound, die 6-Band-Klangkurve und komplette Sound-Profile an",
        )

        # Top-Left: ULT Power Sound
        self.ult_card = self._make_card("ULT Power Sound", "power-profile-performance-symbolic")
        grid.attach(self.ult_card, 0, 0, 1, 1)

        ult_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ult_row.set_homogeneous(True)
        self.ult_card.pack_start(ult_row, True, True, 0)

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

        # Top-Right: Complete Sound Profiles
        prof_card = self._make_card("Komplett-Profile (EQ + ULT + ANC + DSEE)", "view-grid-symbolic")
        grid.attach(prof_card, 1, 0, 1, 1)

        prof_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.profile_combo = Gtk.ComboBoxText()
        self.profile_combo.connect("changed", lambda _: self._update_profile_summary())
        prof_row.pack_start(self.profile_combo, True, True, 0)

        self.apply_profile_btn = Gtk.Button(label="Anwenden")
        self.apply_profile_btn.get_style_context().add_class("primary-btn")
        self.apply_profile_btn.connect("clicked", self._on_apply_profile_clicked)
        prof_row.pack_start(self.apply_profile_btn, False, False, 0)

        self.save_profile_btn = Gtk.Button()
        self.save_profile_btn.add(self._make_icon_label("document-save-symbolic", "Speichern…"))
        self.save_profile_btn.get_style_context().add_class("action-btn")
        self.save_profile_btn.connect("clicked", self._on_save_profile_clicked)
        prof_row.pack_start(self.save_profile_btn, False, False, 0)

        self.overwrite_profile_btn = Gtk.Button()
        self.overwrite_profile_btn.add(Gtk.Image.new_from_icon_name("emblem-synchronizing-symbolic", Gtk.IconSize.BUTTON))
        self.overwrite_profile_btn.set_tooltip_text("Ausgewähltes Profil mit aktuellen Einstellungen überschreiben")
        self.overwrite_profile_btn.get_style_context().add_class("action-btn")
        self.overwrite_profile_btn.connect("clicked", self._on_overwrite_profile_clicked)
        prof_row.pack_start(self.overwrite_profile_btn, False, False, 0)

        del_btn = Gtk.Button()
        del_btn.add(Gtk.Image.new_from_icon_name("edit-delete-symbolic", Gtk.IconSize.BUTTON))
        del_btn.set_tooltip_text("Ausgewähltes Profil löschen")
        del_btn.get_style_context().add_class("danger-btn")
        del_btn.connect("clicked", self._on_delete_profile_clicked)
        prof_row.pack_start(del_btn, False, False, 0)
        prof_card.pack_start(prof_row, False, False, 0)

        self.profile_chips_box = Gtk.FlowBox()
        self.profile_chips_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.profile_chips_box.set_row_spacing(6)
        self.profile_chips_box.set_column_spacing(6)
        prof_card.pack_start(self.profile_chips_box, False, False, 0)

        self.profile_summary_lbl = Gtk.Label(label="", xalign=0)
        self.profile_summary_lbl.get_style_context().add_class("profile-summary")
        prof_card.pack_start(self.profile_summary_lbl, False, False, 0)

        # Bottom Full-Width: Equalizer Studio Card
        self.eq_card = self._make_card("Equalizer Studio (5-Band + Clear Bass)", "audio-x-generic-symbolic")
        grid.attach(self.eq_card, 0, 1, 2, 1)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        plbl = Gtk.Label(label="Kopfhörer-Preset:", xalign=0)
        plbl.get_style_context().add_class("row-title")
        preset_row.pack_start(plbl, False, False, 0)
        self.eq_preset_combo = Gtk.ComboBoxText()
        for pid in [0x00, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0xA0, 0xA1, 0xA2]:
            self.eq_preset_combo.append(str(pid), EQ_PRESET_NAMES.get(pid, f"Preset 0x{pid:02X}"))
        self.eq_preset_combo.connect("changed", self._on_eq_preset_changed)
        preset_row.pack_start(self.eq_preset_combo, True, True, 0)

        reset_eq_btn = Gtk.Button(label="Flat (0 dB)")
        reset_eq_btn.get_style_context().add_class("action-btn")
        reset_eq_btn.connect("clicked", self._on_eq_flat_clicked)
        preset_row.pack_end(reset_eq_btn, False, False, 0)
        self.eq_card.pack_start(preset_row, False, False, 0)

        self.eq_curve = EqCurveWidget()
        self.eq_card.pack_start(self.eq_curve, False, False, 0)

        sliders_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sliders_box.set_homogeneous(True)
        self.eq_card.pack_start(sliders_box, False, False, 0)

        self.eq_scales: List[Gtk.Scale] = []
        self.eq_val_labels: List[Gtk.Label] = []
        self.eq_freq_labels: List[Gtk.Label] = []
        default_freqs = ["Clear Bass", "400 Hz", "1 kHz", "2.5 kHz", "6.3 kHz", "16 kHz"]

        for idx, freq in enumerate(default_freqs):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            col.get_style_context().add_class("eq-channel")
            v_lbl = Gtk.Label(label="0")
            v_lbl.set_halign(Gtk.Align.CENTER)
            v_lbl.get_style_context().add_class("eq-val")
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -10, 10, 1)
            scale.set_inverted(True)
            scale.set_draw_value(False)
            scale.set_size_request(40, 165)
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
        page, grid = self._make_page_shell(
            "Multipoint & Geräte",
            "Verwalte gleichzeitige Bluetooth-Verbindungen, Quellenwechsel und Kopplungen",
        )

        # Left column: Multipoint + Diagnostics
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(left_col, 0, 0, 1, 1)

        self.mp_card = self._make_card("Multipoint-Verbindung", "bluetooth-symbolic")
        left_col.pack_start(self.mp_card, False, False, 0)

        mp_row, self.multipoint_switch = self._make_switch_row(
            "Gleichzeitig mit 2 Geräten verbinden",
            "Nahtloser Wechsel zwischen PC und Smartphone",
            self._on_multipoint_toggled,
        )
        self.mp_card.pack_start(mp_row, False, False, 0)
        self.mp_card.pack_start(self._make_divider(), False, False, 0)

        pair_row, self.pairing_switch = self._make_switch_row(
            "Bluetooth-Kopplungsmodus",
            "Versetzt die Kopfhörer in den Pairing-Modus für ein neues Gerät",
            self._on_pairing_toggled,
        )
        self.mp_card.pack_start(pair_row, False, False, 0)

        diag_card = self._make_card("Verbindungs- & Protokoll-Diagnose", "dialog-information-symbolic")
        left_col.pack_start(diag_card, False, False, 0)

        r_mac, self.diag_mac_lbl = self._make_kv_row("Bluetooth-Adresse (MAC)")
        r_ch, self.diag_ch_lbl = self._make_kv_row("RFCOMM-Kanal")
        r_prio, self.diag_prio_lbl = self._make_kv_row("Verbindungspriorität")
        for idx, r in enumerate((r_mac, r_ch, r_prio)):
            diag_card.pack_start(r, False, False, 0)
            if idx < 2:
                diag_card.pack_start(self._make_divider(), False, False, 0)

        scan_btn = Gtk.Button()
        scan_btn.add(self._make_icon_label("view-refresh-symbolic", "Gekoppelte Sony-Geräte suchen"))
        scan_btn.get_style_context().add_class("action-btn")
        scan_btn.connect("clicked", lambda _: self._discover_and_connect(auto_connect=True))
        diag_card.pack_start(scan_btn, False, False, 0)

        # Right column: Paired Devices List
        list_card = self._make_card("Gekoppelte & verbundene Geräte", "computer-symbolic")
        list_card.set_valign(Gtk.Align.START)
        grid.attach(list_card, 1, 0, 1, 1)

        self.devices_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        list_card.pack_start(self.devices_list_box, False, False, 0)

        return page

    def _build_system_tab(self) -> Gtk.Box:
        page, grid = self._make_page_shell(
            "System, Sensoren & Energie",
            "Konfiguriere Touchpad, Trageerkennung, App-Verhalten und Energieoptionen",
        )

        # Left column: Controls & Sensors + App Behavior
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(left_col, 0, 0, 1, 1)

        ctrl_card = self._make_card("Bedienung & Sensoren", "preferences-system-symbolic")
        left_col.pack_start(ctrl_card, False, False, 0)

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
            "Zeigt Desktop-Meldungen bei 20 %, 10 % Akku und wenn voll geladen",
            self._on_batt_notif_toggled,
        )
        self.batt_notif_switch.set_active(bool(self._config.get("battery_notifications", True)))
        self._hw_sensor_rows = [r1, r2, r3, r4]
        rows = (r1, r2, r3, r4, r5)
        for idx, r in enumerate(rows):
            ctrl_card.pack_start(r, False, False, 0)
            if idx < len(rows) - 1:
                ctrl_card.pack_start(self._make_divider(), False, False, 0)

        app_card = self._make_card("App-Verhalten & Start", "applications-system-symbolic")
        left_col.pack_start(app_card, False, False, 0)

        tray_row, self.minimize_to_tray_switch = self._make_switch_row(
            "Beim Schließen in System-Tray minimieren",
            "Hält Tray-Steuerung, Auto-Ambient und ./ctl-Hotkeys beim Klick auf × aktiv",
            self._on_minimize_to_tray_toggled,
        )
        self.minimize_to_tray_switch.set_active(bool(self._config.get("minimize_to_tray", True)))

        ar_row, self.auto_reconnect_switch = self._make_switch_row(
            "Auto-Reconnect im Hintergrund",
            "Verbindet sich automatisch alle 15 s, sobald gekoppelte Kopfhörer eingeschaltet werden",
            self._on_auto_reconnect_toggled,
        )
        self.auto_reconnect_switch.set_active(bool(self._config.get("auto_reconnect", True)))

        app_card.pack_start(tray_row, False, False, 0)
        app_card.pack_start(self._make_divider(), False, False, 0)
        app_card.pack_start(ar_row, False, False, 0)

        # Right column: Voice Guidance, Hardware Info, Dashboard & Power
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(right_col, 1, 0, 1, 1)

        self.vg_card = self._make_card("Benachrichtigungen & Sprachführung", "audio-input-microphone-symbolic")
        right_col.pack_start(self.vg_card, False, False, 0)

        vg_row, self.vg_switch = self._make_switch_row(
            "Sprachführung & Hinweistöne",
            "Akustische Ansagen für Moduswechsel, Akku & Bluetooth",
            self._on_vg_toggled,
        )
        self.vg_card.pack_start(vg_row, False, False, 0)
        self.vg_card.pack_start(self._make_divider(), False, False, 0)

        vg_lang_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vg_lang_t = Gtk.Label(label="Aktuelle Sprache", xalign=0)
        vg_lang_t.get_style_context().add_class("row-title")
        vg_lang_row.pack_start(vg_lang_t, True, True, 0)
        self.vg_lang_label = Gtk.Label(label="—")
        self.vg_lang_label.get_style_context().add_class("pill-badge")
        vg_lang_row.pack_end(self.vg_lang_label, False, False, 0)
        self.vg_card.pack_start(vg_lang_row, False, False, 0)

        vg_vol_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vg_vol_t = Gtk.Label(label="Lautstärke der Sprachführung", xalign=0)
        vg_vol_t.get_style_context().add_class("row-title")
        vg_vol_hdr.pack_start(vg_vol_t, True, True, 0)
        self.vg_vol_label = Gtk.Label(label="0")
        self.vg_vol_label.get_style_context().add_class("eq-val")
        vg_vol_hdr.pack_end(self.vg_vol_label, False, False, 0)
        self.vg_card.pack_start(vg_vol_hdr, False, False, 0)

        self.vg_vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -2, 2, 1)
        self.vg_vol_scale.set_draw_value(False)
        self.vg_vol_scale.connect("value-changed", self._on_vg_vol_changed)
        self.vg_card.pack_start(self.vg_vol_scale, False, False, 0)

        info_card = self._make_card("Geräte-Informationen", "audio-headphones-symbolic")
        right_col.pack_start(info_card, False, False, 0)

        r_mod, self.sys_model_lbl = self._make_kv_row("Modell")
        r_fw, self.sys_fw_lbl = self._make_kv_row("Firmware-Version")
        r_cod, self.sys_codec_lbl = self._make_kv_row("Aktiver Codec")
        for idx, r in enumerate((r_mod, r_fw, r_cod)):
            info_card.pack_start(r, False, False, 0)
            if idx < 2:
                info_card.pack_start(self._make_divider(), False, False, 0)

        dash_card = self._make_card("Linux System Dashboard", "applications-system-symbolic")
        dash_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dash_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dash_title = Gtk.Label(label="Systemdaten live anzeigen", xalign=0)
        dash_title.get_style_context().add_class("row-title")
        dash_sub = Gtk.Label(
            label="CPU, RAM, GPU, Netzwerk und Prozesse in einem eigenen Fenster",
            xalign=0,
        )
        dash_sub.get_style_context().add_class("row-sub")
        dash_sub.set_line_wrap(True)
        dash_txt.pack_start(dash_title, False, False, 0)
        dash_txt.pack_start(dash_sub, False, False, 0)
        dash_btn = Gtk.Button(label="Dashboard starten")
        dash_btn.get_style_context().add_class("action-btn")
        dash_btn.connect("clicked", self._open_system_dashboard)
        dash_row.pack_start(dash_txt, True, True, 0)
        dash_row.pack_end(dash_btn, False, False, 0)
        dash_card.pack_start(dash_row, False, False, 0)
        right_col.pack_start(dash_card, False, False, 0)

        self.pwr_card = self._make_card("Energie", "system-shutdown-symbolic")
        right_col.pack_start(self.pwr_card, False, False, 0)

        pwr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        pwr_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pt = Gtk.Label(label="Kopfhörer ausschalten", xalign=0)
        pt.get_style_context().add_class("row-title")
        ps = Gtk.Label(label="Schaltet die verbundenen Kopfhörer sofort aus", xalign=0)
        ps.get_style_context().add_class("row-sub")
        pwr_txt.pack_start(pt, False, False, 0)
        pwr_txt.pack_start(ps, False, False, 0)
        pwr_btn = Gtk.Button()
        pwr_btn.add(self._make_icon_label("system-shutdown-symbolic", "Ausschalten"))
        pwr_btn.get_style_context().add_class("danger-btn")
        pwr_btn.connect("clicked", self._on_power_off_clicked)
        pwr_row.pack_start(pwr_txt, True, True, 0)
        pwr_row.pack_end(pwr_btn, False, False, 0)
        self.pwr_card.pack_start(pwr_row, False, False, 0)

        return page

    def _build_agent_tab(self) -> Gtk.Box:
        page, grid = self._make_page_shell(
            "Agenten-Modus & Tastenkürzel",
            "Steuere lokale Automatisierungen per Unix-Socket, CLI und globalen Hotkeys",
        )

        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        grid.attach(left_col, 0, 0, 1, 1)

        # Agent Mode control card
        agent_card = self._make_card("Agenten-Modus (Live-Steuerung)", "utilities-terminal-symbolic")
        left_col.pack_start(agent_card, False, False, 0)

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

        # Global Hotkey Commands card
        hk_card = self._make_card("Globale Tastenkürzel", "input-gaming-symbolic")
        left_col.pack_start(hk_card, False, False, 0)

        hk_hint = Gtk.Label(
            label="Kopiere einen Befehl und trage ihn unter Systemeinstellungen → Kurzbefehle → Benutzerdefinierte Kurzbefehle ein:",
            xalign=0,
        )
        hk_hint.set_line_wrap(True)
        hk_hint.get_style_context().add_class("row-sub")
        hk_card.pack_start(hk_hint, False, False, 0)

        hotkeys = [
            ("ANC / Ambient / Aus umschalten", "./ctl --hotkey toggle-anc", f"{CTL_PATH} --hotkey toggle-anc"),
            ("ULT-Stufe wechseln (Aus / 1 / 2)", "./ctl --hotkey cycle-ult", f"{CTL_PATH} --hotkey cycle-ult"),
            ("Profil: Fokus / Arbeit", './ctl --hotkey profile apply "Fokus / Arbeit"', f'{CTL_PATH} --hotkey profile apply "Fokus / Arbeit"'),
            ("Profil: Bass Power (ULT 2)", './ctl --hotkey profile apply "Bass Power (ULT 2)"', f'{CTL_PATH} --hotkey profile apply "Bass Power (ULT 2)"'),
            ("Profil: Meeting / Call", './ctl --hotkey profile apply "Meeting / Call"', f'{CTL_PATH} --hotkey profile apply "Meeting / Call"'),
        ]
        for title, short_cmd, full_cmd in hotkeys:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("device-row")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            tl = Gtk.Label(label=title, xalign=0)
            tl.get_style_context().add_class("row-title")
            cl = Gtk.Label(label=short_cmd, xalign=0)
            cl.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
            cl.set_tooltip_text(full_cmd)
            cl.get_style_context().add_class("mono-box")
            col.pack_start(tl, False, False, 0)
            col.pack_start(cl, False, False, 0)
            row.pack_start(col, True, True, 0)

            cp_btn = Gtk.Button()
            cp_btn.add(self._make_icon_label("edit-copy-symbolic", "Kopieren"))
            cp_btn.get_style_context().add_class("action-btn")
            cp_btn.set_valign(Gtk.Align.CENTER)
            cp_btn.connect("clicked", self._on_copy_cmd, full_cmd, title)
            row.pack_end(cp_btn, False, False, 0)
            hk_card.pack_start(row, False, False, 0)

        # Right column: Live Activity Log
        log_card = self._make_card("Live-Aktivitätsprotokoll", "dialog-information-symbolic")
        grid.attach(log_card, 1, 0, 1, 1)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_min_content_height(380)
        log_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.agent_log_buf = Gtk.TextBuffer()
        self.agent_log_view = Gtk.TextView(buffer=self.agent_log_buf)
        self.agent_log_view.set_editable(False)
        self.agent_log_view.set_cursor_visible(False)
        self.agent_log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.agent_log_view.set_left_margin(10)
        self.agent_log_view.set_right_margin(10)
        self.agent_log_view.set_top_margin(8)
        self.agent_log_view.set_bottom_margin(8)
        self.agent_log_view.get_style_context().add_class("agent-log")
        log_scroll.add(self.agent_log_view)
        log_card.pack_start(log_scroll, True, True, 0)

        clear_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        clear_btn = Gtk.Button(label="Protokoll leeren")
        clear_btn.get_style_context().add_class("action-btn")
        clear_btn.connect("clicked", lambda _: self.agent_log_buf.set_text(""))
        clear_row.pack_end(clear_btn, False, False, 0)
        log_card.pack_start(clear_row, False, False, 0)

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
                        self._client.state.eq_bands
                        if self._client.state.eq_preset_id in CUSTOM_EQ_PRESETS
                        else None,
                    ),
                )
                menu.append(mi)

            menu.append(Gtk.SeparatorMenuItem())
            prof_root = Gtk.MenuItem(label="Profile")
            self._tray_profiles_submenu = Gtk.Menu()
            prof_root.set_submenu(self._tray_profiles_submenu)
            menu.append(prof_root)

            menu.append(Gtk.SeparatorMenuItem())
            dashboard_item = Gtk.MenuItem(label="Linux System Dashboard")
            dashboard_item.connect("activate", self._open_system_dashboard)
            menu.append(dashboard_item)

            show_item = Gtk.MenuItem(label="Fenster anzeigen")
            show_item.connect("activate", lambda _: self._show_main_window())
            menu.append(show_item)

            quit_item = Gtk.MenuItem(label="Beenden")
            quit_item.connect("activate", lambda _: self._quit_app())
            menu.append(quit_item)

            menu.show_all()
            ind.set_menu(menu)
            self._indicator = ind
        except Exception:
            self._indicator = None

    def _show_main_window(self) -> None:
        self.show_all()
        self.present()

    def _on_delete_event(self, *_args) -> bool:
        if self._config.get("minimize_to_tray", True) and self._indicator is not None:
            self.hide()
            self._set_status("Minimiert in den System-Tray — Steuerung läuft weiter.")
            return True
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

        read_only_cmds = {"ping", "status", "list_profiles", "list_codecs", "show"}
        if cmd not in read_only_cmds and source == "agent":
            if not self._config.get("agent_mode_enabled", True):
                self._append_agent_log(source, f"BLOCKIERT: {cmd} (Agenten-Modus deaktiviert)")
                return {"ok": False, "error": "Agenten-Modus ist in der App deaktiviert."}

        if cmd == "ping":
            return {"ok": True, "result": "pong", "agent_mode": bool(self._config.get("agent_mode_enabled", True))}

        if cmd == "show":
            GLib.idle_add(self._show_main_window)
            return {"ok": True, "result": "Fenster aktiviert"}

        if cmd == "connect":
            if self._connecting:
                return {"ok": False, "error": "Verbindungsaufbau läuft bereits."}
            self._manual_disconnect = False
            self._set_connecting(True)
            try:
                mac = str(args.get("mac", "")).strip()
                if not mac:
                    devs = discover_sony_devices()
                    if not devs:
                        return {"ok": False, "error": "Keine gekoppelten Sony-Kopfhörer gefunden."}
                    chosen = next((d for d in devs if d[3]), devs[0])
                    mac = chosen[0]
                self._client.connect(mac, None)
                self._set_status(
                    f"Verbunden mit {self._client.state.model_name} (FW {self._client.state.firmware_version})"
                )
                self._append_agent_log(source, f"connect({mac}) -> Verbunden ({self._client.state.model_name})")
                return {"ok": True, "state": self._client.state_to_dict()}
            except Exception as exc:
                self._append_agent_log(source, f"connect({mac}) -> Fehler: {exc}")
                return {"ok": False, "error": str(exc)}
            finally:
                self._set_connecting(False)

        if cmd == "disconnect":
            self._manual_disconnect = True
            self._client.disconnect()
            self._set_status("Verbindung getrennt.")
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
            self._client.set_eq_and_ult(
                s.eq_preset_id, ult, s.eq_bands if s.eq_preset_id in CUSTOM_EQ_PRESETS else None
            )
            self._append_agent_log(source, f"set_ult({ULT_MODE_NAMES[ult]})")
            return {"ok": True, "state": self._client.state_to_dict()}

        if cmd == "cycle_ult":
            nxt = (s.ult_mode + 1) % 3
            self._client.set_eq_and_ult(
                s.eq_preset_id, nxt, s.eq_bands if s.eq_preset_id in CUSTOM_EQ_PRESETS else None
            )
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
                pid_use = int(pid) if pid is not None else (
                    s.eq_preset_id if s.eq_preset_id in CUSTOM_EQ_PRESETS else 0xA0
                )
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

            active_id = self.profile_combo.get_active_id()
            if hasattr(self, "profile_chips_box"):
                for child in self.profile_chips_box.get_children():
                    self.profile_chips_box.remove(child)
                for name in profs.keys():
                    chip = Gtk.Button(label=name)
                    chip.get_style_context().add_class("profile-chip")
                    if name == active_id:
                        chip.get_style_context().add_class("profile-chip-active")
                    chip.connect("clicked", self._on_profile_chip_clicked, name)
                    self.profile_chips_box.add(chip)
                self.profile_chips_box.show_all()

            self._update_profile_summary()

            # Mirror into tray submenu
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

    def _update_profile_summary(self) -> None:
        if not hasattr(self, "profile_summary_lbl"):
            return
        name = self.profile_combo.get_active_id()
        p = self._config.get("profiles", {}).get(name) if name else None
        if not p:
            self.profile_summary_lbl.set_text("")
            return
        anc_map = {"nc": "ANC Ein", "ambient": f"Umgebung ({p.get('asm_level', 16)})", "off": "ANC Aus"}
        anc_txt = anc_map.get(str(p.get("anc_mode", "nc")), "ANC")
        ult_val = int(p.get("ult_mode", 0))
        ult_txt = ULT_MODE_NAMES.get(ult_val, "ULT Aus")
        dsee_txt = "DSEE Auto" if p.get("dsee", False) else "DSEE Aus"
        self.profile_summary_lbl.set_text(f"Vorschau ({name}):  {anc_txt}  •  {ult_txt}  •  {dsee_txt}")

    def _on_profile_chip_clicked(self, _btn: Gtk.Button, name: str) -> None:
        self._updating_ui = True
        self.profile_combo.set_active_id(name)
        self._updating_ui = False
        self._refresh_profiles_ui()
        self._run_bg(self._apply_profile_by_name, name)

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
        use_bands = eq_bands if (isinstance(eq_bands, list) and eq_pid in CUSTOM_EQ_PRESETS) else None
        self._client.set_eq_and_ult(eq_pid, ult_mode, use_bands)

        if "dsee" in p:
            self._client.set_dsee(bool(p["dsee"]))

        self._active_profile_name = name
        GLib.idle_add(self._update_sidebar_footer)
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
            "eq_preset_id": s.eq_preset_id
            if (s.eq_preset_id in CUSTOM_EQ_PRESETS or not any(s.eq_bands))
            else 0xA0,
            "eq_bands": list(s.eq_bands),
            "dsee": s.dsee_setting == 1,
        }
        save_config(self._config)
        GLib.idle_add(self._refresh_profiles_ui)
        GLib.idle_add(self.profile_combo.set_active_id, name)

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

    def _set_connecting(self, active: bool) -> None:
        self._connecting = active

        def do_spin():
            if hasattr(self, "conn_spinner"):
                if active:
                    self.conn_spinner.show()
                    self.conn_spinner.start()
                else:
                    self.conn_spinner.stop()
                    self.conn_spinner.hide()
            return False

        GLib.idle_add(do_spin)

    def _update_sidebar_footer(self) -> bool:
        if hasattr(self, "sb_autoreconnect_lbl"):
            ar_on = bool(self._config.get("auto_reconnect", True))
            self.sb_autoreconnect_lbl.set_text("Ein" if ar_on else "Aus")
            ctx = self.sb_autoreconnect_lbl.get_style_context()
            ctx.remove_class("pill-agent-on")
            ctx.remove_class("pill-agent-off")
            ctx.add_class("pill-agent-on" if ar_on else "pill-agent-off")
        if hasattr(self, "sb_profile_lbl"):
            self.sb_profile_lbl.set_text(self._active_profile_name or "—")
        return False

    def _discover_and_connect(self, auto_connect: bool = False) -> None:
        if self._connecting:
            return
        if auto_connect:
            self._manual_disconnect = False
        self._set_connecting(True)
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
                self._connect_device(chosen[0], chosen[2], chosen[1], from_discovery=True)
            else:
                self._set_connecting(False)
                if not devs:
                    self._set_status("Keine gekoppelten Sony-MDR-Kopfhörer gefunden.")

        threading.Thread(target=worker, daemon=True).start()

    def _connect_device(self, mac: str, channel: int, name: str = "", from_discovery: bool = False) -> None:
        if self._connecting and not from_discovery:
            return
        self._manual_disconnect = False
        self._set_connecting(True)
        self._set_status(f"Verbinde mit {name or mac} (RFCOMM Kanal {channel})…")

        def worker():
            try:
                self._client.connect(mac, channel)
                self._set_status(
                    f"Verbunden mit {self._client.state.model_name} (FW {self._client.state.firmware_version})"
                )
            except Exception as exc:
                self._set_status(f"Verbindung fehlgeschlagen: {exc}")
                self._schedule_ui_update(self._client.state)
            finally:
                self._set_connecting(False)

        if from_discovery:
            worker()
        else:
            threading.Thread(target=worker, daemon=True).start()

    def _poll_auto_reconnect(self) -> bool:
        if self._client.state.connected or self._connecting or self._polling_reconnect:
            return True
        if not self._config.get("auto_reconnect", True):
            return True
        self._polling_reconnect = True

        def worker():
            try:
                devs = discover_sony_devices()
                self._discovered = devs
                connected_dev = next((d for d in devs if d[3]), None)
                if connected_dev is None:
                    # Headphones actually disconnected from BlueZ; re-arm auto-reconnect for next power-on
                    self._manual_disconnect = False
                    return
                if self._manual_disconnect:
                    return
                if not self._client.state.connected and not self._connecting:
                    self._append_agent_log("AUTO-CONNECT", f"Kopfhörer erkannt ({connected_dev[1]}) → Verbinde…")
                    self._connect_device(connected_dev[0], connected_dev[2], connected_dev[1])
            finally:
                self._polling_reconnect = False

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _on_connect_toggle(self) -> None:
        if self._client.state.connected:
            self._manual_disconnect = True
            self._client.disconnect()
            self._set_status("Verbindung getrennt.")
        else:
            self._manual_disconnect = False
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
        else:
            self._discover_and_connect(auto_connect=True)

    def _refresh_and_report(self) -> None:
        self._client.refresh_all()
        self._set_status(f"Status aktualisiert — {self._client.state.model_name}")

    def _poll_battery(self) -> bool:
        if self._client.state.connected and not self._polling_battery:
            self._polling_battery = True

            def worker():
                try:
                    self._client.refresh_battery()
                finally:
                    self._polling_battery = False

            threading.Thread(target=worker, daemon=True).start()
        return True

    def _poll_call_status(self) -> bool:
        if not self._client.state.connected:
            self._call_auto_engaged = False
            self._saved_anc_before_call = None
            return True
        if not self._config.get("auto_ambient_on_call", False) or self._polling_call:
            return True
        self._polling_call = True

        def worker():
            try:
                active = is_call_or_mic_active(self._client.state.mac)
                s = self._client.state
                if not s.connected:
                    return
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
            finally:
                self._polling_call = False

        threading.Thread(target=worker, daemon=True).start()
        return True

    def _check_battery_notifications(self, s: HeadphoneState) -> None:
        if not s.connected or s.battery_level < 0 or not self._config.get("battery_notifications", True):
            return
        lvl = s.battery_level
        if s.charging_status in (1, 3):
            self._notified_low_20 = False
            self._notified_low_10 = False
            if (s.charging_status == 3 or lvl >= 100) and not self._notified_full:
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
            if hasattr(self, "minimize_to_tray_switch"):
                self.minimize_to_tray_switch.set_active(bool(self._config.get("minimize_to_tray", True)))
            if hasattr(self, "auto_reconnect_switch"):
                self.auto_reconnect_switch.set_active(bool(self._config.get("auto_reconnect", True)))
            self._update_agent_badge()
            self._update_sidebar_footer()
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
            self.battery_gauge.update_battery(s.connected, s.battery_level, s.charging_status)
            if not s.connected:
                self.batt_title_lbl.set_text("Akkustand")
                self.batt_sub_lbl.set_text("Nicht verbunden")
            elif s.battery_level >= 0:
                self.batt_title_lbl.set_text(f"Akku: {s.battery_level}%")
                if s.charging_status == 1:
                    self.batt_sub_lbl.set_text("Wird geladen")
                elif s.charging_status == 3:
                    self.batt_sub_lbl.set_text("Voll geladen")
                else:
                    self.batt_sub_lbl.set_text("Betriebsbereit")
            else:
                self.batt_title_lbl.set_text("Akkustand")
                self.batt_sub_lbl.set_text("Wird gelesen…")

            self.codec_badge.set_text(f"Codec: {s.codec if s.connected else '—'}")
            self.ult_badge.set_text("ULT: Aus" if s.ult_mode == 0 else f"ULT {s.ult_mode}")
            dsee_txt = "Aktiv" if s.dsee_active else ("Auto" if s.dsee_setting == 1 else "Aus")
            self.dsee_badge.set_text(f"DSEE: {dsee_txt}")
            self._update_agent_badge()
            self._update_sidebar_footer()

            # Enable/disable hardware-dependent controls cleanly
            for w in (
                self.anc_hw_box,
                self.play_card,
                self.aq_card,
                self.ult_card,
                self.eq_card,
                self.mp_card,
                self.vg_card,
                self.pwr_card,
                self.apply_profile_btn,
                self.save_profile_btn,
                self.overwrite_profile_btn,
                self.profile_chips_box,
                *self._hw_sensor_rows,
            ):
                w.set_sensitive(s.connected)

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
            self.nc_toggle_combo.set_active_id(str(s.nc_amb_toggle_mode) if s.connected else "2")

            # Playback status & Volume
            if self.play_btn and self.pause_btn:
                self.play_btn.get_style_context().remove_class("transport-btn-main")
                self.pause_btn.get_style_context().remove_class("transport-btn-main")
                if s.connected and s.playback_status == 1:
                    self.play_btn.get_style_context().add_class("transport-btn-main")
                    self.playback_state_lbl.set_text("Status: Wiedergabe läuft")
                elif s.connected and s.playback_status == 2:
                    self.pause_btn.get_style_context().add_class("transport-btn-main")
                    self.playback_state_lbl.set_text("Status: Pausiert")
                elif s.connected:
                    self.play_btn.get_style_context().add_class("transport-btn-main")
                    self.playback_state_lbl.set_text("Status: Gestoppt")
                else:
                    self.play_btn.get_style_context().add_class("transport-btn-main")
                    self.playback_state_lbl.set_text("Status: Nicht verbunden")

            self.music_vol_scale.set_range(0, max(1, s.music_volume_max))
            self.music_vol_scale.set_value(s.music_volume)
            self.music_vol_lbl.set_text(f"{s.music_volume} / {s.music_volume_max}")

            self.call_vol_scale.set_range(0, max(1, s.call_volume_max))
            self.call_vol_scale.set_value(s.call_volume)
            self.call_vol_lbl.set_text(f"{s.call_volume} / {s.call_volume_max}")

            # Audio quality
            self.dsee_switch.set_active(s.dsee_setting == 1)
            if s.connection_priority == 1:
                self.btn_prio_stable.set_active(True)
            else:
                self.btn_prio_quality.set_active(True)

            # Diagnostics & System Info
            self.diag_mac_lbl.set_text(s.mac if s.connected and s.mac else "—")
            self.diag_ch_lbl.set_text(f"Kanal {s.channel}" if s.connected else "—")
            self.diag_prio_lbl.set_text(
                ("Stabile Verbindung" if s.connection_priority == 1 else "Klangqualität") if s.connected else "—"
            )
            self.sys_model_lbl.set_text(s.model_name if s.connected else "—")
            self.sys_fw_lbl.set_text(s.firmware_version if s.connected and s.firmware_version else "—")
            self.sys_codec_lbl.set_text(s.codec if s.connected else "—")

            # ULT Mode
            if s.ult_mode == 1:
                self.btn_ult1.set_active(True)
            elif s.ult_mode == 2:
                self.btn_ult2.set_active(True)
            else:
                self.btn_ult0.set_active(True)

            # EQ: dynamically sync preset dropdown with capabilities reported by headphones
            avail_presets = list(s.eq_available_presets)
            if s.eq_preset_id not in avail_presets:
                avail_presets.append(s.eq_preset_id)
            if avail_presets != self._last_combo_presets:
                self.eq_preset_combo.remove_all()
                for pid in avail_presets:
                    self.eq_preset_combo.append(str(pid), EQ_PRESET_NAMES.get(pid, f"Preset 0x{pid:02X}"))
                self._last_combo_presets = avail_presets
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
                empty_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                empty_box.get_style_context().add_class("sub-panel")
                e_ic = Gtk.Image.new_from_icon_name("bluetooth-symbolic", Gtk.IconSize.DND)
                e_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                et = Gtk.Label(
                    label="Keine Multipoint-Geräte gemeldet" if s.connected else "Kopfhörer nicht verbunden",
                    xalign=0,
                )
                et.get_style_context().add_class("row-title")
                es = Gtk.Label(
                    label=(
                        "Aktiviere Multipoint oder kopple ein zweites Gerät, um hier zwischen Audioquellen zu wechseln."
                        if s.connected
                        else "Verbinde deine Kopfhörer, um gekoppelte Geräte und die aktive Audioquelle zu verwalten."
                    ),
                    xalign=0,
                )
                es.set_line_wrap(True)
                es.get_style_context().add_class("row-sub")
                e_txt.pack_start(et, False, False, 0)
                e_txt.pack_start(es, False, False, 0)
                empty_box.pack_start(e_ic, False, False, 0)
                empty_box.pack_start(e_txt, True, True, 0)
                self.devices_list_box.pack_start(empty_box, False, False, 0)
            else:
                for dev in s.paired_devices:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                    row.get_style_context().add_class("device-row")
                    if dev.connected:
                        row.get_style_context().add_class("device-row-connected")
                    lname = dev.name.lower()
                    if any(k in lname for k in ("phone", "pixel", "iphone", "galaxy", "android", "oneplus", "xiaomi")):
                        dev_icon_name = "phone-symbolic"
                    elif any(k in lname for k in ("linux", "desktop", "laptop", "pc", "thinkpad", "mac", "workstation")):
                        dev_icon_name = "computer-symbolic"
                    else:
                        dev_icon_name = "bluetooth-active-symbolic" if dev.connected else "bluetooth-symbolic"
                    dev_ic = Gtk.Image.new_from_icon_name(dev_icon_name, Gtk.IconSize.LARGE_TOOLBAR)
                    dev_ic.set_valign(Gtk.Align.CENTER)
                    row.pack_start(dev_ic, False, False, 0)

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
        active = sw.get_active()
        self._config["auto_ambient_on_call"] = active
        save_config(self._config)
        if hasattr(self, "auto_amb_lvl_box"):
            self.auto_amb_lvl_box.set_sensitive(active)
        self._set_status("Auto-Ambient bei Calls: " + ("Ein" if active else "Aus"))

    def _on_auto_ambient_level_changed(self, scale: Gtk.Scale) -> None:
        lvl = int(round(scale.get_value()))
        self.auto_amb_lvl_label.set_text(str(lvl))
        if self._updating_ui:
            return
        self._config["auto_ambient_level"] = lvl
        save_config(self._config)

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
            if self._active_profile_name == name:
                self._active_profile_name = None
                self._update_sidebar_footer()
            save_config(self._config)
            self._refresh_profiles_ui()
            self._set_status(f"Profil '{name}' gelöscht.")

    def _on_overwrite_profile_clicked(self, _btn) -> None:
        name = self.profile_combo.get_active_id()
        if not name:
            return
        self._save_current_as_profile(name)
        self._set_status(f"Profil '{name}' mit aktuellen Einstellungen aktualisiert.")

    def _on_ult_toggled(self, btn: Gtk.RadioButton) -> None:
        if self._updating_ui or not btn.get_active():
            return
        ult = 0 if btn is self.btn_ult0 else (1 if btn is self.btn_ult1 else 2)
        bands = [int(round(sc.get_value())) for sc in self.eq_scales]
        self.eq_curve.update_data(bands, ult)
        pid = self._client.state.eq_preset_id
        self._run_bg(self._client.set_eq_and_ult, pid, ult, bands if pid in CUSTOM_EQ_PRESETS else None)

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
            if pid not in CUSTOM_EQ_PRESETS:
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
        if pid not in CUSTOM_EQ_PRESETS:
            pid = 0xA0
        self._run_bg(self._client.set_eq_and_ult, pid, self._client.state.ult_mode, zeros)

    def _on_dsee_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_dsee, sw.get_active())

    def _on_prio_toggled(self, btn: Gtk.RadioButton) -> None:
        if not self._updating_ui and btn.get_active():
            self._run_bg(self._client.set_connection_priority, btn is self.btn_prio_stable)

    def _toggle_fullscreen(self) -> None:
        if self._is_fullscreen:
            self.unfullscreen()
        else:
            self.fullscreen()

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_F11:
            self._toggle_fullscreen()
            return True
        if event.keyval == Gdk.KEY_Escape and self._is_fullscreen:
            self.unfullscreen()
            return True
        return False

    def _on_window_state_event(self, _widget: Gtk.Widget, event: Gdk.EventWindowState) -> bool:
        self._is_fullscreen = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        icon_name = "view-restore-symbolic" if self._is_fullscreen else "view-fullscreen-symbolic"
        if hasattr(self, "fullscreen_btn_icon"):
            self.fullscreen_btn_icon.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        return False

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

    def _on_minimize_to_tray_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._config["minimize_to_tray"] = sw.get_active()
            save_config(self._config)
            self._set_status("Beim Schließen in Tray minimieren: " + ("Ein" if sw.get_active() else "Aus"))

    def _on_auto_reconnect_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._config["auto_reconnect"] = sw.get_active()
            save_config(self._config)
            self._update_sidebar_footer()
            self._set_status("Auto-Reconnect: " + ("Ein" if sw.get_active() else "Aus"))

    def _on_pairing_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_pairing_mode, sw.get_active())

    def _on_vg_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if not self._updating_ui:
            self._run_bg(self._client.set_voice_guidance_enabled, sw.get_active())

    def _on_vg_vol_changed(self, scale: Gtk.Scale) -> None:
        v = int(round(scale.get_value()))
        self.vg_vol_label.set_text(f"{v:+d}" if v != 0 else "0")
        if self._updating_ui:
            return
        if self._vg_vol_timer_id is not None:
            GLib.source_remove(self._vg_vol_timer_id)

        def send():
            self._vg_vol_timer_id = None
            self._run_bg(self._client.set_voice_guidance_volume, v, True)
            return False

        self._vg_vol_timer_id = GLib.timeout_add(120, send)

    def _on_agent_mode_toggled(self, sw: Gtk.Switch, _pspec) -> None:
        if self._updating_ui:
            return
        enabled = sw.get_active()
        self._config["agent_mode_enabled"] = enabled
        save_config(self._config)
        self._update_agent_badge()
        self._append_agent_log("SYSTEM", "Agenten-Modus AKTIVIERT" if enabled else "Agenten-Modus GESPERRT")
        self._set_status("Agenten-Modus: " + ("Aktiv" if enabled else "Deaktiviert"))

    def _open_system_dashboard(self, *_args) -> None:
        candidates = [
            shutil.which("system-dashboard"),
            os.path.expanduser("~/.local/bin/system-dashboard"),
            "/usr/local/bin/system-dashboard",
            "/usr/bin/system-dashboard",
            os.path.abspath(os.path.join(APP_DIR, "..", "system-dashboard", "run.sh")),
        ]
        executable = next(
            (
                path
                for path in candidates
                if path and os.path.isfile(path) and os.access(path, os.X_OK)
            ),
            None,
        )
        if executable is None:
            self._set_status("Linux System Dashboard ist nicht installiert.")
            return
        try:
            subprocess.Popen(
                [executable],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            self._set_status(f"System-Dashboard konnte nicht gestartet werden: {exc}")
            return
        self._set_status("Linux System Dashboard gestartet.")

    def _on_copy_cmd(self, btn: Gtk.Button, cmd: str, title: str) -> None:
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(cmd, -1)
        self._set_status(f"Befehl kopiert ({title})")

        for child in btn.get_children():
            btn.remove(child)
        btn.add(self._make_icon_label("emblem-ok-symbolic", "Kopiert"))
        btn.get_style_context().add_class("copied-btn")
        btn.show_all()

        def reset_btn() -> bool:
            if btn.get_parent() is not None:
                for ch in btn.get_children():
                    btn.remove(ch)
                btn.add(self._make_icon_label("edit-copy-symbolic", "Kopieren"))
                btn.get_style_context().remove_class("copied-btn")
                btn.show_all()
            return False

        GLib.timeout_add(1500, reset_btn)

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
    # Single-instance check: if an instance is already running (e.g. minimized in tray), focus its window
    sock_path = default_socket_path()
    if os.path.exists(sock_path):
        resp = send_rpc({"cmd": "show", "source": "cli"}, socket_path=sock_path, timeout=1.0)
        if resp.get("ok"):
            return 0
    GLib.set_prgname("sony-sound-connect")
    GLib.set_application_name("Sony Sound Connect Desktop")
    if os.path.exists(ICON_PATH):
        try:
            Gtk.Window.set_default_icon_from_file(ICON_PATH)
        except Exception:
            Gtk.Window.set_default_icon_name("audio-headphones")
    win = SoundConnectWindow()
    win.show_all()
    win.maximize()
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
