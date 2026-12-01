"""Pack the app (program only, no data) for the desktop launcher.

    python packaging/build_bundle.py [OUT_DIR]

Writes into OUT_DIR (default /home/claude/data/Claude_code/canopy_launcher, the folder the launcher artifact is
published from):
    bundle.json    {version, sha256, size, built, parts: [base64, ...]}   the tar.gz of the app in ~480 KB pieces
    version.json   the same without the parts (the launcher reads this first to see whether an update exists)
    index.html     a copy of packaging/launcher.html
    canopy_app.tgz the same archive as a file (for installing by hand: unpack, then sh packaging/install_unix.sh)

Packed: launch.py, requirements*.txt, VERSION, USER_GUIDE.md, README.md, backend/*.py, backend/tests (the self-check),
frontend/dist (the built pages; no Node needed on the laptop), INSTALL.md, packaging/install_unix.sh,
packaging/install_windows.ps1, packaging/start_windows.ps1, packaging/record_install.py.
Never packed: data/, logs/, node_modules, the image database, caches.
"""
import base64
import datetime
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/home/claude/data/Claude_code/canopy_launcher")
PART = 480_000                      # bytes per piece; a multiple of 3 so each piece is base64 on its own
SKIP_DIRS = {"__pycache__", ".pytest_cache", "node_modules"}


def members():
    yield from (ROOT / n for n in ("launch.py", "requirements.txt", "requirements.lock.txt", "USER_GUIDE.md", "README.md"))
    yield from (ROOT / "packaging" / n for n in ("install_unix.sh", "install_windows.ps1", "start_windows.ps1", "record_install.py"))
    yield from (p for p in (ROOT / n for n in ("INSTALL.md",)) if p.exists())
    for top in ("backend", "frontend/dist"):
        for p in sorted((ROOT / top).rglob("*")):
            if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and p.suffix != ".pyc":
                yield p


def main():
    version = re.search(r'APP_VERSION = "([^"]+)"', (ROOT / "backend" / "export.py").read_text()).group(1)
    buf = io.BytesIO()
    files = list(members())
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        for p in files:
            tar.add(p, arcname=str(p.relative_to(ROOT)))
        v = version.encode()
        info = tarfile.TarInfo("VERSION")
        info.size, info.mtime, info.mode = len(v), int(datetime.datetime.now().timestamp()), 0o644
        tar.addfile(info, io.BytesIO(v))
    raw = buf.getvalue()
    meta = dict(name="canopy-app", version=version, sha256=hashlib.sha256(raw).hexdigest(), size=len(raw),
                n_files=len(files) + 1, built=datetime.datetime.now().isoformat(timespec="seconds"))
    parts = [base64.b64encode(raw[k:k + PART]).decode() for k in range(0, len(raw), PART)]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "canopy_app.tgz").write_bytes(raw)
    (OUT / "version.json").write_text(json.dumps(dict(meta, n_parts=len(parts)), indent=1))
    (OUT / "bundle.json").write_text(json.dumps(dict(meta, parts=parts)))
    shutil.copyfile(ROOT / "packaging" / "launcher.html", OUT / "index.html")
    print(json.dumps(dict(meta, n_parts=len(parts), out=str(OUT),
                          bundle_json_mb=round((OUT / "bundle.json").stat().st_size / 1e6, 2)), indent=1))


if __name__ == "__main__":
    main()
