"""One-click update for a copy installed on someone's own computer (the local edition).

How it works
  1. The page asks GET /api/update. This module reads APP_VERSION from backend/export.py on GitHub (main branch) and
     compares it with the running version.
  2. When the person presses 更新 (POST /api/update/apply), the main branch is downloaded as a ZIP, unpacked and checked
     in BASE/tools/update/src. Nothing in BASE/app is touched yet.
  3. The server then stops with exit code 75. The start script (Start Canopy.command / start_windows.ps1) sees that
     code, runs the install script of the downloaded copy, and starts the app again on the same port.
     The install script keeps the previous copy until the new one is in place and never touches BASE/data.

Where it is active
  - Only when launch.py started the server (CANOPY_LOCAL=1). The lab server (run.sh) never contacts GitHub and gets
    local=False, so its page shows no update controls.
  - Pressing 更新 works only when the start script is in charge (CANOPY_UPDATER=1). Started another way (the Claude
    desktop launcher, a terminal), the page only says that a newer version exists.

Nothing is sent to GitHub except the two plain downloads. CANOPY_UPDATE_VERSION_URL / CANOPY_UPDATE_ZIP_URL replace the
two addresses (used by the tests and for a rehearsal against a local folder).
"""
import os
import re
import shutil
import ssl
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from export import APP_VERSION

REPO = "mpfilab/canopy-app"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/backend/export.py"
ZIP_URL = f"https://github.com/{REPO}/archive/refs/heads/main.zip"
RESTART_CODE = 75                     # exit code that tells the start script "install what is in tools/update/src"
CHECK_OK_S, CHECK_FAIL_S = 3600, 120  # how long an answer from GitHub is reused (a failed check is retried sooner)
MAX_ZIP, MAX_UNPACKED = 200_000_000, 600_000_000
REQUIRED = ("launch.py", "requirements.txt", "requirements.lock.txt", "backend/app.py", "backend/export.py",
            "frontend/dist/index.html", "packaging/install_unix.sh", "packaging/install_windows.ps1")
RUNNING = ("checking", "downloading", "unpacking", "restarting")

_lock = threading.Lock()
_check = dict(at=0.0, latest=None, error=None)
_job = dict(state="idle", message="", target=None)
restart_requested = False             # launch.py exits with RESTART_CODE when this is set
request_exit = None                   # set by launch.py: stops the server
port = None                           # set by launch.py: the port in use, so the restart keeps the same address


def is_local():
    return os.environ.get("CANOPY_LOCAL") == "1"


def base():
    b = os.environ.get("CANOPY_BASE")
    return Path(b) if b else None


def can_apply():
    b = base()
    return bool(is_local() and os.environ.get("CANOPY_UPDATER") == "1" and b and (b / "installed.json").exists()
                and request_exit is not None)


def vtuple(v):
    if not re.fullmatch(r"\d+(\.\d+){1,3}", v or ""):
        raise ValueError(f"not a version number: {v!r}")
    return tuple(int(x) for x in v.split("."))


def newer(a, b):
    """True when version a is newer than version b."""
    return vtuple(a) > vtuple(b)


def _open(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "canopy-app-updater"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as ex:
        # explicit fallback: a Python that cannot find the system's certificate list uses the one shipped with certifi
        if not isinstance(ex.reason, ssl.SSLError):
            raise
        try:
            import certifi
        except ImportError:
            raise ex
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context(cafile=certifi.where()))


def latest_version(refresh=False):
    """(latest, error): the version on GitHub, or None and a message. Answers are reused for a while."""
    now = time.time()
    with _lock:
        age = now - _check["at"]
        if not refresh and _check["at"] and age < (CHECK_FAIL_S if _check["error"] else CHECK_OK_S):
            return _check["latest"], _check["error"]
    latest, error = None, None
    try:
        with _open(os.environ.get("CANOPY_UPDATE_VERSION_URL", VERSION_URL), 6) as r:
            text = r.read(400_000).decode("utf-8", "replace")
        m = re.search(r'^APP_VERSION = "([^"]+)"', text, re.M)
        if not m:
            raise ValueError("版本號不在預期的位置")
        vtuple(m.group(1))
        latest = m.group(1)
    except Exception as ex:                                  # no network, GitHub down, a proxy page instead of the file
        error = f"無法向 GitHub 查詢新版（{type(ex).__name__}: {ex}）"
    with _lock:
        _check.update(at=time.time(), latest=latest, error=error)
    return latest, error


