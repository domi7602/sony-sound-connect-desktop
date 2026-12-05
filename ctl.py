#!/usr/bin/env python3
"""CLI & Hotkey controller for Sony Sound Connect Desktop (Agent Mode bridge)."""

from __future__ import annotations

import argparse
import json
import sys

from agent_server import send_rpc


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ctl",
        description="Live-Steuerung für Sony Sound Connect Desktop (Agenten-Modus & Hotkeys)",
    )
    parser.add_argument(
        "--source",
        choices=["agent", "hotkey", "cli"],
        default="agent",
        help="Aufrufer-Quelle (agent prüft den Agenten-Modus-Schalter; hotkey für Cinnamon-Tastenkürzel)",
    )
    parser.add_argument("--hotkey", action="store_true", help="Kurzform für --source hotkey")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Live-Status der Kopfhörer, Codecs & Profile anzeigen")
    sub.add_parser("show", help="Hauptfenster in den Vordergrund holen")
    sub.add_parser("connect", help="Kopfhörer per Bluetooth & MDR verbinden")
    sub.add_parser("disconnect", help="MDR-Verbindung trennen")
    sub.add_parser("toggle-anc", help="Wechselt durch ANC -> Ambient -> Aus")
    sub.add_parser("cycle-ult", help="Wechselt durch ULT Aus -> ULT 1 -> ULT 2")

    p_anc = sub.add_parser("anc", help="ANC / Umgebungsgeräusche setzen")
    p_anc.add_argument("mode", choices=["nc", "ambient", "off"])
    p_anc.add_argument("--level", type=int, default=None, help="Transparenz-Stufe 1..20")
    p_anc.add_argument("--voice", choices=["on", "off"], default=None, help="Fokus auf Stimme")

    p_ult = sub.add_parser("ult", help="ULT Bass-Modus setzen (0=Aus, 1=ULT1, 2=ULT2)")
    p_ult.add_argument("mode", type=int, choices=[0, 1, 2])

    p_eq = sub.add_parser("eq", help="Equalizer-Preset oder 6 Bänder (-10..+10) setzen")
    p_eq.add_argument("--preset", type=lambda x: int(x, 0), default=None, help="Preset-ID z. B. 0x00, 0xA0")
    p_eq.add_argument("--bands", type=int, nargs=6, default=None, metavar=("CB", "400", "1K", "2.5K", "6.3K", "16K"))
    p_eq.add_argument("--ult", type=int, choices=[0, 1, 2], default=None)

    p_prof = sub.add_parser("profile", help="Komplett-Profile verwalten/anwenden")
    p_prof.add_argument("action", choices=["list", "apply", "save", "delete"])
    p_prof.add_argument("name", nargs="?", default=None)

    p_codec = sub.add_parser("codec", help="PipeWire Bluetooth-Codec anzeigen/wechseln")
    p_codec.add_argument("action", choices=["list", "set"])
    p_codec.add_argument("profile", nargs="?", default=None)

    p_vol = sub.add_parser("volume", help="Musik- oder Anruf-Lautstärke setzen")
    p_vol.add_argument("--music", type=int, default=None)
    p_vol.add_argument("--call", type=int, default=None)

    p_play = sub.add_parser("playback", help="Wiedergabe steuern")
    p_play.add_argument("action", choices=["play", "pause", "next", "prev"])

    p_src = sub.add_parser("source", help="Aktive Multipoint-Audioquelle wechseln (Name oder MAC)")
    p_src.add_argument("target", help="Gerätename (z. B. RX16) oder MAC-Adresse")

    p_ncbtn = sub.add_parser("nc-button", help="NC/AMB-Tastenzyklus (1=Alle, 2=NC+ASM, 3=NC+Aus, 4=ASM+Aus)")
    p_ncbtn.add_argument("mode", type=int, choices=[1, 2, 3, 4])

    p_set = sub.add_parser("set", help="Einzelne Einstellung setzen")
    p_set.add_argument(
        "key",
        choices=[
            "dsee",
            "connection_priority",
            "multipoint",
            "touch_panel",
            "sidetone",
            "pause_when_removed",
            "auto_power_off",
            "voice_guidance",
            "voice_guidance_volume",
            "pairing_mode",
            "auto_ambient_on_call",
            "battery_notifications",
        ],
    )
    p_set.add_argument("value")

    p_raw = sub.add_parser("raw", help="Beliebigen JSON-Befehl senden")
    p_raw.add_argument("json_payload")

    # Allow negative numbers (e.g. `-2`, `-1`) for `eq --bands` and `set voice_guidance_volume`
    # without Python argparse misinterpreting them as unknown option flags.
    raw_argv = sys.argv[1:]
    norm_argv = []
    i = 0
    while i < len(raw_argv):
        tok = raw_argv[i]
        if tok == "voice_guidance_volume" and i + 1 < len(raw_argv) and raw_argv[i + 1].lstrip("-").isdigit():
            norm_argv.extend([tok, "--", raw_argv[i + 1]])
            i += 2
            continue
        norm_argv.append(tok)
        i += 1

    # Note: argparse natively accepts negative integers for `--bands` as long as no flag starts with digits,
    # and `--` above protects positional `set voice_guidance_volume -1`.
    args = parser.parse_args(norm_argv)
    source = "hotkey" if args.hotkey else args.source

    if args.command == "raw":
        req = json.loads(args.json_payload)
        req.setdefault("source", source)
    elif args.command == "status":
        req = {"cmd": "status", "source": source}
    elif args.command == "show":
        req = {"cmd": "show", "source": source}
    elif args.command == "connect":
        req = {"cmd": "connect", "source": source}
    elif args.command == "disconnect":
        req = {"cmd": "disconnect", "source": source}
    elif args.command == "toggle-anc":
        req = {"cmd": "toggle_anc", "source": source}
    elif args.command == "cycle-ult":
        req = {"cmd": "cycle_ult", "source": source}
    elif args.command == "anc":
        a = {"mode": args.mode}
        if args.level is not None:
            a["level"] = args.level
        if args.voice is not None:
            a["voice_focus"] = args.voice == "on"
        req = {"cmd": "set_anc", "args": a, "source": source}
    elif args.command == "ult":
        req = {"cmd": "set_ult", "args": {"mode": args.mode}, "source": source}
    elif args.command == "eq":
        a = {}
        if args.preset is not None:
            a["preset_id"] = args.preset
        if args.bands is not None:
            a["bands"] = args.bands
        if args.ult is not None:
            a["ult_mode"] = args.ult
        req = {"cmd": "set_eq", "args": a, "source": source}
    elif args.command == "profile":
        if args.action == "list":
            req = {"cmd": "list_profiles", "source": source}
        else:
            req = {"cmd": f"{args.action}_profile", "args": {"name": args.name}, "source": source}
    elif args.command == "codec":
        if args.action == "list":
            req = {"cmd": "list_codecs", "source": source}
        else:
            req = {"cmd": "set_codec", "args": {"profile": args.profile}, "source": source}
    elif args.command == "volume":
        req = {"cmd": "set_volume", "args": {"music": args.music, "call": args.call}, "source": source}
    elif args.command == "playback":
        req = {"cmd": "playback", "args": {"action": args.action}, "source": source}
    elif args.command == "source":
        req = {"cmd": "switch_source", "args": {"target": args.target}, "source": source}
    elif args.command == "nc-button":
        req = {"cmd": "set_nc_button_cycle", "args": {"mode": args.mode}, "source": source}
    elif args.command == "set":
        low = args.value.strip().lower()
        if args.key == "voice_guidance_volume":
            try:
                val: object = int(args.value)
            except ValueError:
                parser.error("voice_guidance_volume erwartet eine Ganzzahl (-2..2)")
                return 2
        elif args.key == "connection_priority":
            if low not in ("0", "1", "sound", "quality", "stable", "true", "false"):
                parser.error("connection_priority erwartet 'sound' oder 'stable' (0/1)")
                return 2
            val = "stable" if low in ("1", "stable", "true") else "sound"
        else:
            if low in ("on", "true", "1", "yes", "auto"):
                val = True
            elif low in ("off", "false", "0", "no"):
                val = False
            else:
                parser.error(f"Ungültiger Bool-Wert '{args.value}' (erwartet: on/off, true/false, 1/0)")
                return 2
        req = {"cmd": "set_setting", "args": {"key": args.key, "value": val}, "source": source}
    else:
        parser.error("Unbekannter Befehl")
        return 2

    resp = send_rpc(req)
    print(json.dumps(resp, indent=2, ensure_ascii=False))
    return 0 if resp.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
