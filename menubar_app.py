#!/usr/bin/env python3
"""
Menu-bar (status bar) app for iCloud-Bitwarden Sync.

Lives in the macOS menu bar as a lock icon. Click it to run a dry run or a
real sync, open the last report, or reveal the Apple-import file. Uses `rumps`
(bundled in the app's virtualenv by build-app.sh) for the menu-bar item, and
the shared sync_core for everything else.
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rumps  # noqa: E402  (provided by the bundled virtualenv)

import sync_core as c  # noqa: E402


class SyncApp(rumps.App):
    def __init__(self):
        # Use the bundle's Resources dir when frozen (py2app sets RESOURCEPATH);
        # fall back to this file's dir when running loose from source.
        res = os.environ.get("RESOURCEPATH") or \
            os.path.dirname(os.path.abspath(__file__))
        icon = os.path.join(res, "menubar.png")
        if os.path.exists(icon):
            # Template image adapts to light/dark menu bars automatically.
            super().__init__("", icon=icon, template=True, quit_button=None)
        else:
            super().__init__("\U0001F510", quit_button=None)  # emoji fallback
        self.menu = [
            "Sync now (apply)",
            "Dry run (preview)",
            None,
            "Open last report",
            "Reveal import file",
            None,
            "Sign in to Bitwarden",
            "Account status",
            "Sign out",
            None,
            "Quit",
        ]

    # --- actions -------------------------------------------------------------

    def _run(self, apply):
        if not c.have_bw():
            c.alert("The Bitwarden CLI (bw) isn't installed.\n\n"
                    "Install it with Homebrew:\n    brew install bitwarden-cli\n"
                    "\nthen run  bw login  once in Terminal.", icon="stop")
            return
        if not c.sign_in():
            return
        csv_path = c.choose_csv()
        if not csv_path:
            return
        session = c.get_session()
        if not session:
            return
        res = c.run_sync(session, apply, csv_path)
        if not res["ok"]:
            c.alert("Sync failed:\n\n%s" % res["error"], icon="stop")
            return
        summary = res["summary"]
        headline = summary.splitlines()[0] if summary else "Done"
        rumps.notification(c.APP,
                           "Dry run complete" if not apply else "Sync complete",
                           headline)
        buttons = ["OK", "Open report"]
        if os.path.exists(c.IMPORT_CSV):
            buttons.append("Reveal import file")
        choice = c.alert(summary + "\n\nThe export file was securely deleted.",
                         buttons=tuple(buttons))
        if choice == "Open report" and os.path.exists(c.REPORT):
            subprocess.run(["open", c.REPORT])
        elif choice == "Reveal import file":
            subprocess.run(["open", "-R", c.IMPORT_CSV])

    @rumps.clicked("Sync now (apply)")
    def sync_now(self, _):
        self._run(apply=True)

    @rumps.clicked("Dry run (preview)")
    def dry_run(self, _):
        self._run(apply=False)

    @rumps.clicked("Open last report")
    def open_report(self, _):
        if os.path.exists(c.REPORT):
            subprocess.run(["open", c.REPORT])
        else:
            c.alert("No report yet — run a sync or dry run first.")

    @rumps.clicked("Reveal import file")
    def reveal_import(self, _):
        if os.path.exists(c.IMPORT_CSV):
            subprocess.run(["open", "-R", c.IMPORT_CSV])
        else:
            c.alert("No import file right now — nothing from Bitwarden to "
                    "import into Apple at the moment.")

    @rumps.clicked("Sign in to Bitwarden")
    def sign_in_item(self, _):
        if c.sign_in():
            s = c.bw_status()
            rumps.notification(c.APP, "Signed in",
                               s.get("userEmail") or "Ready to sync")

    @rumps.clicked("Account status")
    def account_status(self, _):
        s = c.bw_status()
        c.alert("Status:  %s\nServer:  %s\nAccount: %s"
                % (s.get("status", "?"),
                   s.get("serverUrl") or "bitwarden.com",
                   s.get("userEmail") or "—"))

    @rumps.clicked("Sign out")
    def sign_out_item(self, _):
        if c.alert("Sign out of Bitwarden on this Mac?",
                   buttons=("Cancel", "Sign out")) == "Sign out":
            c.bw_logout()
            rumps.notification(c.APP, "Signed out", "")

    @rumps.clicked("Quit")
    def quit_app(self, _):
        rumps.quit_application()


if __name__ == "__main__":
    app = SyncApp()
    # The bundle launches via a shell stub that exec's the venv Python, so the
    # process doesn't inherit the .app's LSUIElement identity. Set the menu-bar
    # agent (accessory) policy explicitly so the status item actually appears.
    try:
        from AppKit import (NSApplication,
                            NSApplicationActivationPolicyAccessory)
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory)
    except Exception:
        pass
    app.run()
