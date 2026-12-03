#!/usr/bin/env bash
# Zephyr Pin Configurator desktop installer for Linux.
#
#   ./install-linux.sh --release [vX.Y.Z] download a GitHub release (latest if no tag)
#   ./install-linux.sh                    build this checkout and install it
#   ./install-linux.sh --file <package>   install a .deb, .rpm, .pacman or .AppImage you already have
#   ./install-linux.sh --user             per-user AppImage install (no sudo), any distro
#   ./install-linux.sh --uninstall        remove it (your data and settings are kept)
#
# How it installs:
#   Debian/Ubuntu  .deb through apt       -> "/opt/Pin Configurator", `pin-configurator` on PATH
#   Fedora/SUSE    .rpm through dnf/zypper (same layout)
#   Arch Linux     .pacman through pacman (same layout)
#   anything else  AppImage in ~/.local/opt/pin-configurator, `pin-configurator` in
#                  ~/.local/bin, menu entry (also what --user picks)
# The deb/rpm/pacman route asks for sudo once; the AppImage route never does.
# The app bundles its own backend: no Python is needed to run it.
set -euo pipefail
cd "$(dirname "$0")"
here="$(pwd -P)"

REPO="xsession/pin_configurator"
PKG_NAME="pin-configurator"   # package name in the .deb/.rpm/.pacman (electron/package.json "name")
APP_DIR="/opt/Pin Configurator"
user_dir="${XDG_DATA_HOME:-$HOME/.local/share}"
opt_dir="$HOME/.local/opt/pin-configurator"
bin_dir="$HOME/.local/bin"

source="build"   # build | release | file
tag=""
file=""
mode="auto"      # auto | user
uninstall=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --release) source="release"; if [ "${2:-}" ] && [ "${2#-}" = "$2" ]; then tag="$2"; shift; fi; shift ;;
    --file) source="file"; file="${2:?--file needs a path}"; shift 2 ;;
    --user) mode="user"; shift ;;
    --uninstall) uninstall=1; shift ;;
    -h|--help) sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n== %s ==\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
die() { echo "error: $*" >&2; exit 1; }
sudo_cmd() { if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi; }

case "$(uname -m)" in
  x86_64|amd64) deb_arch=amd64; rpm_arch=x86_64; app_arch=x86_64; eb_arch=x64 ;;
  aarch64|arm64) deb_arch=arm64; rpm_arch=aarch64; app_arch=arm64; eb_arch=arm64 ;;
  *) die "unsupported CPU: $(uname -m)" ;;
esac

if [ "$mode" = "user" ]; then
  kind="appimage"
elif have apt-get && have dpkg; then
  kind="deb"
elif have dnf || have zypper; then
  kind="rpm"
elif have pacman; then
  kind="pacman"
else
  kind="appimage"
fi

remove_user_install() {
  rm -f "$bin_dir/pin-configurator" "$user_dir/applications/pin-configurator.desktop" \
    "$user_dir/icons/hicolor/512x512/apps/pin-configurator.png"
  rm -rf "$opt_dir"
  if have update-desktop-database; then update-desktop-database -q "$user_dir/applications" 2>/dev/null || true; fi
}

if [ "$uninstall" -eq 1 ]; then
  step "Removing Zephyr Pin Configurator"
  removed=0
  if [ -e "$opt_dir" ] || [ -e "$user_dir/applications/pin-configurator.desktop" ]; then
    remove_user_install; echo "removed the per-user AppImage install"; removed=1
  fi
  if have dpkg && dpkg -s "$PKG_NAME" >/dev/null 2>&1; then sudo_cmd apt-get remove -y "$PKG_NAME"; removed=1
  elif have rpm && rpm -q "$PKG_NAME" >/dev/null 2>&1; then
    if have dnf; then sudo_cmd dnf remove -y "$PKG_NAME"; else sudo_cmd zypper --non-interactive remove "$PKG_NAME"; fi
    removed=1
  elif have pacman && pacman -Q "$PKG_NAME" >/dev/null 2>&1; then sudo_cmd pacman -R --noconfirm "$PKG_NAME"; removed=1
  fi
  [ "$removed" -eq 1 ] || echo "Zephyr Pin Configurator is not installed."
  echo "Your data is kept in ${XDG_CONFIG_HOME:-$HOME/.config}/$PKG_NAME."
  exit 0
