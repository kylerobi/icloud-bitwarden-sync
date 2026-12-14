#!/bin/bash
# Wrapper: unlock Bitwarden, run the merge engine on the newest export CSV,
# then securely wipe the export. Triggered by launchd when a file lands in
# WATCH_DIR, or run by hand.
#
# Edit the CONFIG block, then: chmod +x sync.sh
set -euo pipefail

# ----------------------------- CONFIG ----------------------------------------
# Folder you drop the Apple Passwords export into.
WATCH_DIR="$HOME/PasswordSync/inbox"
# Where apple-import.csv and sync-report.txt are written.
OUT_DIR="$HOME/PasswordSync/out"
# Baseline + salt live here (hashes only, never plaintext).
STATE_DIR="$HOME/.config/icloud-bw-sync"
# Full path to the engine (next to this script by default).
ENGINE="$(cd "$(dirname "$0")" && pwd)/sync_engine.py"
# Keychain item holding your Bitwarden master password (see README to create).
KC_SERVICE="bw-master"
KC_ACCOUNT="$USER"
# Set to 1 only AFTER you have reviewed a dry-run report and trust it.
APPLY=0
# -----------------------------------------------------------------------------

LOG="$OUT_DIR/sync.log"
mkdir -p "$WATCH_DIR" "$OUT_DIR" "$STATE_DIR"
chmod 700 "$WATCH_DIR" "$OUT_DIR" "$STATE_DIR"
exec >>"$LOG" 2>&1
echo "=== $(date) sync run ==="

command -v bw >/dev/null || { echo "bw CLI not found on PATH"; exit 1; }

# Newest CSV in the inbox, if any.
CSV="$(ls -t "$WATCH_DIR"/*.csv 2>/dev/null | head -n1 || true)"
if [ -z "${CSV:-}" ]; then
  echo "no export CSV in $WATCH_DIR; nothing to do"
  exit 0
fi
echo "using export: $CSV"

# Unlock the vault non-interactively using the Keychain-stored master password.
MASTER="$(security find-generic-password -w -s "$KC_SERVICE" -a "$KC_ACCOUNT" 2>/dev/null || true)"
if [ -z "$MASTER" ]; then
  echo "no master password in Keychain ($KC_SERVICE/$KC_ACCOUNT); see README"
  exit 1
fi
bw sync --session "$(BW_MASTER="$MASTER" bw unlock --passwordenv BW_MASTER --raw)" >/dev/null 2>&1 || true
BW_SESSION="$(BW_MASTER="$MASTER" bw unlock --passwordenv BW_MASTER --raw)"
export BW_SESSION
unset MASTER

APPLY_FLAG=""
[ "$APPLY" = "1" ] && APPLY_FLAG="--apply"

python3 -I "$ENGINE" \
  --apple-csv "$CSV" \
  --state-dir "$STATE_DIR" \
  --out-dir "$OUT_DIR" \
  $APPLY_FLAG

# Securely remove the export (rm -P overwrites before unlinking on macOS).
rm -P "$CSV" 2>/dev/null || rm -f "$CSV"
echo "export wiped"

bw lock >/dev/null 2>&1 || true
echo "=== done ==="
