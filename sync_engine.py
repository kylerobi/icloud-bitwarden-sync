#!/usr/bin/env python3
"""
icloud <-> Bitwarden merge engine (login items only).

Run with:  python3 -I sync_engine.py ...

What it does, per run:
  * Reads an Apple Passwords export CSV (you export it manually).
  * Reads your current Bitwarden logins via the `bw` CLI.
  * Compares both against a local BASELINE (the state at the last successful
    sync) so it can tell *what changed on which side* — a real 3-way merge.

Reconciliation rules (deliberately conservative):
  * New in Apple only            -> create in Bitwarden.
  * New in Bitwarden only         -> written to apple-import.csv (you import it).
  * Changed on exactly one side   -> propagate that change to the other side.
  * Changed on BOTH sides         -> CONFLICT: nothing touched, written to report.
  * Disappeared from one side      -> possible delete: REPORTED ONLY, never deleted.

Safety:
  * Default is DRY-RUN. Nothing is written to Bitwarden and the baseline is not
    updated unless you pass --apply.
  * Plaintext passwords are NEVER written to the baseline or the report; only
    salted SHA-256 hashes are stored, to detect change.
  * apple-import.csv necessarily contains plaintext (that is what import needs);
    it is written 0600. Delete it after importing.

No third-party dependencies. Requires the `bw` CLI on PATH and a valid
BW_SESSION in the environment (the wrapper handles unlock).
"""

import argparse
import base64
import csv
import hashlib
import json
import os
import secrets
import subprocess
import sys
from urllib.parse import urlparse

APPLE_COLUMNS = ["Title", "URL", "Username", "Password", "Notes", "OTPAuth"]


class SyncError(Exception):
    """A handled, user-facing failure (bad input, bw error, etc.)."""


# ----------------------------- helpers ---------------------------------------

def die(msg):
    # Raised so the app can run the engine in-process and show the message;
    # main() turns it back into a stderr line + exit code for CLI use.
    raise SyncError(msg)


def norm_domain(url):
    """Best-effort registrable-ish host: lowercase hostname, strip leading www."""
    if not url:
        return ""
    u = url.strip()
    if "//" not in u:
        u = "//" + u
    try:
        host = (urlparse(u).hostname or "").lower()
    except ValueError:
        host = ""
    if host.startswith("www."):
        host = host[4:]
    return host


def identity_key(domain, username, title):
    """Stable identity for matching an entry across the two managers."""
    d = domain.strip().lower()
    u = (username or "").strip().lower()
    if d or u:
        return "D\x00" + d + "\x00" + u
    # Fall back to title when there is no domain or username to go on.
    return "T\x00" + (title or "").strip().lower()


def load_salt(state_dir):
    os.makedirs(state_dir, mode=0o700, exist_ok=True)
    path = os.path.join(state_dir, "salt")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    salt = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(salt)
    return salt


def pw_hash(salt, password):
    if password is None:
        password = ""
    return hashlib.sha256((salt + "\x00" + password).encode("utf-8")).hexdigest()


# ----------------------------- loaders ---------------------------------------

