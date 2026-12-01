"""Start the canopy app on this computer only (http://127.0.0.1:<port>), for a copy installed on a laptop.

    python launch.py [--data DIR] [--port 8710] [--library DIR] [--open]

The lab server on mpfi-linux1 keeps using run.sh; this file is for the local edition (the desktop launcher or a
terminal). It listens on 127.0.0.1, so nothing on the network can reach it. When the server answers, one line
    CANOPY_URL=http://127.0.0.1:<port>
is printed on stdout; the launcher waits for that line.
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
    a = ap.parse_args()

    data = Path(a.data).expanduser().resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ["CANOPY_DATA"] = str(data)
    # no database on a laptop: point at a folder that does not exist so the 資料庫 source reads "not available"
    os.environ["CANOPY_LIBRARY"] = a.library or os.environ.get("CANOPY_LIBRARY") or str(data / "_no_library")
    sys.path.insert(0, str(HERE / "backend"))
    os.chdir(HERE / "backend")

    port = free_port(a.port)
    print(f"canopy app: data in {data}; starting on 127.0.0.1:{port} ...", flush=True)
    threading.Thread(target=announce, args=(port, a.open), daemon=True).start()
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