fi

# --- 1. Get a package -------------------------------------------------------
pkg=""
case "$source" in
  file)
    [ -f "$file" ] || die "no such file: $file"
    pkg="$(cd "$(dirname "$file")" && pwd -P)/$(basename "$file")"
    case "$pkg" in
      *.deb) kind="deb" ;; *.rpm) kind="rpm" ;; *.pacman) kind="pacman" ;; *.AppImage) kind="appimage" ;;
      *) die "expected a .deb, .rpm, .pacman or .AppImage file" ;;
    esac ;;

  release)
    have curl || die "curl is required to download a release"
    step "Looking up the ${tag:-latest} release of $REPO"
    if [ -n "$tag" ]; then api="https://api.github.com/repos/$REPO/releases/tags/$tag"; else api="https://api.github.com/repos/$REPO/releases/latest"; fi
    case "$kind" in
      deb) pattern="linux-$deb_arch\\.deb" ;;
      rpm) pattern="linux-$rpm_arch\\.rpm" ;;
      pacman) pattern="linux-($rpm_arch|$eb_arch)\\.pacman" ;;
      *) pattern="linux-$app_arch\\.AppImage" ;;
    esac
    url="$(curl -fsSL "$api" | grep -o '"browser_download_url": *"[^"]*"' | sed 's/.*"\(http[^"]*\)"/\1/' | grep -E "$pattern\$" | head -n1 || true)"
    [ -n "$url" ] || die "no $kind package for $(uname -m) in the ${tag:-latest} release (build from source instead: ./install-linux.sh)"
    tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
    pkg="$tmp/$(basename "$url")"
    echo "downloading $(basename "$url")"
    curl -fL --progress-bar -o "$pkg" "$url"
    sums_url="$(dirname "$url")/SHA256SUMS.txt"
    if curl -fsSL -o "$tmp/SHA256SUMS.txt" "$sums_url" 2>/dev/null; then
      (cd "$tmp" && grep " $(basename "$pkg")\$" SHA256SUMS.txt | sha256sum -c -) || die "checksum mismatch for $(basename "$pkg")"
    fi ;;

  build)
    [ -f run.py ] && [ -d electron ] || die "run this from a Pin Configurator checkout, or use --release / --file"
    have npm || die "Node.js and npm are required to build (or use --release)"
    py=""
    for c in python3.13 python3.12 python3.11 python3.10 python3; do
      if have "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then py="$c"; break; fi
    done
    [ -n "$py" ] || die "Python 3.10+ is required to build (or use --release)"
    if [ "$kind" = "rpm" ] && ! have rpmbuild; then
      echo "rpmbuild is missing, so this machine gets the AppImage (install rpm-build to get an .rpm)."
      kind="appimage"
    fi
    if [ "$kind" = "pacman" ] && ! have bsdtar; then
      echo "bsdtar is missing, so this machine gets the AppImage (install libarchive to get a .pacman)."
      kind="appimage"
    fi
    case "$kind" in deb) target=deb ;; rpm) target=rpm ;; pacman) target=pacman ;; *) target=AppImage ;; esac
    version="$(cat VERSION)"
    step "Preparing the build environment (.venv-build)"
    [ -x .venv-build/bin/python ] || "$py" -m venv .venv-build
    .venv-build/bin/python -m pip install -q --upgrade pip
    .venv-build/bin/python -m pip install -q -r requirements.txt pyinstaller
    step "Freezing the backend"
    .venv-build/bin/python scripts/build_backend.py
    step "Packaging Zephyr Pin Configurator $version ($target, $eb_arch)"
    (cd electron && npm ci --no-audit --no-fund)
    rm -f release/PinConfigurator-"$version"-linux-*
    (cd electron && npx electron-builder --linux "$target" "--$eb_arch" --publish never)
    case "$kind" in
      deb) pkg="$here/release/PinConfigurator-$version-linux-$deb_arch.deb" ;;
      rpm) pkg="$here/release/PinConfigurator-$version-linux-$rpm_arch.rpm" ;;
      pacman) pkg="$(ls -t "$here"/release/PinConfigurator-"$version"-linux-*.pacman 2>/dev/null | head -n1 || true)" ;;
      *) pkg="$here/release/PinConfigurator-$version-linux-$app_arch.AppImage" ;;
    esac
    [ -f "$pkg" ] || die "packaging finished but $pkg is missing (see release/)" ;;
