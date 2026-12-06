# Sony Sound Connect Desktop

Native Linux-Desktop-App (GTK 3 + System-Tray + Agenten-Modus) zur Steuerung deiner **Sony ULT WEAR** (und kompatibler Sony MDR v2 Kopfhörer) direkt über Bluetooth RFCOMM – entwickelt anhand der Protokollanalyse deiner installierten **Sony Sound Connect**-Android-APK (`com.sony.songpal.mdr`).

Dieses unabhängige Projekt ist keine offizielle Sony-Anwendung. Die Protokollimplementierung dokumentiert einen Test mit ULT WEAR (WH-ULT900N, Firmware 2.1.0). Andere Modelle und Firmwarestände können abweichende Funktionen besitzen.

## Starten unter Arch Linux / CachyOS

Voraussetzungen: Python 3, GTK 3, PyGObject/Pycairo, BlueZ und PipeWire. Für die Tray-Integration wird Ayatana AppIndicator benötigt; Benachrichtigungen laufen über `notify-send` (libnotify) und funktionieren auch unter KDE.

```bash
git clone https://github.com/domi7602/sony-sound-connect-desktop.git
cd sony-sound-connect-desktop
sudo pacman -S --needed python-gobject python-cairo gtk3 bluez bluez-utils libayatana-appindicator libnotify
sudo systemctl enable --now bluetooth
./run.sh
```

Optional: `bluez-deprecated-tools` (Repository `extra`) liefert `hcitool` und `sdptool`; die App nutzt sie für die Bluetooth-Kanalerkennung und fällt ohne sie auf Standardwerte zurück.

Auf Debian/Ubuntu-basierten Systemen: `sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 bluez` (optional `libayatana-appindicator3-1`).

Kopple die Kopfhörer zunächst über die Bluetooth-Einstellungen des Desktops. Starte dann die Anwendung und stelle die Verbindung her. Für die CLI muss die Desktop-App laufen und der Agenten-Modus aktiviert sein.

## Funktionen

- **Live-Statusleiste & System-Tray:** Modellname, Firmware, Akkustand (`%` + Ladestatus), aktiver Codec (`SBC` / `AAC` / `LDAC`), ULT-, DSEE- & Agenten-Modus-Badge
- **Umgebungsgeräuschsteuerung:** Noise Cancelling / Umgebungsgeräusche (Stufe 1–20 + *Fokus auf Stimme*) / Aus, **NC/AMB-Tastenzyklus** (`0x69`) und **Auto-Ambient bei Calls / Mikrofon-Nutzung**
- **Bluetooth-Codec-Umschalter (PipeWire):** Direktes Wechseln zwischen verfügbaren Profilen (`SBC-XQ`, `LDAC`, `AAC`, `SBC`, `Headset mSBC`)
- **Unbegrenzte Komplett-Profile:** Speichere beliebig viele lokale Presets (EQ + ULT + ANC + DSEE gleichzeitig) inkl. Schnellzugriff im Tray-Menü
- **ULT Power Sound & 6-Band-Equalizer:** *ULT Aus / ULT 1 / ULT 2*, alle 12 Kopfhörer-Presets sowie 6-Band-Regler mit Echtzeit-Frequenzkurve
- **Multipoint & 1-Klick-Quellenwechsel:** 2-Geräte-Modus, Kopplungsmodus, **▶ Audio**-Quellenwechsel (`0x31`), Verbinden, Trennen und Entkoppeln
- **Desktop-Akku-Benachrichtigungen:** Automatische Desktop-Meldungen bei 20 % / 10 % Akku oder voller Ladung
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


## Aufbau

| Datei | Aufgabe |
| --- | --- |
| [app.py](app.py) | GTK-Oberfläche und Anwendungssteuerung |
| [mdr_protocol.py](mdr_protocol.py) | Bluetooth-Kommunikation mit dem Kopfhörer |
| [desktop_integration.py](desktop_integration.py) | Audio-Profile, Benachrichtigungen und Konfiguration |
| [agent_server.py](agent_server.py) | Lokale JSON-RPC-Kommunikation über Unix-Socket |
| [ctl.py](ctl.py) | Kommandozeilen-Client |

## Fehlerbehebung

- Gerät nicht gefunden: Bluetooth aktivieren, Kopplung und Erreichbarkeit prüfen.
- Codec fehlt: Die verfügbaren Audio-Profile hängen von Gerät, Treiber und PipeWire-Konfiguration ab.
- CLI antwortet nicht: Laufende App und Agenten-Modus prüfen. Der Socket ist lokal mit Dateirechten 0600; bei fehlendem XDG-Runtime-Verzeichnis gibt es einen benutzerspezifischen Pfad unter /tmp.
- Funktionen fehlen: Nicht alle Sony-Kopfhörer unterstützen dieselben MDR-Kommandos. Keine unbekannten Protokollbefehle auf ungetesteter Hardware ausführen.

## Lizenz

Eine separate Lizenzdatei liegt derzeit nicht im Repository.
