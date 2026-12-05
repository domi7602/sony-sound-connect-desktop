"""Sony MDR v2 Bluetooth RFCOMM protocol implementation.

Derived from Sony Sound Connect (com.sony.songpal.mdr) protocol v2 definitions
and verified live against Sony ULT WEAR (WH-ULT900N, firmware 2.1.0).
"""

from __future__ import annotations

import os
import re
import socket
import struct
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple, Union

MDR_V2_UUID = "956c7b26-d49a-4ba8-b03f-b17d393cb6e2"

# Frame DataTypes
DTYPE_ACK = 0x01
DTYPE_DATA_MDR = 0x0C       # Table 1
DTYPE_DATA_MDR_NO2 = 0x0E   # Table 2

# Table 1 Commands
CMD_CONNECT_GET_PROTOCOL_INFO = 0x00
CMD_CONNECT_GET_CAPABILITY_INFO = 0x02
CMD_CONNECT_GET_DEVICE_INFO = 0x04
CMD_CONNECT_GET_SUPPORT_FUNCTION = 0x06

CMD_COMMON_GET_STATUS = 0x12
CMD_COMMON_RET_STATUS = 0x13
CMD_COMMON_NTFY_STATUS = 0x15

CMD_POWER_GET_CAPABILITY = 0x20
CMD_POWER_GET_STATUS = 0x22
CMD_POWER_RET_STATUS = 0x23
CMD_POWER_SET_STATUS = 0x24
CMD_POWER_NTFY_STATUS = 0x25
CMD_POWER_GET_PARAM = 0x26
CMD_POWER_RET_PARAM = 0x27
CMD_POWER_SET_PARAM = 0x28
CMD_POWER_NTFY_PARAM = 0x29

CMD_EQEBB_GET_CAPABILITY = 0x50
CMD_EQEBB_RET_CAPABILITY = 0x51
CMD_EQEBB_GET_STATUS = 0x52
CMD_EQEBB_RET_STATUS = 0x53
CMD_EQEBB_NTFY_STATUS = 0x55
CMD_EQEBB_GET_PARAM = 0x56
CMD_EQEBB_RET_PARAM = 0x57
CMD_EQEBB_SET_PARAM = 0x58
CMD_EQEBB_NTFY_PARAM = 0x59
CMD_EQEBB_GET_EXT_INFO = 0x5A
CMD_EQEBB_RET_EXT_INFO = 0x5B

CMD_NCASM_GET_CAPABILITY = 0x60
CMD_NCASM_GET_STATUS = 0x62
CMD_NCASM_GET_PARAM = 0x66
CMD_NCASM_RET_PARAM = 0x67
CMD_NCASM_SET_PARAM = 0x68
CMD_NCASM_NTFY_PARAM = 0x69

CMD_ALERT_GET_CAPABILITY = 0x90
CMD_ALERT_SET_STATUS = 0x94
CMD_ALERT_NTFY_STATUS = 0x95
CMD_ALERT_SET_PARAM = 0x98
CMD_ALERT_NTFY_PARAM = 0x99

CMD_PLAY_GET_CAPABILITY = 0xA0
CMD_PLAY_RET_CAPABILITY = 0xA1
CMD_PLAY_GET_STATUS = 0xA2
CMD_PLAY_RET_STATUS = 0xA3
CMD_PLAY_SET_STATUS = 0xA4
CMD_PLAY_NTFY_STATUS = 0xA5
CMD_PLAY_GET_PARAM = 0xA6
CMD_PLAY_RET_PARAM = 0xA7
CMD_PLAY_SET_PARAM = 0xA8
CMD_PLAY_NTFY_PARAM = 0xA9

CMD_GS_GET_CAPABILITY = 0xD0
CMD_GS_RET_CAPABILITY = 0xD1
CMD_GS_GET_STATUS = 0xD2
CMD_GS_GET_PARAM = 0xD6
CMD_GS_RET_PARAM = 0xD7
CMD_GS_SET_PARAM = 0xD8
CMD_GS_NTFY_PARAM = 0xD9

CMD_AUDIO_GET_CAPABILITY = 0xE0
CMD_AUDIO_GET_PARAM = 0xE6
CMD_AUDIO_RET_PARAM = 0xE7
CMD_AUDIO_SET_PARAM = 0xE8
CMD_AUDIO_NTFY_PARAM = 0xE9

CMD_SYSTEM_GET_PARAM = 0xF6
CMD_SYSTEM_RET_PARAM = 0xF7
CMD_SYSTEM_SET_PARAM = 0xF8
CMD_SYSTEM_NTFY_PARAM = 0xF9

# Table 2 Commands
T2_PERI_GET_CAPABILITY = 0x30
T2_PERI_GET_STATUS = 0x32
T2_PERI_RET_STATUS = 0x33
T2_PERI_SET_STATUS = 0x34
T2_PERI_NTFY_STATUS = 0x35
T2_PERI_GET_PARAM = 0x36
T2_PERI_RET_PARAM = 0x37
T2_PERI_SET_PARAM = 0x38
T2_PERI_NTFY_PARAM = 0x39
T2_PERI_SET_EXT_PARAM = 0x3C
T2_PERI_NTFY_EXT_PARAM = 0x3D

T2_VG_GET_CAPABILITY = 0x40
T2_VG_GET_STATUS = 0x42
T2_VG_SET_STATUS = 0x44
T2_VG_GET_PARAM = 0x46
T2_VG_RET_PARAM = 0x47
T2_VG_SET_PARAM = 0x48
T2_VG_NTFY_PARAM = 0x49

# Lookup Maps (verified from com.sony.songpal.mdr DEX)
CODEC_NAMES: Dict[int, str] = {
    0x00: "Unbekannt",
    0x01: "SBC",
    0x02: "AAC",
    0x10: "LDAC",
    0x20: "aptX",
    0x21: "aptX HD",
    0x30: "LC3",
}

CUSTOM_EQ_PRESETS = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5)

EQ_PRESET_NAMES: Dict[int, str] = {
    0x00: "Aus",
    0x01: "Rock",
    0x02: "Pop",
    0x03: "Jazz",
    0x04: "Dance",
    0x05: "EDM",
    0x06: "R&B / Hip-Hop",
    0x07: "Acoustic",
    0x10: "Hell (Bright)",
    0x11: "Aufgeregt (Excited)",
    0x12: "Weich (Mellow)",
    0x13: "Entspannt (Relaxed)",
    0x14: "Stimmen (Vocal)",
    0x15: "Höhenverstärkung",
    0x16: "Bassverstärkung",
    0x17: "Sprache",
    0x20: "Gaming EQ",
    0x21: "FPS 1",
    0x22: "FPS 2",
    0x23: "FPS 3",
    0x30: "Kräftig (Heavy)",
    0x31: "Klar (Clear)",
    0x32: "Hart (Hard)",
    0x33: "Sanft (Soft)",
    0xA0: "Manuell",
    0xA1: "Benutzerdefiniert 1",
    0xA2: "Benutzerdefiniert 2",
    0xA3: "Benutzerdefiniert 3",
    0xA4: "Benutzerdefiniert 4",
    0xA5: "Benutzerdefiniert 5",
    0xB0: "Artist Collab 1",
    0xB1: "Artist Collab 2",
    0xB2: "Artist Collab 3",
    0xB3: "Artist Collab 4",
}

