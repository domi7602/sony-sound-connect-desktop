"""Linux Desktop integration for Sony Sound Connect Desktop.

Handles:
- Persistent user config & unlimited local Sound Profiles (EQ + ULT + ANC + DSEE)
- PipeWire / PulseAudio Bluetooth codec & profile switching via pactl
- Active microphone / call detection for Auto-Ambient mode
- Cinnamon desktop notifications via notify-send
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "sony-sound-connect-desktop")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(APP_DIR, "icon.svg")

DEFAULT_PROFILES: Dict[str, Dict[str, Any]] = {
    "Fokus / Arbeit": {
        "anc_mode": "nc",
        "asm_level": 15,
        "asm_voice_focus": False,
        "ult_mode": 0,
        "eq_preset_id": 0xA0,
        "eq_bands": [0, 0, 1, 1, 0, 0],
        "dsee": True,
    },
    "Musik (ULT 1 Deep)": {
        "anc_mode": "nc",
        "asm_level": 15,
        "asm_voice_focus": False,
        "ult_mode": 1,
        "eq_preset_id": 0xA0,
        "eq_bands": [2, 1, 0, 1, 2, 2],
        "dsee": True,
    },
    "Bass Power (ULT 2)": {
        "anc_mode": "nc",
        "asm_level": 15,
        "asm_voice_focus": False,
        "ult_mode": 2,
        "eq_preset_id": 0xA0,
        "eq_bands": [4, 2, 0, 1, 2, 3],
        "dsee": True,
    },
    "Gaming (Schritte & Klarheit)": {
        "anc_mode": "nc",
        "asm_level": 15,
        "asm_voice_focus": False,
        "ult_mode": 0,
        "eq_preset_id": 0xA0,
        "eq_bands": [-2, -1, 1, 4, 5, 3],
        "dsee": False,
    },
    "Film / Kino": {
        "anc_mode": "nc",
        "asm_level": 15,
        "asm_voice_focus": False,
        "ult_mode": 1,
        "eq_preset_id": 0xA0,
        "eq_bands": [3, 1, 2, 3, 2, 2],
        "dsee": True,
    },
    "Meeting / Call": {
        "anc_mode": "ambient",
        "asm_level": 16,
        "asm_voice_focus": True,
        "ult_mode": 0,
        "eq_preset_id": 0xA0,
        "eq_bands": [-3, 1, 4, 5, 2, 0],
        "dsee": False,
    },
}


def _c_env() -> Dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    env["LANGUAGE"] = "C"
    return env


def load_config() -> Dict[str, Any]:
    default_cfg: Dict[str, Any] = {
        "agent_mode_enabled": True,
        "auto_ambient_on_call": False,
        "auto_ambient_level": 16,
        "battery_notifications": True,
        "minimize_to_tray": True,
        "auto_reconnect": True,
        "profiles": copy.deepcopy(DEFAULT_PROFILES),
    }
    try:
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged = dict(default_cfg)
                merged.update(data)
                if not isinstance(merged.get("profiles"), dict) or not merged["profiles"]:
                    merged["profiles"] = copy.deepcopy(DEFAULT_PROFILES)
                else:
                    # Migrate legacy broken "Meeting / Call" preset 0x17 + custom bands -> 0xA0 (Custom)
                    mc = merged["profiles"].get("Meeting / Call")
                    if isinstance(mc, dict) and mc.get("eq_preset_id") == 0x17 and isinstance(mc.get("eq_bands"), list):
                        mc["eq_preset_id"] = 0xA0
                return merged
    except Exception:
        pass
    return default_cfg


def save_config(cfg: Dict[str, Any]) -> None:
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
    except Exception:
        pass


@dataclass
class AudioProfile:
    name: str
    description: str
    available: bool


def _bluez_card_name(mac: str) -> str:
    return f"bluez_card.{mac.upper().replace(':', '_')}"


def get_audio_profiles(mac: str) -> Tuple[str, List[AudioProfile], str]:
    """Return (card_name, available_profiles, active_profile_name) via pactl."""
    card = _bluez_card_name(mac)
    profiles: List[AudioProfile] = []
    active = ""
    if not mac:
        return card, profiles, active
    try:
        out = subprocess.check_output(
            ["pactl", "list", "cards"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=4,
            env=_c_env(),
        )
    except Exception:
        return card, profiles, active

    # Locate the matching card block
    blocks = re.split(r"\nCard #\d+\n", "\n" + out)
    target_block = None
    for blk in blocks:
        if f"Name: {card}" in blk:
            target_block = blk
            break
    if not target_block:
        return card, profiles, active

    in_profiles = False
    for line in target_block.splitlines():
        s = line.strip()
        if s.startswith("Profiles:"):
            in_profiles = True
            continue
        if s.startswith("Active Profile:"):
            in_profiles = False
            active = s.split(":", 1)[1].strip()
            continue
        if s.startswith("Ports:") or s.startswith("Properties:"):
            in_profiles = False
            continue
        if in_profiles and ":" in s:
            pname, rest = s.split(":", 1)
            pname = pname.strip()
            rest = rest.strip()
            avail = "available: no" not in rest
            desc = re.sub(r"\s*\(sinks:.*$", "", rest).strip()
            if avail and pname != "off":
                profiles.append(AudioProfile(name=pname, description=desc, available=avail))

    return card, profiles, active


def set_audio_profile(mac: str, profile_name: str) -> Tuple[bool, str]:
    """Switch PipeWire/PulseAudio Bluetooth card profile/codec."""
    if not mac:
        return False, "Kein Bluetooth-Gerät verbunden."
    card = _bluez_card_name(mac)
    try:
        res = subprocess.run(
            ["pactl", "set-card-profile", card, profile_name],
            capture_output=True,
            text=True,
            timeout=5,
            env=_c_env(),
        )
        if res.returncode == 0:
            return True, f"Audio-Profil gewechselt: {profile_name}"
        return False, (res.stderr or res.stdout or "pactl Fehler").strip()
    except Exception as exc:
        return False, str(exc)


def _get_monitor_source_ids() -> Set[str]:
    """Return PipeWire/PulseAudio numeric source IDs that are output `.monitor` sources."""
    monitors: Set[str] = set()
    try:
        out = subprocess.check_output(
            ["pactl", "list", "sources", "short"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
            env=_c_env(),
        )
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[1].strip().endswith(".monitor"):
                monitors.add(parts[0].strip())
    except Exception:
        pass
    return monitors


def is_call_or_mic_active(mac: str) -> bool:
    """Detect whether the headset is in HFP call mode or an app is actively recording a real microphone."""
    if mac:
        _, _, active = get_audio_profiles(mac)
        if active.startswith("headset-head-unit"):
            return True
    try:
        monitor_ids = _get_monitor_source_ids()
        out = subprocess.check_output(
            ["pactl", "list", "source-outputs"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
            env=_c_env(),
        )
        # Ignore desktop peak meters and sink `.monitor` captures (OBS, screen audio share, visualizers)
        blocks = re.split(r"\nSource Output #\d+\n", "\n" + out)
        for blk in blocks[1:]:
            lower = blk.lower()
            if "corked: yes" in lower:
                continue
            if (
                'media.name = "peak detect"' in lower
                or 'application.id = "org.pulseaudio.pavucontrol"' in lower
                or "stream/input/audio/internal" in lower
            ):
                continue
            src_match = re.search(r"(?m)^\s*Source:\s*(\S+)", blk)
            if not src_match:
                continue
            src_id = src_match.group(1).strip()
            if src_id in monitor_ids or src_id.endswith(".monitor"):
                continue
            return True
    except Exception:
        pass
    return False


def send_notification(title: str, body: str, urgency: str = "normal") -> None:
    """Show a native Cinnamon desktop notification via notify-send."""
    cmd = ["notify-send", "-a", "Sony Sound Connect", "-u", urgency]
    if os.path.exists(ICON_PATH):
        cmd.extend(["-i", ICON_PATH])
    else:
        cmd.extend(["-i", "audio-headphones"])
    cmd.extend([title, body])
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