esac

# --- 2. Install it ------------------------------------------------------------
if pgrep -f "$APP_DIR/pin-configurator" >/dev/null 2>&1 || pgrep -f "$opt_dir/PinConfigurator.AppImage" >/dev/null 2>&1; then
  echo "note: Zephyr Pin Configurator is running; restart it after the install to get the new version."
fi

step "Installing $(basename "$pkg")"
case "$kind" in
  deb)
    sudo_cmd apt-get install -y --allow-downgrades "$pkg"
    if [ -e "$opt_dir" ]; then remove_user_install; echo "removed the older per-user AppImage install"; fi
    installed="$(dpkg-query -W -f '${Version}' "$PKG_NAME" 2>/dev/null || true)"
    where="$APP_DIR (run: pin-configurator)" ;;
  rpm)
    if have dnf; then sudo_cmd dnf install -y --allowerasing "$pkg"; else sudo_cmd zypper --non-interactive install --allow-unsigned-rpm --oldpackage "$pkg"; fi
    if [ -e "$opt_dir" ]; then remove_user_install; echo "removed the older per-user AppImage install"; fi
    installed="$(rpm -q --qf '%{VERSION}' "$PKG_NAME" 2>/dev/null || true)"
    where="$APP_DIR (run: pin-configurator)" ;;
  pacman)
    sudo_cmd pacman -U --noconfirm "$pkg"
    if [ -e "$opt_dir" ]; then remove_user_install; echo "removed the older per-user AppImage install"; fi
    installed="$(pacman -Q "$PKG_NAME" 2>/dev/null | awk '{print $2}' || true)"
    where="$APP_DIR (run: pin-configurator)" ;;
  appimage)
    mkdir -p "$opt_dir" "$bin_dir" "$user_dir/applications" "$user_dir/icons/hicolor/512x512/apps"
    install -m 0755 "$pkg" "$opt_dir/PinConfigurator.AppImage.new"
    mv -f "$opt_dir/PinConfigurator.AppImage.new" "$opt_dir/PinConfigurator.AppImage"
    ln -sf "$opt_dir/PinConfigurator.AppImage" "$bin_dir/pin-configurator"
    if [ -f "$here/electron/resources/icon.png" ]; then
      cp "$here/electron/resources/icon.png" "$user_dir/icons/hicolor/512x512/apps/pin-configurator.png"
    fi
    cat > "$user_dir/applications/pin-configurator.desktop" <<DESKTOP
[Desktop Entry]
Name=Zephyr Pin Configurator
Comment=Pin, clock and peripheral configurator for Zephyr RTOS
Exec="$opt_dir/PinConfigurator.AppImage" %U
Icon=pin-configurator
Terminal=false
Type=Application
Categories=Development;
StartupWMClass=Pin Configurator
DESKTOP
    if have update-desktop-database; then update-desktop-database -q "$user_dir/applications" 2>/dev/null || true; fi
    # AppImages need FUSE 2 to start; say so instead of failing at first launch.
    if ! grep -q 'libfuse\.so\.2' < <(ldconfig -p 2>/dev/null); then
      echo "note: AppImages need libfuse2 (Debian/Ubuntu: sudo apt install libfuse2t64 or libfuse2)."
    fi
    case ":$PATH:" in *":$bin_dir:"*) ;; *) echo "note: add $bin_dir to PATH to run 'pin-configurator' from a terminal." ;; esac
    installed="$(basename "$pkg" | sed -n 's/^PinConfigurator-\([0-9][^-]*\(-[a-z][0-9A-Za-z.]*\)\{0,1\}\)-linux-.*/\1/p')"
    where="$opt_dir/PinConfigurator.AppImage (run: pin-configurator)" ;;
esac

echo
echo "Zephyr Pin Configurator ${installed:-?} installed: $where"