def load_apple(path):
    with open(path, "r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            die("Apple CSV appears empty.")
        # Map headers case-insensitively so column order/case don't matter.
        lower = {name.lower(): name for name in reader.fieldnames}
        need = {}
        for col in APPLE_COLUMNS:
            if col.lower() in lower:
                need[col] = lower[col.lower()]
        for required in ("Username", "Password"):
            if required not in need:
                die("Apple CSV missing a '%s' column; got %s"
                    % (required, reader.fieldnames))
        entries, ambiguous = {}, set()
        for row in reader:
            title = (row.get(need.get("Title", ""), "") or "").strip()
            url = (row.get(need.get("URL", ""), "") or "").strip()
            username = (row.get(need["Username"], "") or "").strip()
            password = row.get(need["Password"], "") or ""
            notes = (row.get(need.get("Notes", ""), "") or "").strip()
            totp = (row.get(need.get("OTPAuth", ""), "") or "").strip()
            key = identity_key(norm_domain(url), username, title)
            if key in entries:
                ambiguous.add(key)
            entries[key] = {
                "title": title, "url": url, "username": username,
                "password": password, "notes": notes, "totp": totp,
            }
        for key in ambiguous:
            entries.pop(key, None)
        return entries, ambiguous


def bw(args, session, stdin=None):
    cmd = ["bw"] + args + ["--session", session, "--nointeraction"]
    res = subprocess.run(cmd, input=stdin, capture_output=True, text=True,
                         encoding="utf-8")
    if res.returncode != 0:
        die("bw %s failed: %s" % (" ".join(args), res.stderr.strip()))
    return res.stdout


def load_bw(session):
    raw = json.loads(bw(["list", "items"], session))
    entries, ambiguous, by_key_id = {}, set(), {}
    for item in raw:
        if item.get("type") != 1:  # 1 == login
            continue
        login = item.get("login") or {}
        uris = login.get("uris") or []
        first_uri = uris[0]["uri"] if uris and uris[0].get("uri") else ""
        username = (login.get("username") or "").strip()
        title = (item.get("name") or "").strip()
        key = identity_key(norm_domain(first_uri), username, title)
        if key in entries:
            ambiguous.add(key)
        entries[key] = {
            "id": item.get("id"),
            "title": title, "url": first_uri, "username": username,
            "password": login.get("password") or "",
            "notes": item.get("notes") or "",
            "totp": login.get("totp") or "",
            "_item": item,
        }
        by_key_id[key] = item.get("id")
    for key in ambiguous:
        entries.pop(key, None)
    return entries, ambiguous


def load_baseline(path):
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save_baseline(path, baseline):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(baseline, fh, indent=2, sort_keys=True)


# ----------------------------- bitwarden writes ------------------------------

def bw_encode(obj, session):
    return bw(["encode"], session, stdin=json.dumps(obj)).strip()


def bw_create_login(entry, session):
    item = {
        "organizationId": None, "folderId": None, "type": 1,
        "name": entry["title"] or norm_domain(entry["url"]) or entry["username"] or "Untitled",
        "notes": entry["notes"] or None, "favorite": False,
        "login": {
            "username": entry["username"] or None,
            "password": entry["password"] or None,
            "uris": [{"match": None, "uri": entry["url"]}] if entry["url"] else [],
            "totp": entry["totp"] or None,
        },
    }
    bw(["create", "item", bw_encode(item, session)], session)


def bw_update_password(bw_entry, new_password, session):
    item = bw_entry["_item"]
    item.setdefault("login", {})["password"] = new_password or None
    bw(["edit", "item", bw_entry["id"], bw_encode(item, session)], session)


# ----------------------------- merge -----------------------------------------

def reconcile(apple, bwd, baseline, salt):
    """Return (actions, report). actions is a list of callables-descriptions."""
    plan = {
        "create_in_bw": [],      # apple-only -> bw
        "update_bw_pw": [],      # (bw_entry, new_pw, label)
        "to_apple_csv": [],      # bw entries the Apple side should import
        "conflicts": [],         # changed both sides
        "deletions": [],         # vanished from one side
        "noop": 0,
    }
    keys = set(apple) | set(bwd) | set(baseline)
    for key in sorted(keys):
        a = apple.get(key)
        b = bwd.get(key)
        base = baseline.get(key)
        a_h = pw_hash(salt, a["password"]) if a else None
        b_h = pw_hash(salt, b["password"]) if b else None
        base_h = base["pw_hash"] if base else None
        label = (a or b or {}).get("title") or key.split("\x00")[1] or key

        if a and b:
            if a_h == b_h:
                plan["noop"] += 1
                continue
            a_changed = base is None or a_h != base_h
            b_changed = base is None or b_h != base_h
            if a_changed and b_changed:
                plan["conflicts"].append(label)          # both moved -> hands off
            elif a_changed:
                plan["update_bw_pw"].append((b, a["password"], label))
            elif b_changed:
                plan["to_apple_csv"].append(b)           # push BW change to Apple
            else:
                plan["noop"] += 1
        elif a and not b:
            if base is None:
                plan["create_in_bw"].append(a)           # genuinely new in Apple
            else:
                plan["deletions"].append(("bitwarden", label))  # removed in BW
        elif b and not a:
            if base is None:
                plan["to_apple_csv"].append(b)           # genuinely new in BW
            else:
                plan["deletions"].append(("apple", label))      # removed in Apple
        # both absent -> stale baseline entry; dropped when baseline is rewritten
    return plan


def new_baseline(apple, bwd, salt):
    """Baseline = entries present on BOTH sides and agreeing (the synced truth)."""
    out = {}
    for key in set(apple) & set(bwd):
        a, b = apple[key], bwd[key]
        if pw_hash(salt, a["password"]) == pw_hash(salt, b["password"]):
            out[key] = {
                "pw_hash": pw_hash(salt, a["password"]),
                "username": a["username"], "title": a["title"],
                "domain": norm_domain(a["url"]),
            }
    return out


def write_apple_import(path, bw_entries):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(APPLE_COLUMNS)
        for e in bw_entries:
            w.writerow([e["title"], e["url"], e["username"],
                        e["password"], e["notes"], e["totp"]])


def write_report(path, plan, apple_amb, bw_amb, applied):
    lines = []
    lines.append("iCloud <-> Bitwarden sync report")
    lines.append("mode: %s" % ("APPLIED" if applied else "DRY RUN (no changes made)"))
    lines.append("")
    lines.append("unchanged (in sync): %d" % plan["noop"])
    lines.append("created in Bitwarden (new in Apple): %d" % len(plan["create_in_bw"]))
    lines.append("password updated in Bitwarden (changed in Apple): %d" % len(plan["update_bw_pw"]))
    lines.append("queued for Apple import (new/changed in Bitwarden): %d" % len(plan["to_apple_csv"]))
    lines.append("")
    if plan["conflicts"]:
        lines.append("CONFLICTS — changed on both sides, left untouched. Resolve by hand:")
        for c in plan["conflicts"]:
            lines.append("  - " + c)
        lines.append("")
    if plan["deletions"]:
        lines.append("POSSIBLE DELETIONS — present last sync, now gone from one side.")
        lines.append("Nothing was deleted. Remove on the other side yourself if intended:")
        for side, label in plan["deletions"]:
            lines.append("  - missing from %s: %s" % (side, label))
        lines.append("")
    if apple_amb or bw_amb:
        lines.append("SKIPPED — multiple entries share one identity (same site+username).")
        lines.append("These were ignored to avoid mismatching. Tidy duplicates, then re-run:")
        for k in sorted(apple_amb):
            lines.append("  - apple: " + k.replace("\x00", " | "))
        for k in sorted(bw_amb):
            lines.append("  - bitwarden: " + k.replace("\x00", " | "))
        lines.append("")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ----------------------------- main ------------------------------------------

def run(apple_csv, out_dir, session,
        state_dir=os.path.expanduser("~/.config/icloud-bw-sync"), apply=False):
    """Run one sync and return a summary string (no secrets). Writes the report
    and apple-import.csv into out_dir. Raises SyncError on a handled failure.
    Called by main() (CLI) and in-process by the menu-bar app."""
    if not session:
        die("BW_SESSION is not set (the wrapper should unlock the vault first).")
    if not os.path.exists(apple_csv):
        die("Apple CSV not found: " + apple_csv)

    os.makedirs(out_dir, mode=0o700, exist_ok=True)
    salt = load_salt(state_dir)
    baseline_path = os.path.join(state_dir, "baseline.json")

    apple, apple_amb = load_apple(apple_csv)
    bwd, bw_amb = load_bw(session)
    baseline = load_baseline(baseline_path)

    plan = reconcile(apple, bwd, baseline, salt)

    # Bitwarden->Apple leg: always write the import file (it is just a file you
    # choose whether to import); plaintext, 0600.
    import_path = os.path.join(out_dir, "apple-import.csv")
    if plan["to_apple_csv"]:
        write_apple_import(import_path, plan["to_apple_csv"])
    elif os.path.exists(import_path):
        os.remove(import_path)

    if apply:
        for e in plan["create_in_bw"]:
            bw_create_login(e, session)
        for b, new_pw, _label in plan["update_bw_pw"]:
            bw_update_password(b, new_pw, session)
        # Recompute both sides' "agreed" truth for the baseline. Apple side we
        # already know; Bitwarden creations/edits now match Apple, so the
        # agreed set is computed from Apple + the (now updated) view.
        for b, new_pw, _ in plan["update_bw_pw"]:
            b["password"] = new_pw
        for e in plan["create_in_bw"]:
            bwd[identity_key(norm_domain(e["url"]), e["username"], e["title"])] = {
                "title": e["title"], "url": e["url"], "username": e["username"],
                "password": e["password"], "notes": e["notes"], "totp": e["totp"],
            }
        save_baseline(baseline_path, new_baseline(apple, bwd, salt))

    report_path = os.path.join(out_dir, "sync-report.txt")
    write_report(report_path, plan, apple_amb, bw_amb, apply)

    # Summary (no secrets).
    out = [
        "done (%s). created=%d updated=%d to-apple=%d conflicts=%d "
        "deletions=%d skipped=%d"
        % ("applied" if apply else "dry-run",
           len(plan["create_in_bw"]), len(plan["update_bw_pw"]),
           len(plan["to_apple_csv"]), len(plan["conflicts"]),
           len(plan["deletions"]), len(apple_amb) + len(bw_amb)),
        "report: %s" % report_path,
    ]
    if plan["to_apple_csv"]:
        out.append("to import into Apple Passwords: %s" % import_path)
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apple-csv", required=True)
    ap.add_argument("--state-dir", default=os.path.expanduser("~/.config/icloud-bw-sync"))
    ap.add_argument("--out-dir", required=True,
                    help="where apple-import.csv and sync-report.txt are written")
    ap.add_argument("--apply", action="store_true",
                    help="actually write to Bitwarden and update the baseline")
    args = ap.parse_args()
    try:
        summary = run(args.apple_csv, args.out_dir, os.environ.get("BW_SESSION"),
                      state_dir=args.state_dir, apply=args.apply)
    except SyncError as e:
        sys.stderr.write("error: " + str(e) + "\n")
        sys.exit(2)
    sys.stdout.write(summary)


if __name__ == "__main__":
    main()
