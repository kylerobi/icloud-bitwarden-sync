#!/bin/bash
# Build the menu-bar app "iCloud-Bitwarden Sync.app" with py2app.
#
# py2app bundles its own Python framework and a native launcher named after the
# app, so the app:
#   * shows as "iCloud-Bitwarden Sync" (with its icon) in Activity Monitor,
#   * runs with no dependency on the system or Xcode Python, and
#   * carries the native (no-Rosetta) `bw` CLI inside it.
#
# Needs internet once (to pip-install rumps + py2app and download bw) and a
# python.org framework build of Python 3 (py2app needs a framework build).
# Run on your Mac:
#     chmod +x build-app.sh && ./build-app.sh
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
cd "$SRC"
APP_NAME="iCloud-Bitwarden Sync"
DEST="$HOME/Applications/$APP_NAME.app"

for f in menubar_app.py sync_core.py sync_engine.py setup.py \
         icon/AppIcon.icns icon/menubar.png icon/menubar@2x.png; do
  [ -f "$SRC/$f" ] || { echo "missing $f next to build-app.sh"; exit 1; }
done

# --- pick a python.org framework build (py2app requires a framework build) ---
PYBUILD=""
for p in /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/*/bin/python3; do
  [ -x "$p" ] || continue
  fw="$("$p" -c 'import sysconfig;print(sysconfig.get_config_var("PYTHONFRAMEWORKPREFIX") or "")' 2>/dev/null || true)"
  arch="$("$p" -c 'import platform;print(platform.machine())' 2>/dev/null || true)"
  if [ "$fw" = "/Library/Frameworks" ] && [ "$arch" = "$(uname -m)" ]; then
    PYBUILD="$p"; break
  fi
done
if [ -z "$PYBUILD" ]; then
  echo "No python.org framework build of Python found for $(uname -m)."
  echo "Install one from https://www.python.org/downloads/macos/ and re-run."
  exit 1
fi
echo "Using framework Python: $PYBUILD ($("$PYBUILD" --version 2>&1))"

# --- fresh build venv (keeps the repo clean; app embeds the framework Python) -
BUILD="$SRC/.buildenv"
rm -rf "$BUILD" build dist
"$PYBUILD" -m venv "$BUILD"
"$BUILD/bin/python3" -m pip install --quiet --upgrade pip
echo "Installing rumps + py2app (needs internet)…"
"$BUILD/bin/python3" -m pip install --quiet rumps py2app

# --- download the native (arch-matched) Bitwarden CLI into ./bin -------------
echo "Downloading the native Bitwarden CLI (needs internet)…"
BIN="$SRC/bin"
rm -rf "$BIN"; mkdir -p "$BIN"
TMP="$(mktemp -d)"
case "$(uname -m)" in
  arm64)  BW_RE='bw-oss-macos-arm64-.*\.zip$' ;;
  x86_64) BW_RE='bw-oss-macos-[0-9].*\.zip$' ;;
  *) echo "Unsupported CPU: $(uname -m)"; exit 1 ;;
esac
BW_URL="$(curl -fsL "https://api.github.com/repos/bitwarden/clients/releases?per_page=30" \
  | "$PYBUILD" -c "
import sys, json, re
pat = re.compile(sys.argv[1])
for r in json.load(sys.stdin):
    if r['tag_name'].startswith('cli-'):
        for a in r['assets']:
            if pat.search(a['name']):
                print(a['browser_download_url']); raise SystemExit
" "$BW_RE")"
[ -n "$BW_URL" ] || { echo "Could not find a native bw build for $(uname -m)."; exit 1; }
curl -fL "$BW_URL" -o "$TMP/bw.zip" || { echo "Could not download bw."; exit 1; }
unzip -oq "$TMP/bw.zip" -d "$BIN"
chmod +x "$BIN/bw"
rm -rf "$TMP"

# --- build the app with py2app ----------------------------------------------
echo "Building the app bundle with py2app…"
"$BUILD/bin/python3" setup.py py2app >/dev/null

BUILT="$SRC/dist/$APP_NAME.app"
[ -d "$BUILT" ] || { echo "py2app did not produce $BUILT"; exit 1; }

# `bw` is a Node `pkg` binary with its JS payload appended after the Mach-O.
# Re-signing it (py2app may, and `--deep` definitely does) shifts that payload
# and breaks it ("Pkg: Error reading from file"). So restore the pristine copy
# and seal the app WITHOUT --deep: bw is in Resources/bin (not a nested-code
# location), so codesign seals it by hash as a resource and keeps its own
# Bitwarden signature intact, which is what lets it run on arm64.
cp "$BIN/bw" "$BUILT/Contents/Resources/bin/bw"
chmod +x "$BUILT/Contents/Resources/bin/bw"

# py2app records the build venv's python path in Info.plist (metadata only, not
# used at runtime). Neutralize it so no local build path ships in the app.
/usr/libexec/PlistBuddy -c "Set :PythonInfoDict:PythonExecutable python3" \
  "$BUILT/Contents/Info.plist" 2>/dev/null || true

codesign --force --sign - "$BUILT" >/dev/null 2>&1 || true
xattr -dr com.apple.quarantine "$BUILT" 2>/dev/null || true

# --- install into ~/Applications --------------------------------------------
mkdir -p "$HOME/Applications"
rm -rf "$DEST"
ditto "$BUILT" "$DEST"
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true

# --- sanity checks -----------------------------------------------------------
if ! "$DEST/Contents/Resources/bin/bw" --version >/dev/null 2>&1; then
  echo "Heads up: the bundled bw didn't run; re-run this installer."
fi

echo
echo "Built and installed: $DEST"
echo "It shows as \"$APP_NAME\" in Activity Monitor and needs no system Python."
echo "A lock icon appears in the menu bar when you launch it."