def status(refresh=False):
    out = dict(local=is_local(), current=APP_VERSION, latest=None, available=False, can_apply=False, error=None,
               job=dict(_job), repo=f"https://github.com/{REPO}")
    if not out["local"]:
        return out
    latest, error = latest_version(refresh)
    out.update(latest=latest, error=error, can_apply=can_apply())
    out["available"] = bool(latest and newer(latest, APP_VERSION))
    return out


def _download(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with _open(url, 30) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            n += len(chunk)
            if n > MAX_ZIP:
                raise ValueError("下載的檔案比預期大很多，已停止")
            f.write(chunk)
    return n


def _unpack(zip_path, dest):
    """Unpack into dest. Regular files and folders only, and nothing may land outside dest."""
    root = dest.resolve()
    total = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            parts = [p for p in name.split("/") if p not in ("", ".")]
            if name.startswith("/") or ".." in parts or (parts and ":" in parts[0]):
                raise ValueError(f"壓縮檔裡有不該出現的路徑：{info.filename}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:      # a symbolic link: not part of this program
                raise ValueError(f"壓縮檔裡有連結檔：{info.filename}")
            target = root.joinpath(*parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += info.file_size
            if total > MAX_UNPACKED:
                raise ValueError("解開後比預期大很多，已停止")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def stage(expected):
    """Download and unpack the main branch into BASE/tools/update/src and check that it is version `expected`."""
    work = base() / "tools" / "update"
    if work.exists():
        shutil.rmtree(work)
    _job.update(state="downloading")
    _download(os.environ.get("CANOPY_UPDATE_ZIP_URL", ZIP_URL), work / "main.zip")
    _job.update(state="unpacking")
    _unpack(work / "main.zip", work / "unpack")
    tops = [p for p in (work / "unpack").iterdir()]
    if len(tops) != 1 or not tops[0].is_dir():
        raise ValueError("下載的內容不是預期的一個資料夾")
    src = tops[0]
    missing = [f for f in REQUIRED if not (src / f).is_file()]
    if missing:
        raise ValueError("下載的內容不完整，缺少：" + "、".join(missing))
    m = re.search(r'^APP_VERSION = "([^"]+)"', (src / "backend" / "export.py").read_text(encoding="utf-8"), re.M)
    got = m.group(1) if m else None
    if got != expected:
        raise ValueError(f"下載到的版本是 {got}，不是剛才查到的 {expected}；請稍後再試")
    src.rename(work / "src")
    shutil.rmtree(work / "unpack")
    (work / "main.zip").unlink()
    (work / "port").write_text(str(port or 8710), encoding="ascii")
    return work / "src"


def _run():
    global restart_requested
    try:
        latest, error = latest_version(refresh=True)
        if error:
            raise ValueError(error)
        if not newer(latest, APP_VERSION):
            raise ValueError(f"已經是最新版（v{APP_VERSION}）")
        _job.update(target=latest)
        stage(latest)
        _job.update(state="restarting")
        time.sleep(1.5)                                      # the page asks once a second: let it see "restarting"
        restart_requested = True
        request_exit()
    except Exception as ex:
        work = base() / "tools" / "update" if base() else None
        if work and work.exists():
            shutil.rmtree(work, ignore_errors=True)
        _job.update(state="error", message=str(ex))


def apply():
    if not is_local():
        raise PermissionError("這台伺服器不提供線上更新")
    if not can_apply():
        raise ValueError("這個啟動方式不能在頁面裡更新。請關掉 app，改用 CanopyApp 資料夾裡的「Start Canopy」啟動後再按更新。")
    with _lock:
        if _job["state"] in RUNNING:
            return status()
        _job.update(state="checking", message="", target=None)
    threading.Thread(target=_run, daemon=True).start()
    return status()
