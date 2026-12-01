"""Start the canopy app on this computer only (http://127.0.0.1:<port>), for a copy installed on a laptop.

    python launch.py [--data DIR] [--port 8710] [--library DIR] [--open] [--after-update PORT]

The lab server on mpfi-linux1 keeps using run.sh; this file is for the local edition (the desktop launcher or a
terminal). It listens on 127.0.0.1, so nothing on the network can reach it. When the server answers, one line
    CANOPY_URL=http://127.0.0.1:<port>
is printed on stdout; the launcher waits for that line.

Exit code 75 means "更新 was pressed in the page and the new version is waiting in ../tools/update/src": the start
script (Start Canopy.command, packaging/start_windows.ps1) installs it and runs this file again with --after-update.
"""
import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent


def free_port(first, tries=30):
    for port in range(first, first + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if os.name != "nt":                            # lets a restart after an update take the same port at once
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit(f"no free port between {first} and {first + tries - 1}")


def announce(port, open_browser):
    url = f"http://127.0.0.1:{port}"
    for _ in range(600):                                   # up to 2 minutes: the first import of OpenCV / PlantCV is slow
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    else:
        return
    print(f"CANOPY_URL={url}", flush=True)
    if open_browser:
        webbrowser.open(url)


def main():
    # Windows: text files default to the system code page (cp950 on a Traditional Chinese system); the server was written
    # on Linux, where it is UTF-8. Start again in Python's UTF-8 mode so files are read and written the same way.
    if os.name == "nt" and not sys.flags.utf8_mode:
        import subprocess
        raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:]]))
    for stream in (sys.stdout, sys.stderr):                # a home folder with non-ASCII characters must not break the prints
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data", default=str(HERE.parent / "data"), help="where experiments are kept (default: ../data)")
    ap.add_argument("--port", type=int, default=8710, help="first port to try (default 8710)")
    ap.add_argument("--library", default="", help="folder of the lab image database, if this computer has one")
    ap.add_argument("--open", action="store_true", help="open the browser when the server is ready")
    ap.add_argument("--after-update", type=int, default=0, metavar="PORT",
                    help="restart after an update: take PORT again (the open page reloads itself); "
                         "the browser is opened only if another port had to be used")
    a = ap.parse_args()

    data = Path(a.data).expanduser().resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ["CANOPY_DATA"] = str(data)
    # no database on a laptop: point at a folder that does not exist so the 資料庫 source reads "not available"
    os.environ["CANOPY_LIBRARY"] = a.library or os.environ.get("CANOPY_LIBRARY") or str(data / "_no_library")
    # the page may offer 更新 (backend/update.py); the lab server never sets these
    os.environ["CANOPY_LOCAL"] = "1"
    os.environ["CANOPY_BASE"] = str(HERE.parent)
    sys.path.insert(0, str(HERE / "backend"))
    os.chdir(HERE / "backend")

    port = free_port(a.after_update or a.port)
    print(f"canopy app: data in {data}; starting on 127.0.0.1:{port} ...", flush=True)
    open_browser = a.open or bool(a.after_update and port != a.after_update)
    threading.Thread(target=announce, args=(port, open_browser), daemon=True).start()
    import uvicorn
    import update
    server = uvicorn.Server(uvicorn.Config("app:app", host="127.0.0.1", port=port, log_level="warning"))
    update.port = port
    update.request_exit = lambda: setattr(server, "should_exit", True)
    server.run()
    if update.restart_requested:                           # 更新 was pressed: the start script installs and starts again
        raise SystemExit(update.RESTART_CODE)


if __name__ == "__main__":
    main()