ULT_MODE_NAMES: Dict[int, str] = {
    0x00: "Aus",
    0x01: "ULT 1 (Deep Bass)",
    0x02: "ULT 2 (Attack Bass)",
}

NC_AMB_TOGGLE_MODES: Dict[int, str] = {
    0x01: "ANC ↔ Umgebungsgeräusche ↔ Aus",
    0x02: "ANC ↔ Umgebungsgeräusche",
    0x03: "ANC ↔ Aus",
    0x04: "Umgebungsgeräusche ↔ Aus",
}

VOICE_GUIDANCE_LANGUAGES: Dict[int, str] = {
    0x01: "English",
    0x02: "Français",
    0x03: "Deutsch",
    0x04: "Español",
    0x05: "Italiano",
    0x06: "Português",
    0x07: "Nederlands",
    0x08: "Svenska",
    0x09: "Suomi",
    0x0A: "Русский",
    0x0B: "日本語",
    0x0D: "Português (BR)",
    0x0F: "한국어",
    0x10: "Türkçe",
    0xF0: "中文",
}


@dataclass
class PairedDevice:
    mac: str
    name: str
    connected: bool
    status_byte: int = 0
    cod: bytes = b""


@dataclass
class HeadphoneState:
    connected: bool = False
    mac: str = ""
    channel: int = 18
    model_name: str = "Sony Kopfhörer"
    firmware_version: str = ""
    battery_level: int = -1
    charging_status: int = 0  # 0=not charging, 1=charging, 3=charged
    codec: str = "—"
    dsee_active: bool = False
    dsee_setting: int = 0  # 0=Off, 1=Auto
    connection_priority: int = 0  # 0=Sound quality, 1=Stable connection

    # Ambient Sound Control (NcAsmInquiredType = 0x17 & 0x30)
    nc_asm_on: bool = True
    nc_asm_mode: int = 0  # 0=NC, 1=ASM
    asm_voice_focus: bool = False  # 0=Normal, 1=Voice
    asm_level: int = 20  # 1..20
    nc_amb_toggle_mode: int = 0x02  # 1=NC+ASM+Off, 2=NC+ASM, 3=NC+Off, 4=ASM+Off

    # EQ & ULT Mode (EqEbbInquiredType = 0x03)
    eq_inquired_type: int = 0x03
    eq_preset_id: int = 0x00
    eq_available_presets: List[int] = field(
        default_factory=lambda: [0x00, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0xA0, 0xA1, 0xA2]
    )
    ult_mode: int = 0  # 0=Off, 1=ULT1, 2=ULT2
    eq_band_labels: List[str] = field(
        default_factory=lambda: ["Clear Bass", "400 Hz", "1 kHz", "2.5 kHz", "6.3 kHz", "16 kHz"]
    )
    eq_bands: List[int] = field(default_factory=lambda: [0, 0, 0, 0, 0, 0])  # -10..+10
    eq_center: int = 10

    # Playback & Volume
    music_volume: int = 0
    music_volume_max: int = 31
    call_volume: int = 0
    call_volume_max: int = 16
    playback_status: int = 0  # 1=Play, 2=Pause, 3=Stop

    # General Settings (default 0xD1=Multipoint, 0xD2=Touch Panel, 0xD3=Sidetone; discovered via 0xD0)
    gs_slots: Dict[str, int] = field(
        default_factory=lambda: {"multipoint": 0xD1, "touch_panel": 0xD2, "sidetone": 0xD3}
    )
    multipoint_enabled: bool = False
    touch_panel_enabled: bool = True
    sidetone_enabled: bool = False

    # Audio upscaling InquiredType (0x01 or 0x0B depending on V2 firmware)
    dsee_inquired_type: int = 0x01

    # System & Power
    pause_when_removed: bool = True
    auto_power_off_when_removed: bool = False  # 0x10=when removed, 0x11=disable

    # Table 2: Multipoint & Voice Guidance
    pairing_mode: bool = False
    paired_devices: List[PairedDevice] = field(default_factory=list)
    last_peripheral_result: str = ""
    voice_guidance_enabled: bool = True
    voice_guidance_language: int = 0x01
    voice_guidance_volume: int = 0  # -2..+2


def _escape(data: bytes) -> bytes:
    out = bytearray()
    for b in data:
        if b in (0x3C, 0x3D, 0x3E):
            out.append(0x3D)
            out.append(b & 0xEF)
        else:
            out.append(b)
    return bytes(out)


