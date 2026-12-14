"""
Shared core for the iCloud-Bitwarden Sync apps (menu-bar and simple).

Native macOS dialogs via osascript, Keychain access, Bitwarden unlock, and the
call into sync_engine.py. Stdlib only — no third-party imports here, so this
module works under `python3 -I` and inside the app's virtualenv alike.
No passwords are stored by this module; the master password lives in the
macOS Keychain (if the user opts in), and the plaintext export is wiped.
"""

import os
import shutil
import subprocess

RES = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(RES, "sync_engine.py")
STATE_DIR = os.path.expanduser("~/.config/icloud-bw-sync")
OUT_DIR = os.path.expanduser("~/PasswordSync/out")
REPORT = os.path.join(OUT_DIR, "sync-report.txt")
IMPORT_CSV = os.path.join(OUT_DIR, "apple-import.csv")
KC_SERVICE = "bw-master"
KC_ACCOUNT = os.environ.get("USER") or "user"
APP = "iCloud-Bitwarden Sync"

# Finder-launched apps get a minimal PATH; make Homebrew's `bw` findable.
os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get(
    "PATH", "/usr/bin:/bin:/usr/sbin:/sbin")


# ----------------------------- native dialogs --------------------------------

def _osa(script):
    r = subprocess.run(["osascript", "-e", script],
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(text):
    _osa("display notification %s with title %s" % (_q(text), _q(APP)))


def alert(text, buttons=("OK",), icon="note"):
    btns = "{" + ", ".join(_q(b) for b in buttons) + "}"
    rc, out = _osa(
        "button returned of (display dialog %s buttons %s default button %s "
        "with title %s with icon %s)"
        % (_q(text), btns, _q(buttons[-1]), _q(APP), icon))
    return None if rc != 0 else out


def ask_secret(prompt):
    rc, out = _osa(
        'text returned of (display dialog %s with title %s default answer "" '
        "with hidden answer)" % (_q(prompt), _q(APP)))
    return None if rc != 0 else out


def choose_csv():
    rc, out = _osa(
        "POSIX path of (choose file with prompt %s of type "
        '{"csv", "public.comma-separated-values-text"})'
        % _q("Choose your Apple Passwords export (.csv)"))
    return None if rc != 0 else out


# ----------------------------- bitwarden / keychain --------------------------

def have_bw():
    return shutil.which("bw") is not None


def kc_get():
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def kc_set(pw):
    subprocess.run(
        ["security", "add-generic-password", "-U", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT, "-w", pw], capture_output=True, text=True)


def _unlock(master):
    env = dict(os.environ, BW_MASTER=master)
    r = subprocess.run(["bw", "unlock", "--passwordenv", "BW_MASTER", "--raw"],
                       capture_output=True, text=True, env=env)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip(), ""
    return None, (r.stderr.strip() or r.stdout.strip())


def get_session():
    """Return a BW session string, or None if the user bailed / it failed."""
    master = kc_get()
    if master:
        session, _ = _unlock(master)
        if session:
            return session
    master = ask_secret("Enter your Bitwarden master password:")
    if not master:
        return None
    session, err = _unlock(master)
    if not session:
        alert("Couldn't unlock Bitwarden.\n\n%s\n\nIf you've never signed in on "
              "this Mac, open Terminal and run:  bw login" % (err or ""),
              icon="stop")
        return None
    if alert("Save your master password to the macOS Keychain so you won't be "
             "asked again?", buttons=("Not now", "Save")) == "Save":
        kc_set(master)
    return session


# ----------------------------- sync ------------------------------------------

def ensure_dirs():
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    os.makedirs(OUT_DIR, mode=0o700, exist_ok=True)


def secure_delete(path):
    if subprocess.run(["rm", "-P", path]).returncode != 0:
        try:
            os.remove(path)
        except OSError:
            pass


def run_sync(session, apply, csv_path):
    """Run the engine. Returns {'ok': bool, 'summary': str} or
    {'ok': False, 'error': str}. Wipes the export on success."""
    ensure_dirs()
    env = dict(os.environ, BW_SESSION=session)
    subprocess.run(["bw", "sync"], env=env, capture_output=True, text=True)
    cmd = ["/usr/bin/python3", "-I", ENGINE, "--apple-csv", csv_path,
           "--state-dir", STATE_DIR, "--out-dir", OUT_DIR]
    if apply:
        cmd.append("--apply")
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    subprocess.run(["bw", "lock"], capture_output=True, text=True)
    if r.returncode != 0:
        return {"ok": False, "error": (r.stderr.strip() or r.stdout.strip())}
    secure_delete(csv_path)
    return {"ok": True, "summary": r.stdout.strip()}
