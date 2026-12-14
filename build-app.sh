#!/bin/bash
# Assemble "iCloud-Bitwarden Sync.app" from the source files in this folder.
# Builds locally so there's no Gatekeeper quarantine. Run on your Mac:
#     chmod +x build-app.sh && ./build-app.sh
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/iCloud-Bitwarden Sync.app"

for f in app_main.py sync_engine.py; do
  [ -f "$SRC/$f" ] || { echo "missing $f next to build-app.sh"; exit 1; }
done

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$SRC/app_main.py" "$SRC/sync_engine.py" "$APP/Contents/Resources/"

cat > "$APP/Contents/MacOS/run" <<'RUN'
#!/bin/bash
# Finder-launched apps get a minimal PATH; add Homebrew locations for `bw`.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "$0")" && pwd)"
exec /usr/bin/python3 -I "$DIR/../Resources/app_main.py"
RUN
chmod +x "$APP/Contents/MacOS/run"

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
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PL

echo "Built: $APP"
echo
echo "First launch only: right-click the app in Finder and choose Open,"
echo "then confirm — this clears Gatekeeper for an unsigned local app."