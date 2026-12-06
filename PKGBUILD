# Maintainer: Dominik <domi7602@users.noreply.github.com>
pkgname=sony-sound-connect-desktop-git
pkgver=0.1.0
pkgrel=1
pkgdesc="Sony-Kopfhörer-Steuerung über Bluetooth-RFCOMM (GTK 3)"
arch=('any')
url="https://github.com/domi7602/sony-sound-connect-desktop"
license=('MIT')
depends=('python-gobject' 'python-cairo' 'gtk3' 'bluez' 'bluez-utils' 'libnotify' 'libayatana-appindicator' 'libpulse')
optdepends=(
  'bluez-deprecated-tools: Kanalerkennung über hcitool/sdptool'
  'pipewire-pulse: Audio-Profil-Umschaltung'
)
makedepends=('git')
provides=('sony-sound-connect')
conflicts=('sony-sound-connect')
source=("$pkgname::git+$url.git")
sha256sums=('SKIP')

pkgver() {
  cd "$pkgname"
  printf 'r%s.%s' "$(git rev-list --count HEAD)" "$(git rev-parse --short HEAD)"
}

package() {
  cd "$pkgname"
  install -d "$pkgdir/usr/lib/sony-sound-connect"
  install -m644 app.py ctl.py desktop_integration.py mdr_protocol.py "$pkgdir/usr/lib/sony-sound-connect/"
  install -d "$pkgdir/usr/bin"
  printf '#!/bin/sh\nexec python3 /usr/lib/sony-sound-connect/app.py "$@"\n' > "$pkgdir/usr/bin/sony-sound-connect"
  chmod 755 "$pkgdir/usr/bin/sony-sound-connect"
  install -Dm644 sony-sound-connect.desktop "$pkgdir/usr/share/applications/sony-sound-connect.desktop"
  install -Dm644 icon.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/sony-sound-connect.svg"
}