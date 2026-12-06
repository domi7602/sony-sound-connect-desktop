#!/usr/bin/env bash
# Installiert Starter, Icon und Desktop-Eintrag im Benutzerverzeichnis.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
DESKTOP_DIR="$HOME/.local/share/applications"

mkdir -p "$BIN_DIR" "$ICON_DIR" "$DESKTOP_DIR"

# Starter-Wrapper: verweist auf dieses Repository, egal wo es liegt.
cat > "$BIN_DIR/sony-sound-connect" <<EOF
#!/usr/bin/env bash
exec "$SCRIPT_DIR/run.sh" "\$@"
EOF
chmod +x "$BIN_DIR/sony-sound-connect"

install -m 644 "$SCRIPT_DIR/icon.svg" "$ICON_DIR/sony-sound-connect.svg"
install -m 644 "$SCRIPT_DIR/sony-sound-connect.desktop" "$DESKTOP_DIR/sony-sound-connect.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Starter installiert: $BIN_DIR/sony-sound-connect"
echo "Desktop-Eintrag: $DESKTOP_DIR/sony-sound-connect.desktop"
