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
# App icon (Finder/Get Info) and the menu-bar template icon.
cp "$SRC/icon/AppIcon.icns" "$APP/Contents/Resources/" 2>/dev/null || true
cp "$SRC/icon/menubar.png" "$SRC/icon/menubar@2x.png" \
   "$APP/Contents/Resources/" 2>/dev/null || true

echo "Creating virtualenv and installing rumps (needs internet)…"
/usr/bin/python3 -m venv "$APP/Contents/Resources/venv"
"$APP/Contents/Resources/venv/bin/python3" -m pip install --quiet --upgrade pip
"$APP/Contents/Resources/venv/bin/python3" -m pip install --quiet rumps

echo "Downloading the native Bitwarden CLI and bundling it (needs internet)…"
BIN="$APP/Contents/Resources/bin"
mkdir -p "$BIN"
TMP="$(mktemp -d)"
# Pick the CLI build that matches this Mac's CPU, so it runs natively with no
# Rosetta. Bitwarden ships per-arch macOS binaries on its GitHub releases.
case "$(uname -m)" in
  arm64)  BW_RE='bw-oss-macos-arm64-.*\.zip$' ;;
  x86_64) BW_RE='bw-oss-macos-[0-9].*\.zip$' ;;
  *) echo "Unsupported CPU: $(uname -m)"; exit 1 ;;
esac
BW_URL="$(curl -fsL "https://api.github.com/repos/bitwarden/clients/releases?per_page=30" \
  | /usr/bin/python3 -c "
import sys, json, re
pat = re.compile(sys.argv[1])
for r in json.load(sys.stdin):
    if r['tag_name'].startswith('cli-'):
        for a in r['assets']:
            if pat.search(a['name']):
                print(a['browser_download_url']); raise SystemExit
" "$BW_RE")"
if [ -z "$BW_URL" ]; then
  echo "Could not find a native Bitwarden CLI build for $(uname -m). Re-run later."
  exit 1
fi
if ! curl -fL "$BW_URL" -o "$TMP/bw.zip"; then
  echo "Could not download the Bitwarden CLI. Check your connection and re-run."
  exit 1
fi
unzip -oq "$TMP/bw.zip" -d "$BIN"
chmod +x "$BIN/bw"
rm -rf "$TMP"

cat > "$APP/Contents/MacOS/run" <<'RUN'
#!/bin/bash
# Finder-launched apps get a minimal PATH; add Homebrew locations for `bw`.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DIR="$(cd "$(dirname "$0")" && pwd)"
RES="$DIR/../Resources"
# Do NOT `exec` here: when launched via Finder/LaunchServices, exec-replacing
# this stub detaches the process from the app registration and the menu-bar
# status item never appears. Keeping this shell as the parent and running
# Python as its child preserves the status item.
"$RES/venv/bin/python3" "$RES/menubar_app.py"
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
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PL

# Clear the quarantine flag (from the downloaded bw) across the bundle so it
# launches without "unidentified developer" prompts.
xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true

# Sanity-check that the native bw runs (no Rosetta needed).
if ! "$BIN/bw" --version >/dev/null 2>&1; then
  echo
  echo "Heads up: the bundled bw didn't run. Re-run this installer; if it keeps"
  echo "failing, your network may have blocked the CLI download."
fi

echo
echo "Built: $APP"
echo "A lock icon appears in the menu bar when you launch it. Everything —"
echo "sign-in included — happens in the app; no Terminal needed from here on."
echo "If you move the app later, run this installer again (the bundled Python"
echo "environment is tied to its build location)."