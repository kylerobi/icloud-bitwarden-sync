#!/usr/bin/env python3
"""
Interactive controller for the "iCloud-Bitwarden Sync" app bundle.

Launched by Contents/MacOS/run. Talks to the user through native macOS
dialogs (osascript), unlocks Bitwarden, then drives sync_engine.py. Stdlib
only. No passwords are stored by this file; the master password is held in
the macOS Keychain (if you let it) and a plaintext export is wiped after use.
"""

import os
import subprocess
import shutil

RES = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(RES, "sync_engine.py")
STATE_DIR = os.path.expanduser("~/.config/icloud-bw-sync")
OUT_DIR = os.path.expanduser("~/PasswordSync/out")
KC_SERVICE = "bw-master"
KC_ACCOUNT = os.environ.get("USER") or "user"
APP = "iCloud–Bitwarden Sync"

# Finder-launched apps get a bare PATH; make sure Homebrew's bw is findable.
os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get(
    "PATH", "/usr/bin:/bin:/usr/sbin:/sbin")


# ----------------------------- native dialogs --------------------------------

def _osa(script):
    r = subprocess.run(["osascript", "-e", script],
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(text):
    _osa("display notification %s with title %s" % (_q(text), _q(APP)))


def alert(text, buttons=("OK",), icon="note"):
    btns = "{" + ", ".join(_q(b) for b in buttons) + "}"
    rc, out, _ = _osa(
        "button returned of (display dialog %s buttons %s default button %s "
        "with title %s with icon %s)"
        % (_q(text), btns, _q(buttons[-1]), _q(APP), icon))
    return None if rc != 0 else out


def ask_secret(prompt):
    rc, out, _ = _osa(
        'text returned of (display dialog %s with title %s default answer "" '
        "with hidden answer)" % (_q(prompt), _q(APP)))
    return None if rc != 0 else out


def choose_menu(items, prompt):
    lst = "{" + ", ".join(_q(i) for i in items) + "}"
    rc, out, _ = _osa(
        "set c to choose from list %s with prompt %s with title %s\n"
        'if c is false then\nreturn "~CANCEL~"\nelse\nreturn item 1 of c\n'
        "end if" % (lst, _q(prompt), _q(APP)))
    return None if (rc != 0 or out == "~CANCEL~") else out


def choose_csv():
    rc, out, _ = _osa(
        "POSIX path of (choose file with prompt %s of type "
        '{"csv", "public.comma-separated-values-text"})'
        % _q("Choose your Apple Passwords export (.csv)"))
    return None if rc != 0 else out


# ----------------------------- bitwarden / keychain --------------------------

def kc_get():
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def kc_set(pw):
    subprocess.run(
        ["security", "add-generic-password", "-U", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT, "-w", pw], capture_output=True, text=True)


def unlock(master):
    env = dict(os.environ, BW_MASTER=master)
    r = subprocess.run(["bw", "unlock", "--passwordenv", "BW_MASTER", "--raw"],
                       capture_output=True, text=True, env=env)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip(), ""
    return None, (r.stderr.strip() or r.stdout.strip())


def secure_delete(path):
    if subprocess.run(["rm", "-P", path]).returncode != 0:
        try:
            os.remove(path)
        except OSError:
            pass


# ----------------------------- flow ------------------------------------------

def get_session():
    """Return a BW session string, or None if the user bailed / it failed."""
    master = kc_get()
    if master:
        session, err = unlock(master)
        if session:
            return session
        # Stored password no longer works (changed it?). Fall through to ask.
    master = ask_secret("Enter your Bitwarden master password:")
    if not master:
        return None
    session, err = unlock(master)
    if not session:
        alert("Couldn't unlock Bitwarden.\n\n%s\n\nIf you've never signed in "
              "on this Mac, open Terminal and run:  bw login" % (err or ""),
              icon="stop")
        return None
    if alert("Save your master password to the macOS Keychain so you won't be "
             "asked again?", buttons=("Not now", "Save")) == "Save":
        kc_set(master)
    return session


def main():
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)
    report = os.path.join(OUT_DIR, "sync-report.txt")
    import_csv = os.path.join(OUT_DIR, "apple-import.csv")

    if not shutil.which("bw"):
        alert("The Bitwarden CLI (bw) isn't installed.\n\nInstall it with "
              "Homebrew:\n    brew install bitwarden-cli\n\nthen run  bw login "
              "once in Terminal.", icon="stop")
        return

    choice = choose_menu(
        ["Sync now (apply changes)", "Dry run (preview only)",
         "Open last report", "Quit"],
        "What would you like to do?")
    if not choice or choice == "Quit":
        return
    if choice == "Open last report":
        if os.path.exists(report):
            subprocess.run(["open", report])
        else:
            alert("No report yet — run a sync or dry run first.")
        return

    apply = choice.startswith("Sync now")
    csv_path = choose_csv()
    if not csv_path:
        return

    session = get_session()
    if not session:
        return

    env = dict(os.environ, BW_SESSION=session)
    subprocess.run(["bw", "sync"], env=env, capture_output=True, text=True)
    cmd = ["/usr/bin/python3", "-I", ENGINE, "--apple-csv", csv_path,
           "--state-dir", STATE_DIR, "--out-dir", OUT_DIR]
    if apply:
        cmd.append("--apply")
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    subprocess.run(["bw", "lock"], capture_output=True, text=True)

    if r.returncode != 0:
        alert("Sync failed:\n\n%s" % (r.stderr.strip() or r.stdout.strip()),
              icon="stop")
        return

    secure_delete(csv_path)
    summary = r.stdout.strip()
    tail = "\n\nThe export file was securely deleted."
    buttons = ["Done", "Open report"]
    if os.path.exists(import_csv):
        buttons.append("Reveal import file")
    notify("Dry run complete" if not apply else "Sync complete")
    b = alert(summary + tail, buttons=tuple(buttons))
    if b == "Open report" and os.path.exists(report):
        subprocess.run(["open", report])
    elif b == "Reveal import file":
        subprocess.run(["open", "-R", import_csv])


if __name__ == "__main__":
    main()
