#!/usr/bin/env python3
"""
Simple, dependency-free variant (no menu bar): a one-shot run that asks what
to do, syncs, and shows the result in native dialogs. The menu-bar app
(menubar_app.py) is the primary experience; this is a fallback you can also
run straight from Terminal:  python3 app_main.py
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sync_core as c  # noqa: E402


def _menu(items, prompt):
    lst = "{" + ", ".join(c._q(i) for i in items) + "}"
    rc, out = c._osa(
        "set r to choose from list %s with prompt %s with title %s\n"
        'if r is false then\nreturn "~CANCEL~"\nelse\nreturn item 1 of r\n'
        "end if" % (lst, c._q(prompt), c._q(c.APP)))
    return None if (rc != 0 or out == "~CANCEL~") else out


def main():
    c.ensure_dirs()
    if not c.have_bw():
        c.alert("The Bitwarden CLI (bw) isn't installed.\n\nInstall it with "
                "Homebrew:\n    brew install bitwarden-cli\n\nthen run  bw login"
                "  once in Terminal.", icon="stop")
        return

    choice = _menu(["Sync now (apply changes)", "Dry run (preview only)",
                    "Open last report", "Quit"], "What would you like to do?")
    if not choice or choice == "Quit":
        return
    if choice == "Open last report":
        if os.path.exists(c.REPORT):
            subprocess.run(["open", c.REPORT])
        else:
            c.alert("No report yet — run a sync or dry run first.")
        return

    apply = choice.startswith("Sync now")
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

    buttons = ["Done", "Open report"]
    if os.path.exists(c.IMPORT_CSV):
        buttons.append("Reveal import file")
    c.notify("Dry run complete" if not apply else "Sync complete")
    b = c.alert(res["summary"] + "\n\nThe export file was securely deleted.",
                buttons=tuple(buttons))
    if b == "Open report" and os.path.exists(c.REPORT):
        subprocess.run(["open", c.REPORT])
    elif b == "Reveal import file":
        subprocess.run(["open", "-R", c.IMPORT_CSV])


if __name__ == "__main__":
    main()
