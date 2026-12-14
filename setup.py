"""
py2app build config for "iCloud-Bitwarden Sync".

Builds a self-contained menu-bar app: py2app bundles its own Python framework
and a native launcher named after the app, so it shows as "iCloud-Bitwarden
Sync" (with the app icon) in Activity Monitor and does not depend on any
system/Xcode Python. The native `bw` CLI is bundled under Resources/bin by
build-app.sh before this runs.

Build with:  python3 setup.py py2app   (see build-app.sh, which drives it)
"""

from setuptools import setup

APP = ["menubar_app.py"]

# The native Bitwarden CLI, dropped into ./bin by build-app.sh. Ends up at
# Contents/Resources/bin/bw; sync_core finds it via RESOURCEPATH.
DATA_FILES = [
    ("bin", ["bin/bw"]),
]

OPTIONS = {
    "iconfile": "icon/AppIcon.icns",
    "resources": ["icon/menubar.png", "icon/menubar@2x.png"],
    # sync_engine is imported lazily inside sync_core.run_sync; name both so the
    # dependency graph always bundles them.
    "includes": ["sync_core", "sync_engine"],
    "packages": ["rumps"],
    "plist": {
        "CFBundleName": "iCloud-Bitwarden Sync",
        "CFBundleDisplayName": "iCloud-Bitwarden Sync",
        "CFBundleIdentifier": "local.icloud-bw-sync",
        "CFBundleShortVersionString": "1.1.0",
        "CFBundleVersion": "1.1.0",
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,          # menu-bar only, no Dock icon
        "NSHighResolutionCapable": True,
        # Finder-launched apps inherit no locale, so Python would default text
        # I/O to ASCII and choke on any non-ASCII vault data. Force UTF-8.
        "LSEnvironment": {
            "PYTHONUTF8": "1",
            "LANG": "en_US.UTF-8",
            "LC_ALL": "en_US.UTF-8",
        },
    },
}

setup(
    name="iCloud-Bitwarden Sync",
    app=APP,
    data_files=DATA_FILES,
    options={"py2app": OPTIONS},
    setup_requires=["py2app"],
)
