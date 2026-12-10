"""AIK3 launcher: starts the local server + model engine and opens the app window."""
import argparse
import http.client
import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aik3 import config  # noqa: E402

config.ensure_dirs()
if sys.stdout is None or sys.stderr is None or not sys.stdout.isatty():
    _log = open(config.LOG_DIR / "app.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

from aik3 import backup, db, device_index, llm, netguard, organize, security, server  # noqa: E402
import threading  # noqa: E402

INSTANCE = config.DATA_DIR / "instance.json"


def existing_instance() -> str | None:
    try:
        info = json.loads(INSTANCE.read_text("utf-8"))
        c = http.client.HTTPConnection("127.0.0.1", int(info["port"]), timeout=2)
        c.request("GET", "/")
        if c.getresponse().status == 200:
            return "http://127.0.0.1:%d/" % int(info["port"])
    except Exception:
        pass
    return None


def find_edge() -> str | None:
    if not config.IS_WINDOWS:
        for name in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge"):
            p = shutil.which(name)
            if p:
                return p
        return None
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if p.is_file():
                return str(p)
    return None


def open_window(url: str):
    browser = find_edge()
    if browser:
        profile = config.DATA_DIR / "window-profile"
        args = [browser, "--app=" + url, "--user-data-dir=" + str(profile), "--no-first-run", "--no-default-browser-check",
                "--disable-features=Translate,msEdgeSidebarV2,msHubApps", "--window-size=1440,900", "--lang=ar"]
        try:
            return subprocess.Popen(args)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-window", action="store_true", help="run the server only (for testing)")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-engine", action="store_true")
    args = ap.parse_args()

    url = existing_instance()
    if url and not args.no_window:
        open_window(url)
        return

    config.ensure_dirs()
    try:
        kept = backup.apply_pending()
        if kept:
            print("restored backup; previous data kept in", kept, flush=True)
            (config.DATA_DIR / "last-restore.txt").write_text(kept, "utf-8")
    except Exception as e:
        print("restore failed:", e, flush=True)
    security.apply_pending_encryption()
    db.init()
    security.init()
    device_index.init()
    organize.init()
    if args.no_engine:
        os.environ["AIK3_NO_ENGINE"] = "1"
    net = netguard.check()   # the app refuses to work while the computer is connected to a network
    print("network:", "connected" if net["connected"] else "offline", "— blocked" if net["blocked"] else "", flush=True)
    threading.Thread(target=netguard.loop, args=(server.SHUTDOWN,), daemon=True).start()
    threading.Thread(target=device_index.scheduler_loop, args=(server.SHUTDOWN,), daemon=True).start()
    httpd = server.serve(args.port)
    port = httpd.server_address[1]
    url = "http://127.0.0.1:%d/" % port
    INSTANCE.write_text(json.dumps({"port": port, "pid": os.getpid()}), "utf-8")
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "AIK3 listening on", url, flush=True)
    if not args.no_engine and not netguard.STATE["blocked"]:
        llm.start()

    window = None if args.no_window else open_window(url)
    opened = time.time()
    try:
        while not server.SHUTDOWN.is_set():
            time.sleep(1)
            if args.no_window:
                continue
            window_alive = window is not None and window.poll() is None
            idle = time.time() - server.LAST_PING[0]
            # close when the window is gone and the page stopped pinging
            if not window_alive and idle > 25 and time.time() - opened > 40:
                break
    except KeyboardInterrupt:
        pass
    finally:
        llm.stop()
        try:
            INSTANCE.unlink()
        except OSError:
            pass
        httpd.shutdown()


if __name__ == "__main__":
    main()
