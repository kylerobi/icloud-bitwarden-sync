#!/bin/bash
# Assemble the menu-bar app "iCloud-Bitwarden Sync.app" from the source files
# in this folder. Builds locally (no Gatekeeper quarantine) and bundles a small
# virtualenv containing `rumps` for the menu-bar item. Needs internet once, to
# pip-install rumps. Run on your Mac:
#     chmod +x build-app.sh && ./build-app.sh
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/iCloud-Bitwarden Sync.app"

for f in menubar_app.py app_main.py sync_core.py sync_engine.py; do
  [ -f "$SRC/$f" ] || { echo "missing $f next to build-app.sh"; exit 1; }
done

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$SRC/menubar_app.py" "$SRC/app_main.py" "$SRC/sync_core.py" \
   "$SRC/sync_engine.py" "$APP/Contents/Resources/"

echo "Creating virtualenv and installing rumps (needs internet)…"
/usr/bin/python3 -m venv "$APP/Contents/Resources/venv"
"$APP/Contents/Resources/venv/bin/python3" -m pip install --quiet --upgrade pip
"$APP/Contents/Resources/venv/bin/python3" -m pip install --quiet rumps

cat > "$APP/Contents/MacOS/run" <<'RUN'
#!/bin/bash
# Finder-launched apps get a minimal PATH; add Homebrew locations for `bw`.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "$0")" && pwd)"
RES="$DIR/../Resources"
exec "$RES/venv/bin/python3" "$RES/menubar_app.py"
RUN
chmod +x "$APP/Contents/MacOS/run"

# LSUIElement=true -> lives only in the menu bar, no Dock icon.
cat > "$APP/Contents/Info.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>iCloud-Bitwarden Sync</string>
  <key>CFBundleDisplayName</key><string>iCloud-Bitwarden Sync</string>
  <key>CFBundleIdentifier</key><string>local.icloud-bw-sync</string>
  <key>CFBundleExecutable</key><string>run</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PL

echo "Built: $APP"
echo
echo "A lock icon appears in the menu bar when you launch it."
echo "First launch only: right-click the app in Finder → Open, then confirm"
echo "(clears Gatekeeper for an unsigned local app)."
echo "If you move the app later, re-run this script — the bundled venv is"
echo "tied to its build location."