def _unescape(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        if data[i] == 0x3D and i + 1 < n:
            out.append(data[i + 1] | 0x10)
            i += 2
        else:
            out.append(data[i])
            i += 1
    return bytes(out)


def encode_frame(dtype: int, seq: int, payload: bytes) -> bytes:
    inner = struct.pack(">BBI", dtype, seq & 1, len(payload)) + payload
    chk = sum(inner) & 0xFF
    return b"\x3E" + _escape(inner + bytes([chk])) + b"\x3C"


def decode_frame(raw_between_markers: bytes) -> Optional[Tuple[int, int, bytes]]:
    inner = _unescape(raw_between_markers)
    if len(inner) < 7:
        return None
    dtype, seq, plen = struct.unpack_from(">BBI", inner, 0)
    if len(inner) < 6 + plen + 1:
        return None
    payload = inner[6 : 6 + plen]
    expected_chk = sum(inner[: 6 + plen]) & 0xFF
    if inner[6 + plen] != expected_chk:
        return None
    return dtype, seq, payload


def _c_env() -> Dict[str, str]:
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    env["LANGUAGE"] = "C"
    return env


def discover_sony_devices() -> List[Tuple[str, str, int, bool]]:
    """Find paired Bluetooth devices supporting the Sony MDR v2 UUID.

    Returns a list of (mac, name, rfcomm_channel, is_connected).
    """
    results: List[Tuple[str, str, int, bool]] = []
    c_env = _c_env()
    try:
        out = subprocess.check_output(
            ["bluetoothctl", "devices"], text=True, stderr=subprocess.DEVNULL, timeout=4, env=c_env
        )
    except Exception:
        return results

    for line in out.splitlines():
        m = re.match(r"^Device\s+([0-9A-Fa-f:]{17})\s+(.+)$", line.strip())
        if not m:
            continue
        mac, name = m.group(1).upper(), m.group(2).strip()
        try:
            info = subprocess.check_output(
                ["bluetoothctl", "info", mac], text=True, stderr=subprocess.DEVNULL, timeout=4, env=c_env
            )
        except Exception:
            continue
        if MDR_V2_UUID not in info.lower():
            continue
        is_conn = "Connected: yes" in info
        channel = resolve_mdr_channel(mac) if is_conn else 18
        results.append((mac, name, channel, is_conn))
    return results


A2DP_SINK_UUID = "0000110b-0000-1000-8000-00805f9b34fb"


def _has_classic_acl(mac: str) -> bool:
    """Return True if kernel Bluetooth has an active Classic BR/EDR ACL link (state 1)."""
    c_env = _c_env()
    try:
        out = subprocess.check_output(
            ["hcitool", "con"], text=True, stderr=subprocess.DEVNULL, timeout=3, env=c_env
        )
        mac_u = mac.upper()
        for line in out.splitlines():
            if "ACL" in line and mac_u in line.upper() and "state 1" in line:
                return True
    except Exception:
        pass
    # Fallback: check if PipeWire/PulseAudio exposes the BlueZ audio card
    try:
        cards = subprocess.check_output(
            ["pactl", "list", "cards", "short"], text=True, stderr=subprocess.DEVNULL, timeout=3, env=c_env
        )
        if f"bluez_card.{mac.upper().replace(':', '_')}" in cards:
            return True
    except Exception:
        pass
    return False


def is_bluez_connected(mac: str) -> bool:
    try:
        info = subprocess.check_output(
            ["bluetoothctl", "info", mac], text=True, stderr=subprocess.DEVNULL, timeout=4, env=_c_env()
        )
        return "Connected: yes" in info
    except Exception:
        return False


def ensure_bluez_connected(mac: str, timeout: float = 10.0) -> Tuple[bool, str]:
    """Ensure BlueZ has an active Classic BR/EDR link (not BLE-only) before RFCOMM."""
    if _has_classic_acl(mac):
        return True, "Bereits per Bluetooth Classic verbunden"

    # If stuck in BLE-only or half-open ACL state, disconnect cleanly first
    if is_bluez_connected(mac):
        try:
            subprocess.run(["bluetoothctl", "disconnect", mac], capture_output=True, timeout=4)
            time.sleep(0.8)
        except Exception:
            pass

    # Prefer ConnectProfile(A2DP_SINK_UUID) via BlueZ D-Bus to force BR/EDR Classic instead of BLE
    dev_path = f"/org/bluez/hci0/dev_{mac.upper().replace(':', '_')}"
    try:
        res = subprocess.run(
            [
                "gdbus",
                "call",
                "--system",
                "--dest",
                "org.bluez",
                "--object-path",
                dev_path,
                "--method",
                "org.bluez.Device1.ConnectProfile",
                A2DP_SINK_UUID,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if res.returncode == 0:
            time.sleep(0.8)
            if _has_classic_acl(mac):
                return True, "Bluetooth Classic (A2DP) verbunden"
    except Exception:
        pass

    # Fallback to bluetoothctl connect
    try:
        res = subprocess.run(
            ["bluetoothctl", "connect", mac],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        combined = (res.stdout + "\n" + res.stderr).strip()
        time.sleep(0.8)
        if _has_classic_acl(mac):
            return True, "Bluetooth Classic verbunden"
        if is_bluez_connected(mac):
            return (
                False,
                "Nur BLE verbunden (kein Classic-Audio/RFCOMM). Bitte ULT WEAR einschalten/neu starten oder Multipoint prüfen.",
            )
        if "br-connection-page-timeout" in combined.lower() or "host is down" in combined.lower():
            return False, "Kopfhörer nicht erreichbar (ausgeschaltet oder außer Reichweite)"
        return False, combined.splitlines()[-1] if combined else "Bluetooth-Verbindung fehlgeschlagen"
    except subprocess.TimeoutExpired:
        return False, "Bluetooth-Zeitüberschreitung (sind die Kopfhörer eingeschaltet?)"
    except Exception as exc:
        return False, str(exc)


def resolve_mdr_channel(mac: str, default: int = 18) -> int:
    """Resolve the RFCOMM channel for Sony MDR v2 UUID via sdptool."""
    try:
        out = subprocess.check_output(
            ["sdptool", "browse", mac], text=True, stderr=subprocess.DEVNULL, timeout=3.5, env=_c_env()
        )
        blocks = out.split("\n\n")
        for block in blocks:
            if MDR_V2_UUID in block.lower():
                m = re.search(r"Channel:\s*(\d+)", block)
                if m:
                    return int(m.group(1))
    except Exception:
        pass
    return default


class SonyMdrClient:
    """Thread-safe Sony MDR v2 Bluetooth RFCOMM client with 1-bit Stop-and-Wait ARQ."""

    def __init__(self, on_state_changed: Optional[Callable[[HeadphoneState], None]] = None):
        self.state = HeadphoneState()
        self._on_state_changed = on_state_changed
        self._sock: Optional[socket.socket] = None
        self._send_lock = threading.Lock()   # Raw socket write lock (frames + ACKs)
        self._cmd_lock = threading.Lock()    # Stop-and-Wait ARQ data frame lock
        self._ack_event = threading.Event()
        self._seq = 0
        self._running = False
        self._reader_thread: Optional[threading.Thread] = None
        self._waiters: Dict[Tuple[int, int, Optional[int]], Tuple[threading.Event, List[bytes]]] = {}
        self._waiters_lock = threading.Lock()

    def connect(self, mac: str, channel: Optional[int] = None) -> None:
        self.disconnect()
        ok, msg = ensure_bluez_connected(mac)
        if not ok:
            raise ConnectionError(msg)

        resolved_ch = channel or 18
        last_err: Optional[Exception] = None
        sock: Optional[socket.socket] = None
        for attempt in range(3):
            s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
            s.settimeout(3.0)
            try:
                s.connect((mac, resolved_ch))
                sock = s
                break
            except OSError as exc:
                last_err = exc
                try:
                    s.close()
                except OSError:
                    pass
                if attempt < 2:
                    time.sleep(0.5)
                    resolved_ch = resolve_mdr_channel(mac, default=resolved_ch)

        if sock is None:
            if isinstance(last_err, OSError) and last_err.errno == 16:
                raise ConnectionError("RFCOMM-Kanal belegt (läuft bereits eine zweite Instanz?)")
            raise ConnectionError(str(last_err or "RFCOMM-Verbindung fehlgeschlagen"))

        sock.settimeout(0.5)
        self._sock = sock
        self._seq = 0
        self._running = True
        self.state = HeadphoneState(connected=True, mac=mac, channel=resolved_ch)

        self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._reader_thread.start()

        # Perform initial handshake & populate state
        self.refresh_all()

    def disconnect(self) -> None:
        self._running = False
        self._ack_event.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=1.0)
        self._reader_thread = None
        if self.state.connected:
            self.state.connected = False
            self._emit()

    def _emit(self) -> None:
        if self._on_state_changed:
            try:
                self._on_state_changed(self.state)
            except Exception:
                pass

    def _send_data_frame(self, dtype: int, payload: bytes, ack_timeout: float = 0.45) -> None:
        """Send a Tandem data frame with 1-bit Stop-and-Wait ARQ synchronization."""
        with self._cmd_lock:
            self._ack_event.clear()
            with self._send_lock:
                if not self._sock or not self._running:
                    raise ConnectionError("Nicht verbunden")
                sent_seq = self._seq
                frame = encode_frame(dtype, sent_seq, payload)
                self._sock.sendall(frame)
            if not self._ack_event.wait(ack_timeout):
                # Advance seq as fallback if device skipped or delayed ACK
                self._seq = 1 - sent_seq

    def _send_ack(self, recv_seq: int) -> None:
        with self._send_lock:
            if not self._sock:
                return
            frame = encode_frame(DTYPE_ACK, 1 - (recv_seq & 1), b"")
            try:
                self._sock.sendall(frame)
            except Exception:
                pass

    def request(
        self,
        dtype: int,
        payload: bytes,
        expected_cmd: Optional[int] = None,
        timeout: float = 1.2,
    ) -> Optional[bytes]:
        if expected_cmd is None:
            expected_cmd = payload[0] + 1
        expected_inq: Optional[int] = payload[1] if len(payload) >= 2 else None
        key = (dtype, expected_cmd, expected_inq)
        ev = threading.Event()
        holder: List[bytes] = []
        with self._waiters_lock:
            self._waiters[key] = (ev, holder)
        try:
            self._send_data_frame(dtype, payload)
            if ev.wait(timeout) and holder:
                return holder[0]
            return None
        finally:
            with self._waiters_lock:
                self._waiters.pop(key, None)

    def send_only(self, dtype: int, payload: bytes) -> None:
        self._send_data_frame(dtype, payload)

    def _reader_loop(self) -> None:
        buf = bytearray()
        while self._running and self._sock:
            try:
                chunk = self._sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
                while True:
                    start = buf.find(b"\x3E")
                    if start == -1:
                        buf.clear()
                        break
                    if start > 0:
                        del buf[:start]
                    end = buf.find(b"\x3C", 1)
                    if end == -1:
                        break
                    raw = bytes(buf[1:end])
                    del buf[: end + 1]
                    decoded = decode_frame(raw)
                    if decoded is None:
                        continue
                    dtype, seq, payload = decoded
                    if dtype == DTYPE_ACK:
                        self._seq = seq & 1
                        self._ack_event.set()
                    else:
                        self._send_ack(seq)
                        self._handle_packet(dtype, payload)
            except socket.timeout:
                continue
            except OSError:
                break
        self._ack_event.set()
        if self._running:
            self._running = False
            self.state.connected = False
            self._emit()

    def _handle_packet(self, dtype: int, payload: bytes) -> None:
        if not payload:
            return
        cmd = payload[0]
        inq: Optional[int] = payload[1] if len(payload) >= 2 else None

        # Update state BEFORE waking synchronous request waiters so callers see fresh state immediately
        changed = False
        if dtype == DTYPE_DATA_MDR:
            changed = self._parse_table1(cmd, payload)
        elif dtype == DTYPE_DATA_MDR_NO2:
            changed = self._parse_table2(cmd, payload)

        with self._waiters_lock:
            waiter = self._waiters.get((dtype, cmd, inq)) or self._waiters.get((dtype, cmd, None))
            if waiter is not None:
                ev, holder = waiter
                holder.append(payload)
                ev.set()

        if changed:
            self._emit()

    def _parse_table1(self, cmd: int, p: bytes) -> bool:
        if len(p) < 2:
            return False
        inq = p[1]

        # Device Info (0x05)
        if cmd == 0x05 and len(p) >= 3:
            if inq == 0x01:
                slen = p[2]
                self.state.model_name = p[3 : 3 + slen].decode("utf-8", errors="replace")
                return True
            if inq == 0x02:
                slen = p[2]
                self.state.firmware_version = p[3 : 3 + slen].decode("utf-8", errors="replace")
                return True

        # Common Status (Codec / DSEE indicator)
        if cmd in (CMD_COMMON_RET_STATUS, CMD_COMMON_NTFY_STATUS):
            if inq == 0x02 and len(p) >= 3:
                self.state.codec = CODEC_NAMES.get(p[2], f"0x{p[2]:02X}")
                return True
            if inq == 0x03 and len(p) >= 4:
                self.state.dsee_active = p[3] == 0x01
                return True

        # Battery Status (0x23 / 0x25)
        if cmd in (CMD_POWER_RET_STATUS, CMD_POWER_NTFY_STATUS):
            if inq == 0x00 and len(p) >= 4:
                self.state.battery_level = p[2]
                self.state.charging_status = p[3]
                return True

        # Auto Power Off (0x27 / 0x29)
        if cmd in (CMD_POWER_RET_PARAM, CMD_POWER_NTFY_PARAM):
            if inq == 0x05 and len(p) >= 3:
                self.state.auto_power_off_when_removed = p[2] == 0x10
                return True

        # EQ Capability (0x51: p[2]=bandCount, p[3]=levelSteps, p[4]=ultModeType, p[5]=presetCount, p[6..]=[id, nameLen, name...])
        if cmd == CMD_EQEBB_RET_CAPABILITY and inq == self.state.eq_inquired_type and len(p) >= 6:
            level_steps = p[3]
            if level_steps > 1:
                self.state.eq_center = level_steps // 2
            num_presets = p[5]
            presets: List[int] = []
            off = 6
            for _ in range(num_presets):
                if off + 2 > len(p):
                    break
                pid = p[off]
                name_len = p[off + 1]
                if off + 2 + name_len > len(p):
                    break
                presets.append(pid)
                if name_len > 0 and pid not in EQ_PRESET_NAMES:
                    cname = p[off + 2 : off + 2 + name_len].decode("utf-8", errors="ignore").strip()
                    if cname:
                        EQ_PRESET_NAMES[pid] = cname
                off += 2 + name_len
            if presets:
                self.state.eq_available_presets = presets
            return True

        # EQ Extended Info (band frequencies, 0x5B)
        if cmd == CMD_EQEBB_RET_EXT_INFO and inq == self.state.eq_inquired_type and len(p) >= 3:
            cnt = p[2]
            labels = []
            off = 3
            for _ in range(cnt):
                if off + 3 > len(p):
                    break
                btype = p[off]
                val = struct.unpack_from(">H", p, off + 1)[0]
                off += 3
                if btype == 0x10:
                    labels.append("Clear Bass")
                elif btype in (0x01, 0x21):
                    if val >= 1000:
                        khz = val / 1000.0
                        labels.append(f"{khz:g} kHz")
                    else:
                        labels.append(f"{val} Hz")
                elif btype in (0x02, 0x22):
                    labels.append(f"{val} kHz")
                else:
                    labels.append(f"Band {len(labels) + 1}")
            if labels:
                self.state.eq_band_labels = labels
            return True

        # EQ & ULT Param (0x57 / 0x59)
        if cmd in (CMD_EQEBB_RET_PARAM, CMD_EQEBB_NTFY_PARAM):
            if inq == 0x03 and len(p) >= 5:
                self.state.eq_preset_id = p[2]
                self.state.ult_mode = p[3]
                nbands = p[4]
                if len(p) >= 5 + nbands:
                    center = self.state.eq_center
                    self.state.eq_bands = [p[5 + i] - center for i in range(nbands)]
                return True

        # NC / ASM Param (0x67 / 0x69)
        if cmd in (CMD_NCASM_RET_PARAM, CMD_NCASM_NTFY_PARAM):
            if inq == 0x17 and len(p) >= 7:
                self.state.nc_asm_on = p[3] == 0x01
                self.state.nc_asm_mode = p[4]
                self.state.asm_voice_focus = p[5] == 0x01
                self.state.asm_level = max(1, min(20, p[6]))
                return True
            if inq == 0x30 and len(p) >= 3:
                self.state.nc_amb_toggle_mode = p[2]
                return True

        # Playback Capability & Status & Volume
        if cmd == CMD_PLAY_RET_CAPABILITY and inq == 0x01 and len(p) >= 4:
            self.state.music_volume_max = p[2]
            self.state.call_volume_max = p[3]
            return True
        if cmd in (CMD_PLAY_RET_STATUS, CMD_PLAY_NTFY_STATUS) and inq == 0x01 and len(p) >= 4:
            self.state.playback_status = p[3]
            return True
        if cmd in (CMD_PLAY_RET_PARAM, CMD_PLAY_NTFY_PARAM):
            if inq == 0x20 and len(p) >= 3:
                self.state.music_volume = p[2]
                return True
            if inq == 0x21 and len(p) >= 3:
                self.state.call_volume = p[2]
                return True

        # Alert / Confirmation Prompts (0x99 -> reply 0x98 POSITIVE=0x01 asynchronously so _reader_loop never blocks on ARQ ACK)
        # Required by Sony firmware when toggling Touch Panel (msg 0x0A..0x0D), Multipoint (0x06/0x07/0x70), etc.
        if cmd == CMD_ALERT_NTFY_PARAM:
            try:
                reply_payload: Optional[bytes] = None
                if inq in (0x00, 0x03, 0x05) and len(p) >= 4:
                    msg_type, action_type = p[2], p[3]
                    if action_type in (0x01, 0x02):
                        reply_payload = bytes([CMD_ALERT_SET_PARAM, inq, msg_type, 0x01])
                elif inq == 0x06 and len(p) >= 5:
                    flex_msg_type, num_items = p[2], p[3]
                    if len(p) > 4 + num_items and p[4 + num_items] in (0x01, 0x02):
                        reply_payload = bytes([CMD_ALERT_SET_PARAM, 0x06, flex_msg_type, 0x01])
                if reply_payload is not None:
                    def _auto_confirm(pl: bytes = reply_payload) -> None:
                        try:
                            self.send_only(DTYPE_DATA_MDR, pl)
                        except Exception:
                            pass

                    threading.Thread(target=_auto_confirm, daemon=True).start()
            except Exception:
                pass
            return False

        # General Settings Capability (0xD1): dynamically map subject strings to 0xD1..0xD4 slots
        if cmd == CMD_GS_RET_CAPABILITY and inq in (0xD1, 0xD2, 0xD3, 0xD4) and len(p) >= 5:
            slen = p[4]
            if len(p) >= 5 + slen:
                subj = p[5 : 5 + slen].decode("utf-8", errors="ignore").upper()
                if "MULTIPOINT" in subj:
                    self.state.gs_slots["multipoint"] = inq
                elif "TOUCH" in subj:
                    self.state.gs_slots["touch_panel"] = inq
                elif "SIDETONE" in subj:
                    self.state.gs_slots["sidetone"] = inq
            return False

        # General Settings (0xD7 / 0xD9): 0x00=ON, 0x01=OFF
        if cmd in (CMD_GS_RET_PARAM, CMD_GS_NTFY_PARAM) and len(p) >= 4:
            val_on = p[3] == 0x00
            if inq == self.state.gs_slots.get("multipoint", 0xD1):
                self.state.multipoint_enabled = val_on
                return True
            if inq == self.state.gs_slots.get("touch_panel", 0xD2):
                self.state.touch_panel_enabled = val_on
                return True
            if inq == self.state.gs_slots.get("sidetone", 0xD3):
                self.state.sidetone_enabled = val_on
                return True

        # Audio (0xE7 / 0xE9)
        if cmd in (CMD_AUDIO_RET_PARAM, CMD_AUDIO_NTFY_PARAM) and len(p) >= 3:
            if inq in (0x01, 0x0B):
                self.state.dsee_inquired_type = inq
                self.state.dsee_setting = p[2]  # 0=Off, 1=Auto
                return True
            if inq == 0x02:
                self.state.connection_priority = p[2]  # 0=Sound, 1=Stable
                return True

        # System (0xF7 / 0xF9): 0x01 = Pause when removed (0x00=ON, 0x01=OFF)
        if cmd in (CMD_SYSTEM_RET_PARAM, CMD_SYSTEM_NTFY_PARAM) and len(p) >= 3:
            if inq == 0x01:
                self.state.pause_when_removed = p[2] == 0x00
                return True

        return False

    def _parse_table2(self, cmd: int, p: bytes) -> bool:
        if len(p) < 2:
            return False
        inq = p[1]

        # Peripheral status (Pairing mode): [cmd, 0x02, bt_mode (0=normal, 1=pairing), enable_disable]
        if cmd in (T2_PERI_RET_STATUS, T2_PERI_NTFY_STATUS) and inq == 0x02 and len(p) >= 3:
            self.state.pairing_mode = p[2] == 0x01
            return True

        # Peripheral extended result notification (0x3D)
        if cmd == T2_PERI_NTFY_EXT_PARAM and len(p) >= 3:
            if inq == 0x01:
                sw_map = {
                    0x00: "Audioquelle erfolgreich gewechselt",
                    0x01: "Quellenwechsel fehlgeschlagen",
                    0x02: "Quellenwechsel während Anruf nicht möglich",
                    0x03: "Quellenwechsel fehlgeschlagen (A2DP nicht verbunden)",
                    0x04: "Quellenwechsel nicht möglich (Sprachassistent aktiv)",
                }
                self.state.last_peripheral_result = sw_map.get(p[2], f"Quellenwechsel: 0x{p[2]:02X}")
                return True
            if inq == 0x02:
                result_map = {
                    0x00: "Gerät getrennt",
                    0x01: "Trennen fehlgeschlagen",
                    0x02: "Trenne Gerät…",
                    0x03: "Trennen nicht möglich (beschäftigt)",
                    0x10: "Gerät verbunden",
                    0x11: "Verbinden fehlgeschlagen",
                    0x12: "Verbinde Gerät…",
                    0x13: "Verbinden nicht möglich (beschäftigt)",
                    0x20: "Gerät entkoppelt",
                    0x21: "Entkoppeln fehlgeschlagen",
                    0x22: "Entkopple Gerät…",
                    0x23: "Entkoppeln nicht möglich (beschäftigt)",
                    0x30: "Kopplung erfolgreich",
                    0x31: "Kopplung fehlgeschlagen",
                }
                self.state.last_peripheral_result = result_map.get(p[2], f"Multipoint-Status: 0x{p[2]:02X}")
                return True

        # Peripheral param (Paired/Connected device list)
        if cmd in (T2_PERI_RET_PARAM, T2_PERI_NTFY_PARAM) and inq == 0x02 and len(p) >= 3:
            count = p[2]
            devices: List[PairedDevice] = []
            off = 3
            for _ in range(count):
                if off + 17 + 4 + 1 > len(p):
                    break
                mac = p[off : off + 17].decode("ascii", errors="replace")
                off += 17
                status_byte = p[off]
                cod = p[off + 1 : off + 4]
                off += 4
                nlen = p[off]
                off += 1
                name = p[off : off + nlen].decode("utf-8", errors="replace")
                off += nlen
                devices.append(
                    PairedDevice(
                        mac=mac,
                        name=name or mac,
                        connected=status_byte != 0x00,
                        status_byte=status_byte,
                        cod=cod,
                    )
                )
            self.state.paired_devices = devices
            return True

        # Voice Guidance Param (0x47 / 0x49)
        if cmd in (T2_VG_RET_PARAM, T2_VG_NTFY_PARAM):
            if inq == 0x01 and len(p) >= 4:
                self.state.voice_guidance_enabled = p[2] == 0x00
                self.state.voice_guidance_language = p[3]
                return True
            if inq == 0x20 and len(p) >= 3:
                vol = p[2]
                if vol >= 128:
                    vol -= 256
                self.state.voice_guidance_volume = vol
                return True

        return False

    # --- High-level Queries ---

    def refresh_all(self) -> None:
        """Query all supported device information and settings."""
        if self._running:
            self.request(DTYPE_DATA_MDR, bytes([CMD_CONNECT_GET_PROTOCOL_INFO, 0x00]), timeout=0.6)
            # Enable firmware confirmation alerts (Fixed & Flexible messages) so settings like Touch Panel & Multipoint commit
            try:
                self.send_only(DTYPE_DATA_MDR, bytes([CMD_ALERT_SET_STATUS, 0x00, 0x00]))
                self.send_only(DTYPE_DATA_MDR, bytes([CMD_ALERT_SET_STATUS, 0x06, 0x00]))
            except Exception:
                pass

        queries = [
            (DTYPE_DATA_MDR, bytes([CMD_CONNECT_GET_DEVICE_INFO, 0x01])),
            (DTYPE_DATA_MDR, bytes([CMD_CONNECT_GET_DEVICE_INFO, 0x02])),
            (DTYPE_DATA_MDR, bytes([CMD_POWER_GET_STATUS, 0x00])),
            (DTYPE_DATA_MDR, bytes([CMD_COMMON_GET_STATUS, 0x02])),
            (DTYPE_DATA_MDR, bytes([CMD_COMMON_GET_STATUS, 0x03])),
            (DTYPE_DATA_MDR, bytes([CMD_NCASM_GET_PARAM, 0x17])),
            (DTYPE_DATA_MDR, bytes([CMD_NCASM_GET_PARAM, 0x30])),
            (DTYPE_DATA_MDR, bytes([CMD_EQEBB_GET_CAPABILITY, 0x03, 0x00])),
            (DTYPE_DATA_MDR, bytes([CMD_EQEBB_GET_EXT_INFO, 0x03, 0x00])),
            (DTYPE_DATA_MDR, bytes([CMD_EQEBB_GET_PARAM, 0x03])),
            (DTYPE_DATA_MDR, bytes([CMD_PLAY_GET_CAPABILITY, 0x01])),
            (DTYPE_DATA_MDR, bytes([CMD_PLAY_GET_STATUS, 0x01])),
            (DTYPE_DATA_MDR, bytes([CMD_PLAY_GET_PARAM, 0x20])),
            (DTYPE_DATA_MDR, bytes([CMD_PLAY_GET_PARAM, 0x21])),
            (DTYPE_DATA_MDR, bytes([CMD_AUDIO_GET_PARAM, 0x01])),
            (DTYPE_DATA_MDR, bytes([CMD_AUDIO_GET_PARAM, 0x02])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_CAPABILITY, 0xD1])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_CAPABILITY, 0xD2])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_CAPABILITY, 0xD3])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_CAPABILITY, 0xD4])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_PARAM, 0xD1])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_PARAM, 0xD2])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_PARAM, 0xD3])),
            (DTYPE_DATA_MDR, bytes([CMD_GS_GET_PARAM, 0xD4])),
            (DTYPE_DATA_MDR, bytes([CMD_POWER_GET_PARAM, 0x05])),
            (DTYPE_DATA_MDR, bytes([CMD_SYSTEM_GET_PARAM, 0x01])),
            (DTYPE_DATA_MDR_NO2, bytes([T2_PERI_GET_STATUS, 0x02])),
            (DTYPE_DATA_MDR_NO2, bytes([T2_PERI_GET_PARAM, 0x02])),
            (DTYPE_DATA_MDR_NO2, bytes([T2_VG_GET_PARAM, 0x01])),
            (DTYPE_DATA_MDR_NO2, bytes([T2_VG_GET_PARAM, 0x20])),
        ]
        for dt, pl in queries:
            if not self._running:
                break
            self.request(dt, pl, timeout=0.6)
        self._emit()

    def refresh_battery(self) -> None:
        if self._running:
            self.request(DTYPE_DATA_MDR, bytes([CMD_POWER_GET_STATUS, 0x00]), timeout=0.6)

    # --- High-level Setters ---

    def set_ambient_sound_control(
        self,
        enabled: bool,
        mode: int,
        voice_focus: bool,
        asm_level: int,
    ) -> None:
        """Set NC / Ambient Sound / Off (NcAsmInquiredType = 0x17).

        mode: 0 = Noise Cancelling, 1 = Ambient Sound
        asm_level: 1..20
        """
        lvl = max(1, min(20, int(asm_level)))
        payload = bytes([
            CMD_NCASM_SET_PARAM,
            0x17,
            0x01,  # ValueChangeStatus.CHANGED
            0x01 if enabled else 0x00,
            mode & 0xFF,
            0x01 if voice_focus else 0x00,
            lvl,
        ])
        self.send_only(DTYPE_DATA_MDR, payload)
        self.state.nc_asm_on = enabled
        self.state.nc_asm_mode = mode
        self.state.asm_voice_focus = voice_focus
        self.state.asm_level = lvl
        self._emit()

    def set_eq_and_ult(
        self,
        preset_id: int,
        ult_mode: int,
        bands: Optional[List[int]] = None,
    ) -> None:
        """Set Preset EQ, ULT Bass Mode (0=Off, 1=ULT1, 2=ULT2), and optional 6-band levels (-10..+10)."""
        pid = preset_id & 0xFF
        # If a non-supported factory preset was requested with custom bands, fall back to Custom (0xA0)
        if pid not in CUSTOM_EQ_PRESETS and self.state.eq_available_presets and pid not in self.state.eq_available_presets:
            if bands is not None:
                pid = next((p for p in CUSTOM_EQ_PRESETS if p in self.state.eq_available_presets), 0xA0)
        # Sony MDR v2 only accepts custom band steps for Custom/User slots (0xA0..0xA5);
        # factory presets (Off 0x00, 0x01..0x33, etc.) must send band_count = 0x00.
        if bands is not None and pid in CUSTOM_EQ_PRESETS:
            center = self.state.eq_center
            encoded = [max(0, min(20, int(v) + center)) for v in bands]
            payload = bytes([
                CMD_EQEBB_SET_PARAM,
                0x03,
                pid,
                ult_mode & 0xFF,
                len(encoded),
                *encoded,
            ])
        else:
            payload = bytes([
                CMD_EQEBB_SET_PARAM,
                0x03,
                pid,
                ult_mode & 0xFF,
                0x00,
            ])
        self.send_only(DTYPE_DATA_MDR, payload)
        # Re-read actual EQ bands & ULT mode from headphones so preset curves sync cleanly
        time.sleep(0.08)
        self.request(DTYPE_DATA_MDR, bytes([CMD_EQEBB_GET_PARAM, 0x03]), timeout=0.6)
        self._emit()

    def set_music_volume(self, vol: int) -> None:
        v = max(0, min(self.state.music_volume_max, int(vol)))
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_PLAY_SET_PARAM, 0x20, v]))
        self.state.music_volume = v
        self._emit()

    def set_call_volume(self, vol: int) -> None:
        v = max(0, min(self.state.call_volume_max, int(vol)))
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_PLAY_SET_PARAM, 0x21, v]))
        self.state.call_volume = v
        self._emit()

    def send_playback_control(self, control_code: int) -> None:
        """control_code: 0x07=PLAY, 0x01=PAUSE, 0x02=TRACK_UP, 0x03=TRACK_DOWN"""
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_PLAY_SET_STATUS, 0x01, 0x00, control_code & 0xFF]))

    def set_dsee(self, auto_enabled: bool) -> None:
        val = 0x01 if auto_enabled else 0x00
        inq = self.state.dsee_inquired_type
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_AUDIO_SET_PARAM, inq, val]))
        time.sleep(0.10)
        if self.request(DTYPE_DATA_MDR, bytes([CMD_AUDIO_GET_PARAM, inq]), timeout=0.6) is None:
            self.state.dsee_setting = val
        self.request(DTYPE_DATA_MDR, bytes([CMD_COMMON_GET_STATUS, 0x03]), timeout=0.5)
        self._emit()

    def set_connection_priority(self, stable_connection: bool) -> None:
        """0 = Priority on Sound Quality, 1 = Priority on Stable Connection."""
        val = 0x01 if stable_connection else 0x00
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_AUDIO_SET_PARAM, 0x02, val]))
        time.sleep(0.15)
        if self.request(DTYPE_DATA_MDR, bytes([CMD_AUDIO_GET_PARAM, 0x02]), timeout=0.6) is None:
            self.state.connection_priority = val
        self._emit()

    def set_general_setting(self, inquired_type: Union[int, str], enabled: bool) -> None:
        """Set Multipoint / Touch Panel / Sidetone via dynamic GS slot. Sony boolean: 0x00=ON, 0x01=OFF."""
        role_map = {0xD1: "multipoint", 0xD2: "touch_panel", 0xD3: "sidetone"}
        if isinstance(inquired_type, str):
            slot = self.state.gs_slots.get(inquired_type, 0xD2)
        else:
            role = role_map.get(inquired_type)
            slot = self.state.gs_slots.get(role, inquired_type) if role else inquired_type
        val = 0x00 if enabled else 0x01
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_GS_SET_PARAM, slot, 0x00, val]))
        # Allow reader thread to auto-confirm any CMD_ALERT_NTFY_PARAM (0x99 -> 0x98 POSITIVE)
        # and then verify actual hardware state via CMD_GS_GET_PARAM (0xD6).
        time.sleep(0.20)
        self.request(DTYPE_DATA_MDR, bytes([CMD_GS_GET_PARAM, slot]), timeout=0.6)
        self._emit()

    def set_pause_when_removed(self, enabled: bool) -> None:
        val = 0x00 if enabled else 0x01
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_SYSTEM_SET_PARAM, 0x01, val]))
        time.sleep(0.10)
        if self.request(DTYPE_DATA_MDR, bytes([CMD_SYSTEM_GET_PARAM, 0x01]), timeout=0.6) is None:
            self.state.pause_when_removed = enabled
        self._emit()

    def set_auto_power_off_when_removed(self, enabled: bool) -> None:
        # 0x10 = POWER_OFF_WHEN_REMOVED_FROM_EARS, 0x11 = POWER_OFF_DISABLE
        cur = 0x10 if enabled else 0x11
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_POWER_SET_PARAM, 0x05, cur, 0x10]))
        time.sleep(0.10)
        if self.request(DTYPE_DATA_MDR, bytes([CMD_POWER_GET_PARAM, 0x05]), timeout=0.6) is None:
            self.state.auto_power_off_when_removed = enabled
        self._emit()

    def set_voice_guidance_enabled(self, enabled: bool) -> None:
        # Table 2 Voice Guidance SET_PARAM (0x48): [0x48, 0x01, 0x00=ON / 0x01=OFF, language_id]
        val = 0x00 if enabled else 0x01
        lang = self.state.voice_guidance_language or 0x01
        self.send_only(DTYPE_DATA_MDR_NO2, bytes([T2_VG_SET_PARAM, 0x01, val, lang]))
        time.sleep(0.10)
        if self.request(DTYPE_DATA_MDR_NO2, bytes([T2_VG_GET_PARAM, 0x01]), timeout=0.6) is None:
            self.state.voice_guidance_enabled = enabled
        self._emit()

    def set_voice_guidance_volume(self, vol: int, feedback_sound: bool = False) -> None:
        """Set Voice Guidance volume (-2..+2).

        Sony MDR v2 Table 2 VOICE_GUIDANCE_SET_PARAM (0x48, inq=0x20) requires 4 bytes:
        [0x48, 0x20, signed_vol_byte, feedback_sound_on_off (0x00=ON, 0x01=OFF)].
        """
        v = max(-2, min(2, int(vol)))
        fb = 0x00 if feedback_sound else 0x01
        self.send_only(DTYPE_DATA_MDR_NO2, bytes([T2_VG_SET_PARAM, 0x20, v & 0xFF, fb]))
        time.sleep(0.10)
        if self.request(DTYPE_DATA_MDR_NO2, bytes([T2_VG_GET_PARAM, 0x20]), timeout=0.6) is None:
            self.state.voice_guidance_volume = v
        self._emit()

    def set_pairing_mode(self, enabled: bool) -> None:
        # [0x34, 0x02, bt_mode (0x00=NORMAL, 0x01=INQUIRY_SCAN), enable_disable (0x00=ENABLE)]
        mode = 0x01 if enabled else 0x00
        self.send_only(DTYPE_DATA_MDR_NO2, bytes([T2_PERI_SET_STATUS, 0x02, mode, 0x00]))
        time.sleep(0.12)
        if self.request(DTYPE_DATA_MDR_NO2, bytes([T2_PERI_GET_STATUS, 0x02]), timeout=0.6) is None:
            self.state.pairing_mode = enabled
        self._emit()

    def control_multipoint_device(self, mac: str, action: int) -> None:
        """action: 0=DISCONNECT, 1=CONNECT, 2=UNPAIR.

        Exact 20-byte format from PeripheralSetExtendedParam:
        [0x3C, 0x02, action, <17-byte ASCII MAC>]
        """
        mac_bytes = mac.upper().encode("ascii")
        if len(mac_bytes) != 17:
            return
        payload = bytes([T2_PERI_SET_EXT_PARAM, 0x02, action & 0xFF]) + mac_bytes
        self.send_only(DTYPE_DATA_MDR_NO2, payload)
        time.sleep(0.35)
        self.request(DTYPE_DATA_MDR_NO2, bytes([T2_PERI_GET_PARAM, 0x02]), timeout=0.8)

    def set_nc_amb_toggle_mode(self, mode: int) -> None:
        """Set physical NC/AMB button cycle (0x68 0x30 <1..4>).

        1 = NC + ASM + Off, 2 = NC + ASM, 3 = NC + Off, 4 = ASM + Off
        """
        m = mode if mode in NC_AMB_TOGGLE_MODES else 0x02
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_NCASM_SET_PARAM, 0x30, m]))
        self.state.nc_amb_toggle_mode = m
        self._emit()

    def switch_audio_source(self, mac: str) -> None:
        """Switch active multipoint playback source to target MAC (Table 2: 0x3C 0x01 <17B MAC>)."""
        mac_bytes = mac.upper().encode("ascii")
        if len(mac_bytes) != 17:
            return
        payload = bytes([T2_PERI_SET_EXT_PARAM, 0x01]) + mac_bytes
        self.send_only(DTYPE_DATA_MDR_NO2, payload)

    def state_to_dict(self) -> Dict[str, object]:
        s = self.state
        anc_mode_str = "off" if not s.nc_asm_on else ("nc" if s.nc_asm_mode == 0 else "ambient")
        return {
            "connected": s.connected,
            "mac": s.mac,
            "channel": s.channel,
            "model_name": s.model_name,
            "firmware_version": s.firmware_version,
            "battery_level": s.battery_level,
            "charging_status": s.charging_status,
            "codec": s.codec,
            "dsee_active": s.dsee_active,
            "dsee_setting": "auto" if s.dsee_setting == 1 else "off",
            "connection_priority": "stable" if s.connection_priority == 1 else "sound",
            "anc_mode": anc_mode_str,
            "asm_level": s.asm_level,
            "asm_voice_focus": s.asm_voice_focus,
            "nc_amb_toggle_mode": s.nc_amb_toggle_mode,
            "ult_mode": s.ult_mode,
            "eq_preset_id": s.eq_preset_id,
            "eq_preset_name": EQ_PRESET_NAMES.get(s.eq_preset_id, f"0x{s.eq_preset_id:02X}"),
            "eq_available_presets": list(s.eq_available_presets),
            "eq_band_labels": list(s.eq_band_labels),
            "eq_bands": list(s.eq_bands),
            "music_volume": s.music_volume,
            "music_volume_max": s.music_volume_max,
            "call_volume": s.call_volume,
            "call_volume_max": s.call_volume_max,
            "multipoint_enabled": s.multipoint_enabled,
            "touch_panel_enabled": s.touch_panel_enabled,
            "sidetone_enabled": s.sidetone_enabled,
            "pause_when_removed": s.pause_when_removed,
            "auto_power_off_when_removed": s.auto_power_off_when_removed,
            "pairing_mode": s.pairing_mode,
            "voice_guidance_enabled": s.voice_guidance_enabled,
            "voice_guidance_language": VOICE_GUIDANCE_LANGUAGES.get(
                s.voice_guidance_language, f"0x{s.voice_guidance_language:02X}"
            ),
            "voice_guidance_volume": s.voice_guidance_volume,
            "paired_devices": [
                {"mac": d.mac, "name": d.name, "connected": d.connected} for d in s.paired_devices
            ],
        }

    def power_off_headphones(self) -> None:
        """Turn off the headphones (USER_POWER_OFF)."""
        self.send_only(DTYPE_DATA_MDR, bytes([CMD_POWER_SET_STATUS, 0x03, 0x01]))
