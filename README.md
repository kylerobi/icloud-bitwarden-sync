# iCloud-Bitwarden Sync (macOS)

<img src="icon/icon_1024.png" alt="App icon" width="120" align="right">

Keep **Apple Passwords** and **Bitwarden** in sync on macOS — as a small
double-clickable app, or headless on a folder watch. No dependencies beyond
Python 3 and the Bitwarden CLI.

## Download

Grab the prebuilt app from the
[**latest release**](https://github.com/kylerobi/icloud-bitwarden-sync/releases/latest)
— the Bitwarden CLI and Python runtime are baked in, and it runs **natively
(no Rosetta)**:

1. Download and unzip `iCloud-Bitwarden-Sync-macOS.zip`, move
   `iCloud-Bitwarden Sync.app` to `/Applications`.
2. It's unsigned, so clear the download quarantine once (or right-click → **Open**):
   ```sh
   xattr -dr com.apple.quarantine "/Applications/iCloud-Bitwarden Sync.app"
   ```
3. Launch it — a lock icon appears in the menu bar. Sign in and sync from there.

> The prebuilt download bundles the **Apple Silicon (arm64)** CLI. On an Intel
> Mac, [build from source](#option-a--the-menu-bar-app) instead — the installer
> fetches the native binary for your CPU.

## Screenshots

Everything happens in small native macOS dialogs from the menu-bar app — sign in,
pick your server, unlock, and review the result:

| | |
|---|---|
| ![Sign-in method](docs/screenshots/01-signin.png) | ![Choose server](docs/screenshots/02-server.png) |
| ![Master password](docs/screenshots/03-password.png) | ![Dry-run summary](docs/screenshots/04-summary.png) |

## What's automatic, and what isn't

Apple provides no API to read or write iCloud passwords in the background — by
design. So two steps stay manual and authenticated, and everything else is
automatic:

| Direction | How it works |
|-----------|--------------|
| **Apple → Bitwarden** | Automatic. New and changed logins from your export are written into Bitwarden. |
| **Bitwarden → Apple** | Prepared, not automatic. The tool writes `apple-import.csv`; you do a one-click **Passwords → File → Import** (with your auth). |
| **The export** | Manual: **Passwords → File → Export All Passwords…**. The app lets you pick that file; the headless mode watches a folder for it. |

## Safety by design

- **Dry run first.** Nothing is written to Bitwarden until you choose to apply.
- **Never deletes. Never overwrites a conflict.** A login changed on both sides
  since the last sync is reported, not guessed — you resolve it.
- **3-way merge.** A local baseline (salted password **hashes** only, never
  plaintext) lets each run tell what actually changed on which side.
- **Plaintext is minimized.** The export is securely wiped after each run; the
  only plaintext file produced is `apple-import.csv`, written `0600` — delete it
  after importing.
- Your Bitwarden master password lives in the **macOS Keychain**, nowhere else.

## Requirements

- macOS 13+ with the **Passwords** app.
- **Internet access** the first time you build (the installer downloads the
  Bitwarden CLI, `rumps`, and py2app, and bundles them into the app).
- A **python.org framework build of Python 3** to *build* the app (py2app
  requires a framework build). Grab one from
  <https://www.python.org/downloads/macos/> if you don't have it. The built app
  embeds its own Python, so running it needs no Python installed at all.

The Bitwarden CLI is **bundled into the app** by the installer — nothing to
install separately, and you sign in from the app, never the Terminal.

## Option A — the menu-bar app

A lock icon lives in the macOS menu bar; click it to sync.

**Install by double-clicking `Install.command`** in Finder — no Terminal typing.
(If you downloaded this as a ZIP rather than cloning, macOS may strip the
executable bit; then run `chmod +x Install.command` once, or just run
`./build-app.sh`.)

The installer (py2app) builds `~/Applications/iCloud-Bitwarden Sync.app` as a
**self-contained bundle**: its own Python, [`rumps`](https://github.com/jaredks/rumps)
for the menu-bar item, **and the native Bitwarden CLI** — so there's nothing
else to install and no dependency on the system or Xcode Python. It runs as a
menu-bar-only agent (no Dock icon) and shows as "iCloud-Bitwarden Sync" (with
its icon) in Activity Monitor. Being self-contained, it's also safe to move.

> The installer picks the Bitwarden CLI build matching your Mac's CPU (Apple
> Silicon or Intel), so it runs **natively — no Rosetta required**.

Click the menu-bar icon → choose an action:

1. **Dry run (preview)** or **Sync now (apply)**.
2. Pick your export CSV.
3. Enter your Bitwarden master password (offers to save it to the Keychain so
   you're not asked again).
4. A summary appears, with buttons to open the report or reveal the import file.

**Signing in — from the app, no Terminal.** The first time you sync (or via the
menu's **Sign in to Bitwarden**), the app guides you through `bw login` under
the hood: pick **bitwarden.com** or self-hosted, then sign in with **email +
master password** (it prompts for a 2FA code if your account needs one) or with
an **API key** (which skips 2FA). The menu also has **Account status** and
**Sign out**. The only Terminal step is the one-time `brew install
bitwarden-cli` above.

Start with a **Dry run** and read the report before your first real sync.

> No-dependency fallback: `python3 app_main.py` runs the same flow as a one-shot
> (no menu bar, no `rumps`), straight from Terminal.

## Option B — headless, auto on export

For hands-off running: a `launchd` agent fires the sync whenever an export CSV
lands in a watched folder.

1. Store your master password in the Keychain:
   ```sh
   security add-generic-password -s bw-master -a "$USER" -w
   ```
2. Edit the CONFIG block in `sync.sh` (paths; set `APPLY=1` only after a good
   dry run).
3. Edit `com.user.icloud-bw-sync.plist` — replace `USERNAME` with `echo $USER` —
   and install it:
   ```sh
   cp com.user.icloud-bw-sync.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.user.icloud-bw-sync.plist
   ```

Drop an export into the watched folder and the sync runs on its own. Import
`apple-import.csv` into Passwords afterward if it appears.

## Files

| File | Purpose |
|------|---------|
| `sync_engine.py` | The merge engine (parse, 3-way reconcile, write). |
| `sync_core.py` | Shared helpers: dialogs, Keychain, unlock, run. |
| `menubar_app.py` | The menu-bar (status bar) app. |
| `app_main.py` | No-dependency one-shot variant (same flow, no menu bar). |
| `Install.command` | Double-click installer (runs `build-app.sh`). |
| `build-app.sh` | Builds the self-contained `.app` with py2app (bundles Python, `rumps`, native `bw`). |
| `setup.py` | py2app build config (bundle metadata, icon, resources). |
| `sync.sh` | Headless wrapper: unlock, run, wipe export. |
| `com.user.icloud-bw-sync.plist` | `launchd` agent for auto-on-export. |

## Limits

- Matching is by site domain + username (falling back to title). Entries that
  can't be told apart (same site+username twice) are skipped and reported
  rather than risk a wrong match — tidy duplicates and re-run.
- Automatic change-propagation covers **passwords**. New entries carry notes and
  TOTP across; edited notes/TOTP don't propagate on their own yet.

## Contributing

Contributions are welcome. This repository is the single upstream for the
project — please send improvements here as **pull requests** against `main`
rather than publishing modified copies elsewhere, so fixes and features land in
one place for everyone. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

**MIT** — you're free to use, modify, and distribute it. See [LICENSE](LICENSE).
