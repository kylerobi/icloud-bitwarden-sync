#!/bin/bash
# Double-click this in Finder to build and install the app.
# (It just runs build-app.sh next to it and keeps this window open.)
cd "$(dirname "$0")" || exit 1
chmod +x build-app.sh 2>/dev/null || true
./build-app.sh
status=$?
echo
if [ $status -eq 0 ]; then
  echo "All done. Look for the lock icon in your menu bar."
  echo "You can close this window."
else
  echo "The installer hit a problem (see above)."
fi
echo
echo "Press Return to close."
read -r _
