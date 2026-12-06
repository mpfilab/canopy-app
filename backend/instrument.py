"""Bring photos straight from the instrument's computer into an experiment (v0.15, lab server only).

Enabled when the environment names an SSH host the server can log in to without a password:
    CANOPY_INSTRUMENT      SSH host (an alias of ~/.ssh/config)          - not set: the feature does not show
    CANOPY_INSTRUMENT_DIR  folder with one sub-folder per shooting session - default D:/PIC
The remote side is Windows with OpenSSH; commands are sent as PowerShell -EncodedCommand, files come over SFTP.
Nothing is written or changed on the instrument's computer.
"""
import base64
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import folders as folders_mod
import frames
import spectral
import store

HOST = os.environ.get("CANOPY_INSTRUMENT", "").strip()
ROOT = os.environ.get("CANOPY_INSTRUMENT_DIR", "D:/PIC").strip().rstrip("/\\")
_SAFE = re.compile(r'^[^"\\/:*?<>|\r\n\t]{1,120}$')
_cache = dict(t=0.0, rows=None)
_jobs = {}                    # eid -> dict(state, ...)
_lock = threading.Lock()


def available():
    return bool(HOST)


def _ps(script, timeout=120):
    """Run PowerShell on the instrument's computer; returns its output (UTF-8)."""
    code = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; " + script
    enc = base64.b64encode(code.encode("utf-16-le")).decode()
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", HOST, "powershell", "-NoProfile", "-EncodedCommand", enc],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError("連不到儀器電腦，或指令失敗：" + (r.stderr.decode("utf-8", "replace").strip()[-300:] or f"exit {r.returncode}"))
    return r.stdout.decode("utf-8-sig", "replace")


def list_folders(refresh=False):
    """[dict(name, captures, with_bands, modified)] of the session folders, newest first. Cached for two minutes."""
    if not available():
        raise RuntimeError("這台主機沒有設定儀器電腦")
    with _lock:
        if _cache["rows"] is not None and not refresh and time.time() - _cache["t"] < 120:
            return _cache["rows"]
    win = ROOT.replace("/", "\\")
    out = _ps(f"foreach ($d in [IO.Directory]::EnumerateDirectories('{win}')) {{ $cf = @([IO.Directory]::EnumerateFiles($d, '*__Color.png')); "
              f"$b = @([IO.Directory]::EnumerateFiles($d, '*__L405.png')).Count; "
              "if ($cf.Count -gt 0) { $first = ($cf | Sort-Object | Select-Object -First 1); [IO.Path]::GetFileName($d) + \"`t\" + $cf.Count + \"`t\" + $b + \"`t\" + [IO.Path]::GetFileName($first) } }")
    rows = []
    for line in out.splitlines():
        p = line.rstrip("\r").split("\t")
        if len(p) == 4 and _SAFE.match(p[0]):
            m = re.match(r"(\d{4}-\d{2}-\d{2})", p[3])
            rows.append(dict(name=p[0], captures=int(p[1]), with_bands=min(int(p[2]), int(p[1])), date=m[1] if m else ""))
    rows.sort(key=lambda r: (r["date"], r["name"]), reverse=True)
    with _lock:
        _cache.update(t=time.time(), rows=rows)
    return rows


def _files(folder, with_bands):
    win = f"{ROOT}/{folder}".replace("/", "\\")
    out = _ps(f"foreach ($f in [IO.Directory]::EnumerateFiles('{win}', '*__*.png')) {{ [IO.Path]::GetFileName($f) }}")
    names = [n.strip() for n in out.splitlines() if n.strip()]
    shots = {n[: -len("__Color.png")] for n in names if n.endswith("__Color.png")}          # band photos without a colour photo are of no use here
    keep = [n for n in names if n.endswith("__Color.png") or (with_bands and spectral.parse_band_name(n) and spectral.parse_band_name(n)[0] in shots)]
    return sorted(keep, key=lambda n: (not n.endswith("__Color.png"), n))        # colour photos first


def _fetch(folder, names, dest):
    batch = "".join(f'get "/{ROOT}/{folder}/{n}" "{dest}/{n}"\n' for n in names)
    r = subprocess.run(["sftp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-b", "-", HOST], input=batch.encode(), capture_output=True, timeout=3600)
    if r.returncode != 0:
        raise RuntimeError("檔案傳輸中斷：" + r.stderr.decode("utf-8", "replace").strip()[-300:])


def job(eid):
    with _lock:
        return dict(_jobs.get(eid) or dict(state="idle"))


def _set(eid, **kw):
    with _lock:
        _jobs.setdefault(eid, {}).update(kw)


def start(eid, names, with_bands=True):
    """Start bringing the folders in (one at a time, in a background thread). ValueError when one is already running."""
    store.load_exp(eid)
    known = {r["name"]: r for r in list_folders()}
    bad = [n for n in names if n not in known]
    if bad or not names:
        raise ValueError("儀器電腦上沒有這些資料夾：" + "、".join(bad[:5]) if bad else "沒有選資料夾")
    with _lock:
        if (_jobs.get(eid) or {}).get("state") == "running":
            raise ValueError("這個實驗已經有一個匯入在進行")
        _jobs[eid] = dict(state="running", folders=list(names), folder=None, k=0, files_done=0, files_total=0, frames=0, duplicate=0, bands=0,
                          problems=[], started=store.now(), what="準備中")
    threading.Thread(target=_run, args=(eid, list(names), bool(with_bands)), daemon=True).start()
    return job(eid)


def _run(eid, names, with_bands):
    tmp = store.exp_dir(eid) / "instrument_tmp"
    try:
        for k, folder in enumerate(names):
            _set(eid, folder=folder, k=k, what="列出檔案", files_done=0, files_total=0)
            files = _files(folder, with_bands)
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            _set(eid, what="從儀器電腦傳檔", files_total=len(files))
            err = []
            t = threading.Thread(target=lambda: _guard(err, _fetch, folder, files, str(tmp)))
            t.start()
            while t.is_alive():                                   # progress = files that have arrived (the last one may be partial)
                t.join(1.5)
                _set(eid, files_done=max(0, len(list(tmp.iterdir())) - 1))
            if err:
                raise err[0]
            _set(eid, what="找植株、存波段", files_done=0)
            j = job(eid)
            fr, dup, nb, probs = j["frames"], j["duplicate"], j["bands"], j["problems"]
            for i, n in enumerate(files):
                data = (tmp / n).read_bytes()
                try:
                    if spectral.parse_band_name(n):
                        spectral.add_band(eid, n, data, f"{folder}/{n}")
                        nb += 1
                    else:
                        rec = frames.add(eid, n, data, f"{folder}/{n}")
                        dup += bool(rec.get("duplicate"))
                        fr += not rec.get("duplicate")
                except ValueError as ex:
                    if len(probs) < 20:
                        probs.append(f"{folder}/{n}：{ex}")
                (tmp / n).unlink(missing_ok=True)
                _set(eid, files_done=i + 1, frames=fr, duplicate=dup, bands=nb, problems=probs)
        _set(eid, what="照資料夾名稱分處理", folder=None)
        folders_mod.apply_rule(eid, only_blank=True)
        sp = frames.refresh_spectral(eid)
        _set(eid, state="done", what="完成", finished=store.now(), refreshed=sp)
    except Exception as ex:
        _set(eid, state="error", error=f"{ex}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _guard(err, fn, *a):
    try:
        fn(*a)
    except Exception as ex:
        err.append(ex)
