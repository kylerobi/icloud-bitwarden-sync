"""
Shared core for the iCloud-Bitwarden Sync apps (menu-bar and simple).

Native macOS dialogs via osascript, Keychain access, Bitwarden unlock, and the
call into sync_engine.py. Stdlib only — no third-party imports here, so this
module works under `python3 -I` and inside the app's virtualenv alike.
No passwords are stored by this module; the master password lives in the
macOS Keychain (if the user opts in), and the plaintext export is wiped.
"""

import json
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

# Prefer the `bw` bundled inside the app (Resources/bin), then Homebrew, then
# the system PATH. Prepending here means the engine subprocess inherits it too.
_BIN = os.path.join(RES, "bin")
os.environ["PATH"] = _BIN + ":/opt/homebrew/bin:/usr/local/bin:" + \
    os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")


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


def ask_text(prompt, default=""):
    rc, out = _osa(
        "text returned of (display dialog %s with title %s default answer %s)"
        % (_q(prompt), _q(APP), _q(default)))
    return None if rc != 0 else out


def choose_list(items, prompt):
    lst = "{" + ", ".join(_q(i) for i in items) + "}"
    rc, out = _osa(
        "set r to choose from list %s with prompt %s with title %s\n"
        'if r is false then\nreturn "~CANCEL~"\nelse\nreturn item 1 of r\n'
        "end if" % (lst, _q(prompt), _q(APP)))
    return None if (rc != 0 or out == "~CANCEL~") else out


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


def bw_status():
    r = subprocess.run(["bw", "status"], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except (ValueError, TypeError):
        return {"status": "unknown"}


def bw_authenticated():
    return bw_status().get("status") in ("locked", "unlocked")


def bw_set_server(url):
    subprocess.run(["bw", "config", "server", url],
                   capture_output=True, text=True)


def _login_result(r):
    out, err = r.stdout.strip(), r.stderr.strip()
    if r.returncode == 0:
        return {"ok": True, "session": out}
    low = (out + " " + err).lower()
    if "two-step" in low or "two step" in low or "--code" in low:
        return {"ok": False, "need2fa": True, "error": err or out}
    return {"ok": False, "error": err or out}


def bw_login_password(email, password, method=None, code=None):
    cmd = ["bw", "login", email, password, "--raw"]
    if method is not None and code:
        cmd = ["bw", "login", email, password,
               "--method", str(method), "--code", code, "--raw"]
    return _login_result(subprocess.run(cmd, capture_output=True, text=True))


def bw_login_apikey(client_id, client_secret):
    env = dict(os.environ, BW_CLIENTID=client_id, BW_CLIENTSECRET=client_secret)
    r = subprocess.run(["bw", "login", "--apikey"],
                       capture_output=True, text=True, env=env)
    if r.returncode == 0:
        return {"ok": True}
    return {"ok": False, "error": (r.stderr.strip() or r.stdout.strip())}


def bw_logout():
    subprocess.run(["bw", "logout"], capture_output=True, text=True)


def sign_in():
    """Guide the user through `bw login` with native dialogs. Returns True if
    the account is signed in afterwards (the vault may still be locked)."""
    if bw_authenticated():
        return True
    how = choose_list(["Email + master password", "API key (skips 2FA)"],
                      "Sign in to Bitwarden:")
    if not how:
        return False
    where = alert("Which Bitwarden server?",
                  buttons=("Cancel", "Self-hosted", "bitwarden.com"))
    if not where or where == "Cancel":
        return False
    if where == "Self-hosted":
        url = ask_text("Server URL:", "https://")
        if not url:
            return False
        bw_set_server(url)
    else:
        bw_set_server("https://bitwarden.com")

    if how.startswith("API key"):
        cid = ask_text("Client ID (Bitwarden → Settings → Security "
                       "→ Keys → API key):")
        if not cid:
            return False
        secret = ask_secret("Client Secret:")
        if not secret:
            return False
        res = bw_login_apikey(cid, secret)
        if not res["ok"]:
            alert("Login failed:\n\n%s" % res.get("error", ""), icon="stop")
            return False
        return True

    email = ask_text("Bitwarden email:")
    if not email:
        return False
    pw = ask_secret("Master password:")
    if not pw:
        return False
    res = bw_login_password(email, pw)
    if res.get("need2fa"):
        m = choose_list(["Authenticator app (TOTP)", "Email", "YubiKey"],
                        "Two-step login method:")
        method = {"Authenticator app (TOTP)": 0, "Email": 1,
                  "YubiKey": 3}.get(m)
        if method is None:
            return False
        code = ask_text("Enter your two-step login code:")
        if not code:
            return False
        res = bw_login_password(email, pw, method=method, code=code)
    if not res.get("ok"):
        alert("Login failed:\n\n%s" % res.get("error", ""), icon="stop")
        return False
    if alert("Save your master password to the macOS Keychain so you won't be "
             "asked to unlock each time?",
             buttons=("Not now", "Save")) == "Save":
        kc_set(pw)
    return True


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
