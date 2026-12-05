# Sony Sound Connect Desktop

Native Linux-Desktop-App (GTK 3 + Cinnamon System-Tray + Agenten-Modus) zur Steuerung deiner **Sony ULT WEAR** (und kompatibler Sony MDR v2 Kopfhörer) direkt über Bluetooth RFCOMM – entwickelt anhand der Protokollanalyse deiner installierten **Sony Sound Connect**-Android-APK (`com.sony.songpal.mdr`).

## Funktionen

- **Live-Statusleiste & Cinnamon-Tray:** Modellname, Firmware, Akkustand (`%` + Ladestatus), aktiver Codec (`SBC` / `AAC` / `LDAC`), ULT-, DSEE- & Agenten-Modus-Badge
- **Umgebungsgeräuschsteuerung:** Noise Cancelling / Umgebungsgeräusche (Stufe 1–20 + *Fokus auf Stimme*) / Aus, **NC/AMB-Tastenzyklus** (`0x69`) und **Auto-Ambient bei Calls / Mikrofon-Nutzung**
- **Bluetooth-Codec-Umschalter (PipeWire):** Direktes Wechseln zwischen verfügbaren Profilen (`SBC-XQ`, `LDAC`, `AAC`, `SBC`, `Headset mSBC`)
- **Unbegrenzte Komplett-Profile:** Speichere beliebig viele lokale Presets (EQ + ULT + ANC + DSEE gleichzeitig) inkl. Schnellzugriff im Tray-Menü
- **ULT Power Sound & 6-Band-Equalizer:** *ULT Aus / ULT 1 / ULT 2*, alle 12 Kopfhörer-Presets sowie 6-Band-Regler mit Echtzeit-Frequenzkurve
- **Multipoint & 1-Klick-Quellenwechsel:** 2-Geräte-Modus, Kopplungsmodus, **▶ Audio**-Quellenwechsel (`0x31`), Verbinden, Trennen und Entkoppeln
- **Desktop-Akku-Benachrichtigungen:** Automatische Cinnamon-Meldungen bei 20 % / 10 % Akku oder voller Ladung
- **Agenten-Modus & Globale Hotkeys:** Lokaler Unix-Domain-Socket (`$XDG_RUNTIME_DIR/sony-sound-connect.sock`, `0600`) mit Ein/Aus-Schalter, Live-Protokoll in der App und CLI-Brücke (`./ctl`)
- **Linux System Dashboard:** Startbutton im System-Tab und Tray-Menü für CPU, RAM, GPU, Netzwerk und Prozesse

## CLI / Agenten-Modus Beispiele

```bash
# Live-Status abfragen
./ctl status

# ANC / Umgebungsgeräusche steuern
./ctl anc nc
./ctl anc ambient --level 16 --voice on
./ctl --hotkey toggle-anc

# ULT-Modus & Equalizer
./ctl ult 2
./ctl --hotkey cycle-ult
./ctl eq --bands 3 1 0 2 3 2

# Komplett-Profil anwenden
./ctl profile apply "Gaming (Schritte & Klarheit)"

# Bluetooth-Codec auf SBC-XQ umschalten
./ctl codec set a2dp-sink-sbc_xq
```
