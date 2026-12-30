"""Local model engine: starts llama-server on 127.0.0.1 and talks to it."""
import http.client
import json
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import config, db

_lock = threading.Lock()
_state = {"proc": None, "port": None, "status": "stopped", "error": "", "model": "", "started": 0.0}
_log_file = None


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _physical_threads() -> int:
    n = os.cpu_count() or 4
    # llama.cpp works best with roughly the number of physical cores
    return max(2, min(16, n // 2 if n >= 8 else n))


def model_path() -> Path | None:
    custom = db.get_setting("model_path", "")
    if custom and Path(custom).is_file():
        return Path(custom)
    return config.find_model()


def status() -> dict:
    proc = _state["proc"]
    if proc is not None and proc.poll() is not None and _state["status"] in ("ready", "starting"):
        _state["status"] = "error"
        _state["error"] = "توقف محرك النموذج بشكل غير متوقع (رمز %s). راجع سجل المحرك." % proc.returncode
    mp = model_path()
    return {
        "status": _state["status"],
        "error": _state["error"],
        "model": _state["model"] or (mp.name if mp else ""),
        "engine": bool(config.find_engine()),
        "model_found": bool(mp),
        "port": _state["port"],
    }


def start(wait: bool = False) -> dict:
    from . import netguard
    if netguard.STATE["blocked"]:
        _state.update(status="stopped", error="أُوقف النموذج لأن الجهاز متصل بالشبكة.")
        return status()
    with _lock:
        if _state["status"] in ("starting", "ready") and _state["proc"] and _state["proc"].poll() is None:
            return status()
        engine = config.find_engine()
        mp = model_path()
        if not engine:
            _state.update(status="error", error="لم يُعثر على محرك التشغيل (llama-server).")
            return status()
        if not mp:
            _state.update(status="error", error="لم يُعثر على ملف النموذج (.gguf). اختره من الإعدادات.")
            return status()
        port = _free_port()
        threads = int(db.get_setting("threads", 0) or 0) or _physical_threads()
        ctx = int(db.get_setting("ctx_size", 8192) or 8192)
        args = [str(engine), "-m", str(mp), "--host", "127.0.0.1", "--port", str(port),
                "-c", str(ctx), "-t", str(threads), "--no-webui", "--jinja",
                "--reasoning-budget", "0", "-np", "1", "--no-warmup", "--cache-reuse", "256"]
        global _log_file
        config.ensure_dirs()
        _log_file = open(config.LOG_DIR / "engine.log", "ab", buffering=0)
        kw = {}
        if config.IS_WINDOWS:
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        try:
            proc = subprocess.Popen(args, stdout=_log_file, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    cwd=str(engine.parent), **kw)
        except OSError as e:
            _state.update(status="error", error="تعذر تشغيل المحرك: %s" % e)
            return status()
        _state.update(proc=proc, port=port, status="starting", error="", model=mp.name, started=time.time())
        threading.Thread(target=_wait_ready, daemon=True).start()
    if wait:
        for _ in range(600):
            if _state["status"] != "starting":
                break
            time.sleep(0.5)
    return status()


def _wait_ready() -> None:
    while _state["status"] == "starting":
        proc = _state["proc"]
        if proc is None or proc.poll() is not None:
            _state.update(status="error", error="توقف محرك النموذج أثناء التحميل. قد تكون الذاكرة غير كافية أو ملف النموذج تالفًا.")
            return
        try:
            c = http.client.HTTPConnection("127.0.0.1", _state["port"], timeout=2)
            c.request("GET", "/health")
            r = c.getresponse()
            body = r.read()
            if r.status == 200 and b"ok" in body:
                _state["status"] = "ready"
                warm()
                return
        except OSError:
            pass
        time.sleep(0.5)


def warm() -> None:
    """Read the assistant's fixed instructions once now, so the first real question starts answering at once
    (the engine keeps them cached and every later request with the same beginning skips re-reading them)."""
    def run():
        try:
            from . import assistant
            msgs = [{"role": "system", "content": assistant.system_prompt()}, {"role": "user", "content": "."}]
            c = http.client.HTTPConnection("127.0.0.1", _state["port"], timeout=120)
            c.request("POST", "/v1/chat/completions", json.dumps(_payload(msgs, 1, 0)), {"Content-Type": "application/json"})
            c.getresponse().read()
            c.close()
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def stop() -> None:
    with _lock:
        proc = _state["proc"]
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        _state.update(proc=None, status="stopped", port=None)


def restart() -> dict:
    stop()
    return start()


def _ensure_ready(timeout: float = 300) -> None:
    if _state["status"] != "ready":
        start()
    t0 = time.time()
    while _state["status"] == "starting" and time.time() - t0 < timeout:
        time.sleep(0.3)
    if _state["status"] != "ready":
        raise RuntimeError(_state["error"] or "محرك النموذج غير جاهز.")


def _payload(messages, max_tokens, temperature, schema=None, stream=False):
    p = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": db.get_setting("temperature", 0.4) if temperature is None else temperature,
        "top_p": 0.9,
        "repeat_penalty": 1.08,
        "stream": stream,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if schema is not None:
        p["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}
    return p


def complete(messages: list[dict], max_tokens: int = 1024, temperature: float | None = None,
             schema: dict | None = None) -> str:
    _ensure_ready()
    c = http.client.HTTPConnection("127.0.0.1", _state["port"], timeout=900)
    c.request("POST", "/v1/chat/completions", json.dumps(_payload(messages, max_tokens, temperature, schema)),
              {"Content-Type": "application/json"})
    r = c.getresponse()
    body = r.read()
    if r.status != 200:
        raise RuntimeError("خطأ من محرك النموذج: %s" % body[:300].decode("utf-8", "replace"))
    data = json.loads(body)
    return _strip_think(data["choices"][0]["message"].get("content") or "")


def complete_json(messages: list[dict], schema: dict, max_tokens: int = 1500):
    text = complete(messages, max_tokens=max_tokens, temperature=0.2, schema=schema)
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise RuntimeError("لم يُرجع النموذج بيانات منظمة صالحة.")


def stream(messages: list[dict], max_tokens: int = 2048, temperature: float | None = None):
    """Yields text chunks."""
    _ensure_ready()
    c = http.client.HTTPConnection("127.0.0.1", _state["port"], timeout=900)
    c.request("POST", "/v1/chat/completions", json.dumps(_payload(messages, max_tokens, temperature, stream=True)),
              {"Content-Type": "application/json"})
    r = c.getresponse()
    if r.status != 200:
        raise RuntimeError("خطأ من محرك النموذج: %s" % r.read()[:300].decode("utf-8", "replace"))
    try:
        yield from _read_stream(r)
    finally:
        c.close()          # stopping early closes the connection; the engine then stops generating


def _read_stream(r):
    in_think = False
    while True:
        line = r.readline()
        if not line:
            break
        line = line.strip()
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        try:
            delta = json.loads(data)["choices"][0].get("delta", {})
        except (ValueError, KeyError, IndexError):
            continue
        piece = delta.get("content") or ""
        if not piece:
            continue
        # hide any stray reasoning block
        if "<think>" in piece:
            in_think = True
            piece = piece.split("<think>")[0]
        if in_think:
            if "</think>" in piece:
                in_think = False
                piece = piece.split("</think>", 1)[1]
            else:
                continue
        if piece:
            yield piece


def _strip_think(text: str) -> str:
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return text.strip()
