"""One-click update (backend/update.py). No network: GitHub is replaced by files in a temporary folder."""
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import update  # noqa: E402
from export import APP_VERSION  # noqa: E402

NEXT = ".".join(str(n + (i == 0)) for i, n in enumerate(update.vtuple(APP_VERSION)))      # one major version up


def make_zip(path, version, extra=None, leave_out=()):
    """A stand-in for GitHub's ZIP of the main branch: one top folder holding the files the installer needs."""
    with zipfile.ZipFile(path, "w") as z:
        for f in update.REQUIRED:
            if f in leave_out:
                continue
            body = f'APP_VERSION = "{version}"\n' if f == "backend/export.py" else "x\n"
            z.writestr("canopy-app-main/" + f, body)
        for name, body in (extra or {}).items():
            z.writestr(name, body)
    return path


@pytest.fixture
def local(tmp_path, monkeypatch):
    """A pretend installed copy (BASE) started by the start script, and a pretend GitHub offering version NEXT."""
    base = tmp_path / "CanopyApp"
    (base / "tools").mkdir(parents=True)
    (base / "installed.json").write_text(json.dumps({"version": APP_VERSION}))
    hub = tmp_path / "github"
    hub.mkdir()
    (hub / "export.py").write_text(f'"""x"""\nAPP_VERSION = "{NEXT}"\n')
    make_zip(hub / "main.zip", NEXT)
    monkeypatch.setenv("CANOPY_LOCAL", "1")
    monkeypatch.setenv("CANOPY_UPDATER", "1")
    monkeypatch.setenv("CANOPY_BASE", str(base))
    monkeypatch.setenv("CANOPY_UPDATE_VERSION_URL", (hub / "export.py").as_uri())
    monkeypatch.setenv("CANOPY_UPDATE_ZIP_URL", (hub / "main.zip").as_uri())
    stopped = []
    monkeypatch.setattr(update, "request_exit", lambda: stopped.append(True))
    monkeypatch.setattr(update, "port", 8713)
    monkeypatch.setattr(update, "restart_requested", False)
    monkeypatch.setattr(update, "_check", dict(at=0.0, latest=None, error=None))
    monkeypatch.setattr(update, "_job", dict(state="idle", message="", target=None))
    return dict(base=base, hub=hub, stopped=stopped)


def test_version_order():
    assert update.newer("0.13.0", "0.12.9") and update.newer("0.12.10", "0.12.9") and update.newer("1.0", "0.99.99")
    assert not update.newer("0.12.0", "0.12.0") and not update.newer("0.9.0", "0.12.0")
    with pytest.raises(ValueError):
        update.vtuple("0.12.0; rm -rf")


def test_lab_server_never_asks_github(monkeypatch):
    for k in ("CANOPY_LOCAL", "CANOPY_UPDATER", "CANOPY_BASE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(update, "_open", lambda *a, **k: pytest.fail("the lab server must not contact GitHub"))
    s = update.status(refresh=True)
    assert s["local"] is False and s["available"] is False and s["can_apply"] is False and s["latest"] is None
    with pytest.raises(PermissionError):
        update.apply()


def test_status_offers_the_newer_version(local):
    s = update.status()
    assert s["local"] and s["latest"] == NEXT and s["available"] and s["can_apply"] and s["error"] is None
    # same version on GitHub: nothing to offer
    (local["hub"] / "export.py").write_text(f'APP_VERSION = "{APP_VERSION}"\n')
    s = update.status(refresh=True)
    assert s["latest"] == APP_VERSION and not s["available"]


def test_no_network_is_a_message_not_a_crash(local, monkeypatch):
    monkeypatch.setenv("CANOPY_UPDATE_VERSION_URL", (local["hub"] / "missing.py").as_uri())
    s = update.status(refresh=True)
    assert s["latest"] is None and not s["available"] and "GitHub" in s["error"]


def test_started_without_the_start_script_cannot_apply(local, monkeypatch):
    monkeypatch.delenv("CANOPY_UPDATER")
    s = update.status()
    assert s["available"] and not s["can_apply"]
    with pytest.raises(ValueError):
        update.apply()


def test_apply_stages_the_download_and_asks_for_a_restart(local):
    (local["base"] / "app").mkdir()
    (local["base"] / "app" / "marker.txt").write_text("the running copy")
    update._run()
    src = local["base"] / "tools" / "update" / "src"
    assert update._job["state"] == "restarting" and update._job["target"] == NEXT
    assert all((src / f).is_file() for f in update.REQUIRED)
    assert (local["base"] / "tools" / "update" / "port").read_text() == "8713"
    assert not (local["base"] / "tools" / "update" / "main.zip").exists()
    assert update.restart_requested is True and local["stopped"] == [True]
    assert (local["base"] / "app" / "marker.txt").read_text() == "the running copy"      # the running copy is untouched


@pytest.mark.parametrize("case", ["outside", "incomplete", "other_version", "already_latest"])
def test_a_bad_download_changes_nothing(local, case):
    hub = local["hub"]
    if case == "outside":            # a file that would land outside the unpack folder
        make_zip(hub / "main.zip", NEXT, extra={"canopy-app-main/../../../escaped.txt": "no"})
    elif case == "incomplete":
        make_zip(hub / "main.zip", NEXT, leave_out=("frontend/dist/index.html",))
    elif case == "other_version":    # the ZIP is not the version that was announced
        make_zip(hub / "main.zip", "99.0.0")
    else:
        (hub / "export.py").write_text(f'APP_VERSION = "{APP_VERSION}"\n')
    update._run()
    assert update._job["state"] == "error" and update._job["message"]
    assert update.restart_requested is False and local["stopped"] == []
    assert not (local["base"] / "tools" / "update").exists()
    assert not list(local["base"].parent.rglob("escaped.txt"))


def test_routes(local, monkeypatch):
    os.environ.setdefault("CANOPY_DATA", str(local["base"] / "data"))
    from fastapi.testclient import TestClient
    import app as appmod
    c = TestClient(appmod.app)
    s = c.get("/api/update").json()
    assert s["available"] and s["latest"] == NEXT and s["current"] == APP_VERSION
    monkeypatch.delenv("CANOPY_LOCAL")
    assert c.get("/api/update").json()["local"] is False
    assert c.post("/api/update/apply").status_code == 404
