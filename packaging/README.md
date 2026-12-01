# Local edition and desktop launcher (packaging)

Purpose: let someone who cannot reach the lab server (mpfi-linux1:8700) run the same app on their own computer.
Status 2026-12-01: provisional. Two ways to get it, same program and same install scripts:
1. **GitHub download (main channel, PI's decision 2026-12-01)**: download the repo, double-click `install_mac.command` /
   `install_windows.bat`; student instructions in `../INSTALL.md`. No Claude needed.
2. **Claude desktop launcher** (`launcher.html`, Mac only): PI's own trial copy; optional layer.
The Windows scripts have never run on Windows. The Mac double-click file has never run on a Mac.

## Pieces

| file | what it does |
|---|---|
| `../launch.py` | starts the app on `127.0.0.1` only (first free port from 8710), prints `CANOPY_URL=...` when it answers |
| `../requirements.txt` | the direct packages, pinned to the lab server's versions (Python 3.11) |
| `../requirements.lock.txt` | `pip freeze` of the lab server's env, used as a constraints file (`-c`) |
| `install_unix.sh` | Mac / Linux: installs or updates into `BASE` (default `~/CanopyApp`): uv → Python 3.11 venv → packages → program → import check → `installed.json`. The source folder is copied and left alone (only `BASE/app.new`, the launcher's unpacked bundle, is moved). Writes `BASE/Start Canopy.command` |
| `install_windows.ps1` | Windows: the same five steps in PowerShell (5.1 or newer). uv comes from the GitHub release zip. `BASE` is `%USERPROFILE%\CanopyApp`, or `C:\CanopyApp` when the profile path has non-ASCII characters. Writes `BASE\Start Canopy.bat`. Saved as UTF-8 with BOM + CRLF |
| `record_install.py` | step 5 of both scripts: imports the whole server in the new environment, writes `installed.json` |
| `../install_mac.command`, `../install_windows.bat` | what a student double-clicks; they call the two scripts above. The `.bat` is ASCII + CRLF |
| `../INSTALL.md` | student instructions (Traditional Chinese): download, install, start, update, remove, self-check |
| `../.gitattributes` | keeps LF on `.sh` / `.command` / `.py` and stores `.bat` / `.ps1` byte for byte |
| `launcher.html` | the artifact page. Installed with Claude's "Install as app" it becomes the installer + launcher (uses the `desktop` capability with `full-access`) |
| `build_bundle.py` | packs the program (no data) into `bundle.json` + `version.json` + `index.html` in the publish folder |

Layout on the user's computer: `~/CanopyApp/{app, data, venv, tools, logs, installed.json, Start Canopy.command|.bat}`. An update replaces `app` only; `data` is never touched. Removing the app = deleting `~/CanopyApp`.

## Release a new version

GitHub (main channel): build the front end if it changed (`frontend/dist` is committed, so students need no Node), run the
tests, commit, push. Students download the ZIP again and run the install file again (`INSTALL.md` section 4).

Claude desktop launcher (optional):

```bash
cd /home/claude/data/canopy_app_20261121
(cd frontend && npm run build)                                   # if the front end changed
/home/claude/.conda/envs/plantcv/bin/python packaging/build_bundle.py
# then publish /home/claude/data/Claude_code/canopy_launcher/index.html with the Artifact tool
#   files: bundle.json, version.json   capabilities: {desktop: {}}   url: the existing artifact (keep the same link)
```
Installed apps compare `version.json` (sha256 of the bundle) with their `installed.json` and offer 更新.
Each newly published version makes the desktop app ask for "full access" again (platform rule).

## Install by hand (no Claude app)

```bash
mkdir -p ~/CanopyApp/app.new && tar -xzf canopy_app.tgz -C ~/CanopyApp/app.new
sh ~/CanopyApp/app.new/packaging/install_unix.sh
~/CanopyApp/venv/bin/python ~/CanopyApp/app/launch.py --data ~/CanopyApp/data --open
```

## What was tested (2026-12-01, on mpfi-linux1, Linux x86_64)

- Public repository contents (2026-12-01, PI's decisions): no screenshots (`docs/`), no work log (`DEVLOG.md`, the former
  `README.md`), no host addresses (`LAB_ACCESS.md`), and without the two fixtures that are crops of a published figure.
  A copy of exactly the public files runs `39 passed, 2 skipped`; the lab server folder (all fixtures) runs 41 passed.
  (The numbers below, 40 passed, are from before one test was split in two.)

- Simulated GitHub download (exactly the files git would hold: 116 files, 17 MB) → `install_unix.sh` into an empty folder
  (uv 0.13.10 from PyPI via `CANOPY_UV`, host Python 3.11.18 via `CANOPY_PYTHON`): all 5 steps, `pins: full`, same package
  versions as the server; the download folder is left intact; `Start Canopy.command` written (syntax checked, not run).
- In that fresh environment: `pytest backend/tests` 40 passed; `launch.py` listens on 127.0.0.1 only, UI 200, database
  source "not available".
- Update through an unpacked bundle in `BASE/app.new` (what the desktop launcher does): moved into place, no leftovers,
  "packages already match". Update from a download again: `data/` untouched, no leftovers.
- `install_windows.ps1`: parsed with PowerShell 7.6.10 on Linux (`/home/claude/.conda/envs/pwsh`, conda-forge): 0 parse
  errors, no 7-only operators, only cmdlets that exist in 5.1. **Parsed only, never executed.**
- `install_mac.command`: `dash -n` only.

## What was tested (2026-11-27, on mpfi-linux1, Linux x86_64)

- Fresh install of the bundle into an empty folder with `install_unix.sh` run by `dash` (uv 0.13.10 from PyPI, host Python 3.11.18 via `CANOPY_PYTHON`): all 5 steps, full lock installed (`pins: full`).
- In that fresh environment: `launch.py` answers on 127.0.0.1:8710 only, UI 200, database source reads "not available"; `pytest backend/tests` 40 passed.
- Update path: a rebuilt bundle run through the same script swaps `app`, keeps the venv ("packages already match"), rewrites `installed.json`.
- `launcher.html`: script syntax (node --check); rendered in headless Chrome outside the app window (light, dark, 400 px wide; no console errors, no sideways scroll).

## Not tested

- Anything on macOS: the uv download line (`curl … astral.sh/uv/install.sh`), uv's own Python 3.11 download, macOS wheels for the pinned packages (the script falls back to the direct pins if the full lock cannot be installed and records `pins: direct`), Intel Macs.
- The launcher inside the installed app window (permission dialog, file writes, starting/stopping the process, opening the browser): it needs Claude for Mac. A simulated run of the `desktop` API on the server was blocked by the session's safety classifier and was not worked around.
- Windows, all of it: `install_windows.bat` / `.ps1` (uv zip download, uv's Python download, Windows wheels for the pins,
  the copy and rename steps, `Start Canopy.bat`), SmartScreen behaviour on the downloaded `.bat`, a non-ASCII user name
  (the script then installs to `C:\CanopyApp`), Windows on ARM. The desktop launcher still has no Windows branch.
- `install_mac.command` by double-click on a real Mac (Gatekeeper may block a downloaded `.command`; `INSTALL.md` gives the
  Terminal way, `sh <file>`, as the main route), and whether GitHub's ZIP keeps its executable bit.
- The backend on Windows beyond what the scripts guard against: it was written and tested on Linux only. Known Windows
  hazards handled so far: text files default to the system code page (→ `launch.py` restarts itself with `-X utf8`),
  `cv2.imread` / `cv2.imwrite` fail under non-ASCII paths (→ ASCII-only install location).

## Limits of "Install as app" that matter here

- Online and signed in to Claude to open the app; Mac and Windows only; beta (announced 2026-11-24).
- "Full access" can be allowed only on an artifact of the person's own organization. This artifact is published from the PI's personal account, so only the PI can use it as is. For students: publish it from the Team organization (owner must turn full access on), or let each student publish their own copy, or install by hand from GitHub.
- The analysis program stops when the app window closes.
