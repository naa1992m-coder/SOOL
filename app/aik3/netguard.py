"""Network isolation guard.

The app is meant for computers that are not connected to any network. When the computer is
connected (an active network with a default gateway: Wi-Fi, cable, mobile hotspot, VPN), the app
stops completely: the AI engine is shut down and every function is refused until the network is
disconnected. The check runs every few seconds while the app is open.
"""
import os
import struct
import threading
import time

from . import config, db, security

STATE = {"connected": False, "blocked": False, "detail": "", "checked": 0.0, "since": 0.0}
_lock = threading.Lock()
INTERVAL = 3


def _default_routes_windows() -> list[str]:
    import ctypes
    iphlp = ctypes.windll.iphlpapi
    size = ctypes.c_ulong(0)
    r = iphlp.GetIpForwardTable(None, ctypes.byref(size), False)
    if r == 232:          # ERROR_NO_DATA: no routes at all
        return []
    buf = ctypes.create_string_buffer(size.value or 4)
    if iphlp.GetIpForwardTable(buf, ctypes.byref(size), False) != 0:
        raise OSError("GetIpForwardTable failed")
    n = struct.unpack_from("<I", buf, 0)[0]
    out = []
    for i in range(n):
        dest, mask, _pol, nexthop, ifindex = struct.unpack_from("<5I", buf, 4 + i * 56)
        if dest == 0 and mask == 0 and nexthop != 0:
            gw = ".".join(str(b) for b in struct.pack("<I", nexthop))
            out.append("بوابة %s (واجهة %d)" % (gw, ifindex))
    return out


def _default_routes_linux() -> list[str]:
    out = []
    try:
        with open("/proc/net/route") as f:
            for line in list(f)[1:]:
                p = line.split()
                if len(p) > 3 and p[1] == "00000000" and p[7] == "00000000" and int(p[3], 16) & 2:
                    gw = ".".join(str(b) for b in bytes.fromhex(p[2])[::-1])
                    out.append("بوابة %s (%s)" % (gw, p[0]))
    except OSError:
        pass
    return out


def detect() -> tuple[bool, str]:
    try:
        routes = _default_routes_windows() if config.IS_WINDOWS else _default_routes_linux()
    except Exception as e:   # if the check itself fails, assume connected (fail closed)
        return True, "تعذر التحقق من حالة الشبكة: %s" % e
    return bool(routes), "، ".join(routes)


def policy() -> str:
    """'block' (default): refuse to run while connected. 'allow': run anyway (set by the user with the PIN)."""
    if os.environ.get("AIK3_ALLOW_NETWORK") == "1":
        return "allow"
    try:
        return db.get_setting("network_policy", "block") or "block"
    except Exception:
        return "block"


def check() -> dict:
    connected, detail = detect()
    pol = policy()
    blocked = connected and pol == "block"
    with _lock:
        changed = blocked != STATE["blocked"]
        STATE.update(connected=connected, detail=detail, checked=time.time())
        if changed:
            STATE["blocked"] = blocked
            STATE["since"] = time.time()
    if changed:
        from . import llm
        if blocked:
            llm.stop()
            security.audit("إيقاف التطبيق: اكتُشف اتصال بالشبكة", detail)
        else:
            security.audit("استئناف التطبيق: الجهاز غير متصل بالشبكة")
            if not os.environ.get("AIK3_NO_ENGINE"):
                threading.Thread(target=llm.start, daemon=True).start()
    return status()


def status() -> dict:
    return {**STATE, "policy": policy(), "forced": os.environ.get("AIK3_ALLOW_NETWORK") == "1"}


def loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(INTERVAL):
        try:
            check()
        except Exception:
            continue
