"""Last step of an install (called by install_unix.sh and install_windows.ps1): check that the whole server imports
in the new environment, then write BASE/installed.json (version, package versions, system).

    python packaging/record_install.py BASE
"""
import datetime
import json
import os
import platform
import sys
from pathlib import Path

base = Path(sys.argv[1]).resolve()
os.environ["CANOPY_DATA"] = str(base / "data")
os.environ["CANOPY_LIBRARY"] = str(base / "data" / "_no_library")
backend = base / "app" / "backend"
sys.path.insert(0, str(backend))
os.chdir(backend)

import export  # noqa: E402
import app  # noqa: E402,F401  (the whole server imports)

pins = base / "venv" / ".pins"
info = dict(version=export.APP_VERSION, bundle_sha256=os.environ.get("CANOPY_BUNDLE_SHA", ""),
            installed_at=datetime.datetime.now().isoformat(timespec="seconds"),
            versions=export.versions(), system=f"{platform.system()} {platform.machine()}",
            pins=pins.read_text(encoding="utf-8").strip() if pins.exists() else "")
(base / "installed.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
print("installed:", json.dumps(info, ensure_ascii=False))
