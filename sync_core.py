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
import time
import types

# Resources dir. When frozen by py2app the Python modules live inside a zip, so
# __file__ isn't the bundle's Resources folder — py2app exports RESOURCEPATH for
# exactly this. Fall back to this file's dir when running loose from source.
RES = os.environ.get("RESOURCEPATH") or os.path.dirname(os.path.abspath(__file__))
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
                       capture_output=True, text=True, encoding="utf-8")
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

# `bw` can block indefinitely when the server (especially a self-hosted
# Vaultwarden) is slow, unreachable, or the URL is wrong. Always cap it, and
# never let it read from the controlling terminal — there is none when the app
# is launched from Finder, so a stray prompt would hang forever. These limits
# keep the menu-bar app from freezing.
BW_NET_TIMEOUT = 45   # login / sync: may contact the server
BW_FAST_TIMEOUT = 20  # status / config / unlock / logout: local or quick


def _bw(args, timeout, env=None, label="Bitwarden"):
    """Run `bw <args>` with a hard timeout and no terminal stdin. On timeout
    the process is killed and a CompletedProcess-like object with returncode
    124 and an explanatory stderr is returned, so callers never block."""
    try:
        return subprocess.run(
            ["bw", *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=timeout,
            env=env if env is not None else os.environ)
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        return types.SimpleNamespace(
            returncode=124, stdout=out,
            stderr="%s timed out after %ss. Check that the server URL is "
                   "correct and reachable from this Mac." % (label, timeout))


# Connectivity hiccups worth retrying — e.g. when the Mac is switching between
# Wi-Fi and a wired adapter and briefly has no route to the server.
_TRANSIENT_NET = (
    "ehostunreach", "enetunreach", "econnreset", "econnrefused", "etimedout",
    "epipe", "socket hang up", "network is", "no route", "getaddrinfo",
    "enotfound", "eai_again", "unable to fetch serverconfig", "fetcherror",
    "timed out",
)
# Auth/credential problems — never retry these (risk of account lockout) and
# never mistake them for a network blip.
_AUTH_FAIL = (
    "username or password", "invalid", "incorrect", "two-step", "two step",
    "verification code", "credential", "api key", "unauthorized", "locked out",
)


def _is_transient_net(text):
    t = (text or "").lower()
    if any(k in t for k in _AUTH_FAIL):
        return False
    return any(k in t for k in _TRANSIENT_NET)


def _bw_retry(args, timeout, env=None, label="Bitwarden", tries=3, backoff=2.0):
    """Like _bw, but retry on a transient network error (not on auth errors)
    so a momentary loss of route — common while networks are reshuffling —
    doesn't fail the whole operation."""
    r = None
    for i in range(tries):
        r = _bw(args, timeout, env=env, label=label)
        if r.returncode == 0:
            return r
        combined = (getattr(r, "stderr", "") or "") + " " + \
            (getattr(r, "stdout", "") or "")
        if not _is_transient_net(combined) or i == tries - 1:
            return r
        time.sleep(backoff)
    return r


def have_bw():
    return shutil.which("bw") is not None


def kc_get():
    r = subprocess.run(
        ["security", "find-generic-password", "-w", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT], capture_output=True, text=True, encoding="utf-8")
    return r.stdout.strip() if r.returncode == 0 else ""


def kc_set(pw):
    subprocess.run(
        ["security", "add-generic-password", "-U", "-s", KC_SERVICE,
         "-a", KC_ACCOUNT, "-w", pw], capture_output=True, text=True,
        encoding="utf-8")


def _unlock(master):
    env = dict(os.environ, BW_MASTER=master)
    r = _bw(["unlock", "--passwordenv", "BW_MASTER", "--raw"],
            BW_FAST_TIMEOUT, env=env, label="Unlock")
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip(), ""
    return None, (r.stderr.strip() or r.stdout.strip())


def bw_status():
    r = _bw(["status"], BW_FAST_TIMEOUT, label="Status")
    try:
        return json.loads(r.stdout)
    except (ValueError, TypeError):
        return {"status": "unknown"}


def bw_authenticated():
    return bw_status().get("status") in ("locked", "unlocked")


def bw_set_server(url):
    return _bw(["config", "server", url], BW_FAST_TIMEOUT, label="Set server")


def server_reachable(url, timeout=6, tries=3, backoff=2.0):
    """Quick connection probe for a self-hosted (Vaultwarden) server so an
    unreachable or mistyped URL fails fast instead of making the sign-in hang.
    Retries a few times, because a Mac switching between Wi-Fi and a wired
    adapter can briefly have no route and then settle. Returns (True, "") if
    the host answers at all (any HTTP status counts, and a TLS error still
    means the host is up), or (False, reason) if we still can't connect, the
    name won't resolve, or it keeps timing out."""
    import urllib.request
    import urllib.error
    import ssl
    probe = url.rstrip("/") + "/alive"
    req = urllib.request.Request(probe, method="GET",
                                 headers={"User-Agent": "icloud-bw-sync"})
    reason = ""
    for i in range(tries):
        try:
            urllib.request.urlopen(req, timeout=timeout)
            return True, ""
        except urllib.error.HTTPError:
            return True, ""      # host answered (e.g. 404) — it's up
        except ssl.SSLError:
            return True, ""      # TLS issue, but the host is reachable
        except urllib.error.URLError as e:
            reason = str(getattr(e, "reason", e))
        except Exception as e:   # malformed URL, etc.
            reason = str(e)
        if i < tries - 1:
            time.sleep(backoff)
    return False, reason


def _login_result(r):
    out, err = r.stdout.strip(), r.stderr.strip()
    if r.returncode == 0:
        return {"ok": True, "session": out}
    low = (out + " " + err).lower()
    if "two-step" in low or "two step" in low or "--code" in low:
        return {"ok": False, "need2fa": True, "error": err or out}
    return {"ok": False, "error": err or out}


def bw_login_password(email, password, method=None, code=None):
    cmd = ["login", email, password, "--raw"]
    if method is not None and code:
        cmd = ["login", email, password,
               "--method", str(method), "--code", code, "--raw"]
    # Don't auto-retry once a 2FA code is in play — it can expire between tries
    # and a stale code looks like an auth failure.
    runner = _bw if (method is not None and code) else _bw_retry
    return _login_result(runner(cmd, BW_NET_TIMEOUT, label="Login"))


def bw_login_apikey(client_id, client_secret):
    env = dict(os.environ, BW_CLIENTID=client_id, BW_CLIENTSECRET=client_secret)
    r = _bw_retry(["login", "--apikey"], BW_NET_TIMEOUT, env=env, label="Login")
    if r.returncode == 0:
        return {"ok": True}
    return {"ok": False, "error": (r.stderr.strip() or r.stdout.strip())}


def bw_logout():
    _bw(["logout"], BW_FAST_TIMEOUT, label="Logout")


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
        url = ask_text("Server URL (e.g. https://vault.example.com):",
                       "https://")
        if not url or url.strip() in ("https://", "http://"):
            return False
        url = url.strip()
        ok, reason = server_reachable(url)
        if not ok:
            retry = alert(
                "Can't reach that server:\n\n%s\n\nCheck the URL and that this "
                "Mac can connect to it (VPN, Tailscale, local network)." % reason,
                buttons=("Cancel", "Try anyway"), icon="caution")
            if retry != "Try anyway":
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
    s = _bw_retry(["sync"], BW_NET_TIMEOUT, env=env, label="Vault sync")
    if s.returncode != 0 and _is_transient_net(
            (getattr(s, "stderr", "") or "") + (getattr(s, "stdout", "") or "")):
        return {"ok": False, "error": s.stderr or s.stdout}
    # Run the merge engine in-process: self-contained, so the app needs no
    # external Python interpreter (works inside the py2app bundle). The engine
    # calls the bundled `bw` for reads/writes and passes the session explicitly.
    import sync_engine
    try:
        summary = sync_engine.run(csv_path, OUT_DIR, session,
                                  state_dir=STATE_DIR, apply=apply)
    except sync_engine.SyncError as e:
        _bw(["lock"], BW_FAST_TIMEOUT, label="Lock")
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001 - surface anything unexpected to the UI
        _bw(["lock"], BW_FAST_TIMEOUT, label="Lock")
        return {"ok": False, "error": "Sync engine error: %s" % e}
    _bw(["lock"], BW_FAST_TIMEOUT, label="Lock")
    secure_delete(csv_path)
    return {"ok": True, "summary": summary.strip()}
