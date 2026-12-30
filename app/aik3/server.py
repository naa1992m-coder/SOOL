"""Local HTTP server (127.0.0.1 only) serving the UI and a JSON API."""
import json
import mimetypes
import re
import secrets
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import (assistant, backup, briefing, config, db, device_index, forms, imaging, ingest, llm, models, office,
               netguard, ocr, organize, recognize, reports, security, transfer, verify, voice, winsys)

TOKEN = secrets.token_urlsafe(24)
LAST_PING = [time.time()]
SHUTDOWN = threading.Event()
ROUTES: list[tuple[str, re.Pattern, callable]] = []


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn))
        return fn
    return deco


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def file_info(p: Path) -> dict:
    return {"path": str(p), "name": p.name, "url": "/files?t=%s&path=%s" % (TOKEN, urllib.parse.quote(str(p))),
            "ext": p.suffix.lower()}


def _allowed_path(p: Path) -> bool:
    try:
        rp = p.resolve()
    except OSError:
        return False
    for base in (config.OUTPUT_DIR, config.DATA_DIR):
        try:
            rp.relative_to(base.resolve())
            return True
        except ValueError:
            pass
    r = db.conn().execute("SELECT 1 FROM items WHERE file_path=? OR original_path=? LIMIT 1", (str(p), str(p))).fetchone()
    return r is not None


def remember_output(path: Path, title: str, text: str = "", kind: str = "output") -> int:
    return db.add_item(kind=kind, title=title, content=text, source="مُنشأ بالتطبيق", file_path=str(path),
                       original_path=str(path), mime=mimetypes.guess_type(path.name)[0] or path.suffix,
                       size=path.stat().st_size if path.exists() else 0)


# ====================================================================== handler
class Handler(BaseHTTPRequestHandler):
    server_version = "AIK3"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):  # quiet
        pass

    # ---------------- helpers
    def _send(self, status: int, body: bytes, ctype: str = "application/json; charset=utf-8", extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, status=200):
        self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))

    def body_bytes(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 400 * 1024 * 1024:
            raise ApiError("الحجم كبير جدًا.", 413)
        return self.rfile.read(n) if n else b""

    def body_json(self) -> dict:
        raw = self.body_bytes()
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise ApiError("بيانات غير صالحة.")

    def sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def sse(self, event: str, data):
        payload = json.dumps(data, ensure_ascii=False, default=str)
        self.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()

    # ---------------- dispatch
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str):
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        self.query = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if method == "GET" and path in ("/", "/index.html"):
                return self._index()
            if method == "GET" and path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if method == "GET" and path == "/files":
                if security.STATE["locked"]:
                    raise ApiError("التطبيق مقفل.", 423)
                return self._file()
            if path.startswith("/api/"):
                if self.headers.get("X-Token") != TOKEN:
                    raise ApiError("غير مصرح.", 403)
                sub = path[4:]
                if netguard.STATE["blocked"] and sub not in ("/status", "/ping", "/quit", "/network/status", "/network/check"):
                    raise ApiError("التطبيق متوقف لأن الجهاز متصل بالشبكة. افصل الشبكة ليعود للعمل تلقائيًا.", 451)
                if security.STATE["locked"] and sub not in ("/status", "/unlock", "/ping", "/quit", "/users/login"):
                    raise ApiError("التطبيق مقفل. أدخل الرمز للمتابعة.", 423)
                denied = security.permission_error(method, sub)
                if denied:
                    raise ApiError(denied, 403)
                if sub not in ("/status", "/ping") and not sub.startswith("/jobs/") and not sub.startswith("/device/status"):
                    security.touch()
                for m, pat, fn in ROUTES:
                    if m == method:
                        mt = pat.match(path[4:])
                        if mt:
                            res = fn(self, *mt.groups())
                            if res is not None:
                                self.json(res)
                            return
                raise ApiError("غير موجود.", 404)
            self._send(404, b"not found", "text/plain")
        except ApiError as e:
            self.json({"error": str(e)}, e.status)
        except (FileNotFoundError, ValueError, PermissionError, RuntimeError) as e:
            self.json({"error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            try:
                self.json({"error": "خطأ داخلي: %s" % e}, 500)
            except Exception:
                pass
        finally:
            # never leave a write transaction open on this thread's connection (it would lock the database)
            c = getattr(db._local, "conn", None)
            if c is not None and c.in_transaction:
                try:
                    c.rollback()
                except Exception:
                    pass

    def _index(self):
        html = (config.WEB_DIR / "index.html").read_text("utf-8")
        html = html.replace("__AIK3_TOKEN__", TOKEN).replace("__AIK3_VERSION__", config.VERSION)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                   {"Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'"})

    def _static(self, rel: str):
        p = (config.WEB_DIR / rel).resolve()
        if config.WEB_DIR.resolve() not in p.parents or not p.is_file():
            raise ApiError("غير موجود.", 404)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self._send(200, p.read_bytes(), ctype)

    def _file(self):
        if self.query.get("t") != TOKEN:
            raise ApiError("غير مصرح.", 403)
        p = Path(self.query.get("path", ""))
        if not p.is_file() or not _allowed_path(p):
            raise ApiError("غير موجود.", 404)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        extra = {}
        if self.query.get("download"):
            extra["Content-Disposition"] = "attachment; filename*=UTF-8''" + urllib.parse.quote(p.name)
        self._send(200, p.read_bytes(), ctype, extra)


# ====================================================================== status & settings
@route("GET", "/status")
def api_status(h):
    return {"engine": llm.status(), "stats": db.stats(), "version": config.VERSION, "windows": config.IS_WINDOWS,
            "output_dir": str(config.OUTPUT_DIR), "data_dir": str(config.DATA_DIR), "sd": imaging.sd_available(),
            "copyright": config.COPYRIGHT, "org_logo": _org_logo_info(), "org_logo2": _org_logo_info(config.ORG_LOGO2),
            "locked": security.STATE["locked"], "has_pin": security.has_pin(), "restore_pending": backup.pending(),
            "user": security.STATE.get("user"), "role": security.role(), "incoming": transfer.incoming(),
            "portable": config.PORTABLE, "voice": voice.status()["available"], "network": netguard.status()}


def _org_logo_info(p=None):
    p = p or config.ORG_LOGO
    if not p.is_file():
        return None
    info = file_info(p)
    info["url"] += "&v=%d" % int(p.stat().st_mtime)
    return info


@route("POST", r"/branding/logo(2?)")
def api_logo_upload(h, second=""):
    from PIL import Image, ImageOps
    import io
    data = h.body_bytes()
    if not data:
        raise ApiError("الملف فارغ.")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGBA")
            im.thumbnail((1024, 1024))
            config.ensure_dirs()
            target = config.ORG_LOGO2 if second else config.ORG_LOGO
            im.save(target, "PNG", optimize=True)
    except Exception:
        raise ApiError("تعذر قراءة الصورة. استخدم PNG أو JPG.")
    return _org_logo_info(target)


@route("DELETE", r"/branding/logo(2?)")
def api_logo_delete(h, second=""):
    target = config.ORG_LOGO2 if second else config.ORG_LOGO
    if target.is_file():
        target.unlink()
    return {"ok": True}


# ====================================================================== confidentiality (السرية)
@route("POST", "/unlock")
def api_unlock(h):
    d = h.body_json()
    ok = security.unlock(d.get("pin", ""), d.get("user_id"))
    if not ok:
        raise ApiError("الرمز غير صحيح.", 403)
    return {"ok": True}


@route("GET", "/users/login")
def api_users_login(h):
    return security.login_list()


@route("GET", "/users")
def api_users(h):
    return {"users": security.users(), "roles": security.ROLES}


@route("POST", "/users")
def api_users_add(h):
    d = h.body_json()
    return security.add_user(d.get("name", ""), d.get("role", "editor"), d.get("pin", ""))


@route("PUT", r"/users/(\d+)")
def api_users_update(h, uid):
    d = h.body_json()
    return security.update_user(int(uid), d.get("name"), d.get("role"), d.get("pin") or None, d.get("active"))


@route("DELETE", r"/users/(\d+)")
def api_users_delete(h, uid):
    security.delete_user(int(uid))
    return {"ok": True}


@route("POST", "/activity")
def api_activity(h):
    return {"ok": True}   # the dispatcher already recorded the activity


@route("POST", "/lock")
def api_lock(h):
    if not security.has_pin():
        raise ApiError("عيّن رمز قفل أولًا من «الأمان والسرية».")
    security.lock()
    return {"ok": True}


@route("POST", "/security/pin")
def api_set_pin(h):
    d = h.body_json()
    security.set_pin(d.get("pin", ""), d.get("old_pin", ""))
    return {"ok": True}


@route("DELETE", "/security/pin")
def api_remove_pin(h):
    security.remove_pin(h.body_json().get("pin", ""))
    return {"ok": True}


@route("GET", "/security/audit")
def api_audit(h):
    return security.audit_list(int(h.query.get("limit", 300)), h.query.get("q", ""))


@route("POST", "/security/redact")
def api_redact(h):
    kinds = [k for k in (h.query.get("kinds") or "national_id,phone,iban,email").split(",") if k in security.PATTERNS]
    if h.query.get("name"):
        src = _save_upload(h)
        try:
            if src.suffix.lower() != ".docx":
                raise ApiError("يدعم إخفاء البيانات ملفات Word ‏(docx) والنصوص.")
            out = config.OUTPUT_DIR / (src.stem.split("-", 2)[-1] + " (مخفي البيانات).docx")
            config.ensure_dirs()
            counts = security.redact_docx(str(src), str(out), kinds)
        finally:
            try:
                src.unlink()
            except OSError:
                pass
        security.audit("إخفاء بيانات حساسة", out.name)
        return {"file": file_info(out), "counts": counts}
    text, counts = security.redact_text(h.body_json().get("text", ""), kinds)
    return {"text": text, "counts": counts}


@route("GET", "/security/patterns")
def api_patterns(h):
    return {k: v[0] for k, v in security.PATTERNS.items()}


@route("PUT", r"/items/(\d+)/classification")
def api_item_classification(h, item_id):
    cls = h.body_json().get("classification", "")
    if cls not in ("", "عادي", "محدود", "سري", "سري للغاية"):
        raise ApiError("درجة غير صحيحة.")
    db.conn().execute("UPDATE items SET classification=? WHERE id=?", (cls, int(item_id)))
    db.conn().commit()
    security.audit("تغيير درجة السرية", f"#{item_id} ← {cls or 'بدون'}")
    return {"ok": True}


# ====================================================================== glossary (المصطلحات)
@route("GET", "/glossary")
def api_glossary(h):
    return db.list_glossary()


@route("POST", "/glossary")
def api_glossary_add(h):
    d = h.body_json()
    if not (d.get("term") or "").strip() or not (d.get("meaning") or "").strip():
        raise ApiError("المصطلح ومعناه مطلوبان.")
    return {"id": db.add_glossary(d["term"], d["meaning"])}


@route("DELETE", r"/glossary/(\d+)")
def api_glossary_del(h, gid):
    db.delete_glossary(int(gid))
    return {"ok": True}


# ====================================================================== device index (فهرس الجهاز)
@route("GET", "/device/status")
def api_device_status(h):
    st = device_index.status()
    st["suggested"] = device_index.suggested_folders()
    return st


@route("GET", "/device/recent")
def api_device_recent(h):
    return device_index.recent(int(h.query.get("limit", 60)))


@route("POST", "/device/folders")
def api_device_folders(h):
    d = h.body_json()
    folders = list(db.get_setting("device_folders", []) or [])
    if d.get("pick"):
        picked = winsys.pick_files(folder=True)
        if not picked:
            return {"cancelled": True, "folders": folders}
        d["add"] = picked[0]
    if d.get("add"):
        p = str(Path(d["add"]).expanduser())
        if not Path(p).is_dir():
            raise ApiError("المجلد غير موجود: %s" % p)
        low = p.lower()
        rp = Path(p).resolve()
        if any(x in low for x in ("\\windows", "program files", "programdata", "\\appdata")) or rp.parent == rp:
            raise ApiError("لا يُسمح بفهرسة مجلدات النظام أو جذر القرص كاملًا. اختر مجلدات عملك.")
        if p not in folders:
            folders.append(p)
            security.audit("إضافة مجلد للفهرسة", p)
    if d.get("remove") in folders:
        folders.remove(d["remove"])
        security.audit("إزالة مجلد من الفهرسة", d["remove"])
    db.set_setting("device_folders", folders)
    return {"folders": folders}


@route("POST", "/device/scan")
def api_device_scan(h):
    return device_index.start_scan()


@route("POST", "/device/cancel")
def api_device_cancel(h):
    device_index.cancel()
    return {"ok": True}


# ====================================================================== forms (النماذج)
def _save_upload(h, sub="incoming") -> Path:
    name = re.sub(r'[\\/:*?"<>|]+', "_", h.query.get("name") or "file")
    data = h.body_bytes()
    if not data:
        raise ApiError("الملف فارغ.")
    d = config.DATA_DIR / sub
    d.mkdir(parents=True, exist_ok=True)
    p = d / (time.strftime("%Y%m%d-%H%M%S-") + name)
    p.write_bytes(data)
    return p


def _analyze_file(src: Path, use_ai: bool) -> dict:
    docx_path, how = forms.to_docx(src)
    res = forms.analyze(docx_path, use_ai=use_ai)
    res.update(file_path=str(docx_path), source=how, name=src.stem.split("-", 2)[-1] if "-" in src.stem else src.stem)
    if how == "text":
        res["note"] = "حُوّل الملف إلى مستند Word نصي (الترويسة والتنسيق تقريبيان). للحفاظ على الشكل تمامًا استخدم ملف Word الأصلي أو ثبّت Microsoft Word."
    return res


@route("GET", "/forms")
def api_forms(h):
    return {"forms": forms.list_forms(), "word": winsys.word_available()}


@route("POST", "/forms/analyze")
def api_forms_analyze(h):
    src = _save_upload(h)
    try:
        return _analyze_file(src, h.query.get("ai", "1") == "1")
    finally:
        try:
            src.unlink()
        except OSError:
            pass


@route("POST", "/forms/analyze_item")
def api_forms_analyze_item(h):
    d = h.body_json()
    it = db.get_item(int(d.get("item_id", 0)))
    if not it or not it.get("file_path") or not Path(it["file_path"]).is_file():
        raise ApiError("لا يوجد ملف أصلي لهذا العنصر.")
    res = _analyze_file(Path(it["file_path"]), d.get("ai", True))
    res["name"] = it["title"]
    return res


@route("POST", "/forms")
def api_form_save(h):
    d = h.body_json()
    fp = Path(d.get("file_path", ""))
    try:
        fp.resolve().relative_to((config.DATA_DIR / "forms").resolve())
    except ValueError:
        raise ApiError("ملف النموذج غير صالح.")
    if not fp.is_file():
        raise ApiError("ملف النموذج غير موجود.")
    fields = [f for f in d.get("fields", []) if (f.get("value") or "").strip() and (f.get("label") or "").strip()]
    fid = forms.save_form(d.get("name") or "نموذج", str(fp), d.get("text", ""), fields, d.get("tables", []),
                          d.get("category", ""), d.get("source", "docx"))
    return {"id": fid}


@route("GET", r"/forms/(\d+)")
def api_form(h, fid):
    f = forms.get_form(int(fid))
    if not f:
        raise ApiError("غير موجود.", 404)
    f["file"] = file_info(Path(f["file_path"])) if Path(f["file_path"]).is_file() else None
    return f


@route("PUT", r"/forms/(\d+)")
def api_form_update(h, fid):
    d = h.body_json()
    f = forms.get_form(int(fid))
    if not f:
        raise ApiError("غير موجود.", 404)
    forms.save_form(d.get("name", f["name"]), f["file_path"], f["text"], d.get("fields", f["fields"]), d.get("tables", f["tables"]),
                    d.get("category", f["category"]), f["source"], int(fid))
    return {"ok": True}


@route("DELETE", r"/forms/(\d+)")
def api_form_delete(h, fid):
    forms.delete_form(int(fid))
    return {"ok": True}


@route("POST", r"/forms/(\d+)/fill")
def api_form_fill(h, fid):
    d = h.body_json()
    out = forms.fill(int(fid), d.get("values", {}), d.get("tables", {}), d.get("title", ""))
    security.audit("إنشاء معاملة من نموذج", out.name)
    import docx as _docx
    text = forms.doc_text(_docx.Document(str(out)))
    iid = db.add_item(kind="letter", title=out.stem, content=text, source="النماذج", file_path=str(out),
                      original_path=str(out), mime="docx", size=out.stat().st_size)
    res = {"docx": file_info(out), "item": iid}
    if d.get("pdf"):
        try:
            pdf = out.with_suffix(".pdf")
            winsys.word_convert(str(out), str(pdf), "pdf")
            res["pdf"] = file_info(pdf)
        except Exception as e:
            res["pdf_error"] = str(e)
    return res


@route("POST", r"/forms/(\d+)/extract")
def api_form_extract(h, fid):
    if h.query.get("name"):
        src = _save_upload(h)
        return forms.extract_values(int(fid), file_path=str(src), use_ai=h.query.get("ai", "1") == "1")
    d = h.body_json()
    text = d.get("text", "")
    if d.get("item_id"):
        it = db.get_item(int(d["item_id"]))
        if it and it.get("file_path") and Path(it["file_path"]).is_file() and Path(it["file_path"]).suffix.lower() in (".docx", ".xlsx", ".xlsm", ".csv", ".pdf"):
            return forms.extract_values(int(fid), text=(it or {}).get("content", ""), file_path=it["file_path"], use_ai=d.get("ai", True))
        text = (it or {}).get("content", "")
    if not text.strip():
        raise ApiError("لا يوجد نص للاستخراج منه.")
    return forms.extract_values(int(fid), text=text, use_ai=d.get("ai", True))


@route("POST", r"/datasets/(\d+)/import_file")
def api_dataset_import_file(h, ds_id):
    """Fast & exact: rows straight from the tables of a Word / Excel / CSV / PDF file (no model)."""
    ds = db.get_dataset(int(ds_id))
    if not ds:
        raise ApiError("غير موجود.", 404)
    src = _save_upload(h)
    try:
        rows, info = forms.rows_for_columns(src, ds["columns"])
    finally:
        try:
            src.unlink()
        except OSError:
            pass
    if not rows:
        raise ApiError("لم يُعثر على جدول بأعمدة مطابقة في الملف. تأكد أن عناوين الأعمدة مثل: " + "، ".join(ds["columns"]))
    if h.query.get("save", "1") == "1":
        for r in rows:
            db.add_row(int(ds_id), r)
    return {"rows": rows, "count": len(rows), "mapped": info["mapped"]}


# ====================================================================== briefings (إيجاز)
@route("GET", "/briefings")
def api_briefings(h):
    return briefing.list_briefings()


@route("POST", "/briefings")
def api_briefing_new(h):
    d = h.body_json()
    data = briefing.default_data()
    if d.get("title"):
        data["title"] = d["title"]
    data["sections"] = [briefing.new_section("", "pin")]
    return {"id": briefing.save_briefing(data)}


@route("GET", r"/briefings/(\d+)")
def api_briefing(h, bid):
    data = briefing.get_briefing(int(bid))
    if not data:
        raise ApiError("غير موجود.", 404)
    for sec in data.get("sections", []):
        for ph in sec.get("photos", []):
            for key in ("path", "after"):
                if ph.get(key) and Path(ph[key]).is_file():
                    ph[key + "_url"] = file_info(Path(ph[key]))["url"]
    data["icons"] = [{"id": k, "label": briefing.ICON_LABELS[k]} for k in briefing.ICONS]
    return data


@route("PUT", r"/briefings/(\d+)")
def api_briefing_save(h, bid):
    d = h.body_json()
    for sec in d.get("sections", []):
        for ph in sec.get("photos", []):
            for key in ("path_url", "after_url"):
                ph.pop(key, None)
    d.pop("icons", None)
    briefing.save_briefing(d, int(bid))
    return {"ok": True}


@route("DELETE", r"/briefings/(\d+)")
def api_briefing_delete(h, bid):
    briefing.delete_briefing(int(bid))
    return {"ok": True}


@route("POST", r"/briefings/(\d+)/photo")
def api_briefing_photo(h, bid):
    raw = h.body_bytes()
    if not raw:
        raise ApiError("الملف فارغ.")
    try:
        p = briefing.store_photo(int(bid), h.query.get("name", "photo"), raw)
    except Exception:
        raise ApiError("تعذر قراءة الصورة.")
    return {"path": p, "url": file_info(Path(p))["url"]}


@route("POST", r"/briefings/(\d+)/duplicate")
def api_briefing_dup(h, bid):
    return {"id": briefing.duplicate_briefing(int(bid), bool(h.body_json().get("keep_photos")))}


@route("POST", r"/briefings/(\d+)/build")
def api_briefing_build(h, bid):
    fmts = h.body_json().get("formats") or ["pptx", "pdf"]
    res = briefing.build(int(bid), tuple(fmts))
    title = (briefing.get_briefing(int(bid)) or {}).get("title", "إيجاز")
    out = {"slides": res["slides"]}
    for k in ("pptx", "pdf"):
        if k in res:
            remember_output(res[k], title, "إيجاز: " + title)
            out[k] = file_info(res[k])
    return out


@route("POST", "/ping")
def api_ping(h):
    LAST_PING[0] = time.time()
    return {"ok": True}


@route("POST", "/quit")
def api_quit(h):
    threading.Timer(0.5, SHUTDOWN.set).start()
    return {"ok": True}


@route("POST", "/engine/start")
def api_engine_start(h):
    return llm.start()


@route("POST", "/engine/restart")
def api_engine_restart(h):
    return llm.restart()


@route("GET", "/settings")
def api_settings(h):
    return db.all_settings()


@route("POST", "/settings")
def api_settings_save(h):
    data = h.body_json()
    if security.role() != "admin" and set(data) & security.ADMIN_SETTINGS:
        raise ApiError("تغيير إعدادات الأمان للمسؤول فقط.", 403)
    allowed = set(__import__("aik3.seed", fromlist=["x"]).DEFAULT_SETTINGS)
    restart = False
    for k, v in data.items():
        if k in allowed:
            if k in ("ctx_size", "threads", "model_path") and db.get_setting(k) != v:
                restart = True
            db.set_setting(k, v)
    if restart and llm.status()["status"] in ("ready", "starting"):
        llm.restart()
    return db.all_settings()


# ====================================================================== library
@route("GET", "/items")
def api_items(h):
    q = h.query.get("q", "").strip()
    kind = h.query.get("kind", "")
    limit = min(500, int(h.query.get("limit", 100)))
    if q:
        return db.search_items(q, kind, limit)
    return db.list_items(kind, limit, int(h.query.get("offset", 0)))


@route("GET", r"/items/(\d+)")
def api_item(h, item_id):
    it = db.get_item(int(item_id))
    if not it:
        raise ApiError("غير موجود.", 404)
    if it.get("file_path"):
        it["file"] = file_info(Path(it["file_path"]))
    return it


@route("POST", "/items")
def api_item_add(h):
    d = h.body_json()
    if not (d.get("content") or "").strip():
        raise ApiError("المحتوى فارغ.")
    return {"id": ingest.add_note(d.get("title", ""), d["content"], d.get("kind", "note"), d.get("tags", ""), d.get("category", ""))}


@route("PUT", r"/items/(\d+)")
def api_item_update(h, item_id):
    d = h.body_json()
    db.update_item(int(item_id), **{k: v for k, v in d.items() if k in ("title", "content", "tags", "category", "pinned", "kind")})
    return {"ok": True}


@route("DELETE", r"/items/(\d+)")
def api_item_delete(h, item_id):
    it = db.delete_item(int(item_id))
    security.audit("حذف من المكتبة", (it or {}).get("title", ""))
    if it and it.get("file_path"):
        p = Path(it["file_path"])
        try:
            if p.is_file() and config.FILES_DIR.resolve() in p.resolve().parents:
                still = db.conn().execute("SELECT 1 FROM items WHERE file_path=?", (str(p),)).fetchone()
                if not still:
                    p.unlink()
        except OSError:
            pass
    return {"ok": True}


@route("POST", "/open")
def api_open(h):
    p = Path(h.body_json().get("path", ""))
    if not p.exists() or not _allowed_path(p):
        raise ApiError("الملف غير موجود.")
    winsys.open_path(str(p))
    return {"ok": True}


@route("POST", "/reveal")
def api_reveal(h):
    p = Path(h.body_json().get("path", ""))
    if not p.exists():
        raise ApiError("الملف غير موجود.")
    winsys.reveal(str(p))
    return {"ok": True}


@route("GET", "/outputs")
def api_outputs(h):
    config.ensure_dirs()
    files = sorted((p for p in config.OUTPUT_DIR.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{**file_info(p), "size": p.stat().st_size, "mtime": p.stat().st_mtime} for p in files[:300]]


# ====================================================================== import
@route("POST", "/import/upload")
def api_upload(h):
    name = h.query.get("name") or "file"
    data = h.body_bytes()
    if not data:
        raise ApiError("الملف فارغ.")
    security.audit("استيراد ملف", name)
    return ingest.import_bytes(name, data, source=h.query.get("source", "رفع ملف"), tags=h.query.get("tags", ""))


@route("POST", "/import/paths")
def api_import_paths(h):
    d = h.body_json()
    out = []
    for p in d.get("paths", []):
        try:
            if Path(p).is_dir():
                out.append({"job": ingest.start_folder_import(p, d.get("recursive", True), source=d.get("source", "مجلد"))})
            else:
                out.append(ingest.import_file(p, source=d.get("source", "ملف من الجهاز")))
        except Exception as e:
            out.append({"path": p, "error": str(e)})
    return out


@route("POST", "/import/pick")
def api_import_pick(h):
    d = h.body_json()
    paths = winsys.pick_files(multi=True, folder=bool(d.get("folder")))
    if not paths:
        return {"cancelled": True}
    if d.get("folder"):
        return {"job": ingest.start_folder_import(paths[0], True, source="مجلد من الجهاز"), "path": paths[0]}
    res = []
    for p in paths:
        try:
            res.append(ingest.import_file(p, source="ملف من الجهاز"))
        except Exception as e:
            res.append({"path": p, "error": str(e)})
    return {"results": res}


@route("POST", "/import/folder")
def api_import_folder(h):
    d = h.body_json()
    return {"job": ingest.start_folder_import(d["path"], d.get("recursive", True), d.get("exts"), source=d.get("source", "مجلد"))}


@route("GET", r"/jobs/(\w+)")
def api_job(h, job_id):
    j = ingest.job_status(job_id)
    if not j:
        raise ApiError("غير موجود.", 404)
    return j


@route("POST", r"/jobs/(\w+)/cancel")
def api_job_cancel(h, job_id):
    ingest.cancel_job(job_id)
    return {"ok": True}


@route("GET", "/drives")
def api_drives(h):
    return winsys.list_drives()


@route("GET", "/fs")
def api_fs(h):
    return winsys.list_dir(h.query.get("path", str(Path.home())))


# ====================================================================== scanner & OCR
@route("POST", "/scan")
def api_scan(h):
    d = h.body_json()
    p = Path(winsys.scan(d.get("device", "scanner"), d.get("color", "color")))
    return file_info(p)


@route("POST", "/scan/finish")
def api_scan_finish(h):
    d = h.body_json()
    paths = [p for p in d.get("paths", []) if Path(p).is_file()]
    if not paths:
        raise ApiError("لا توجد صفحات ممسوحة.")
    return ingest.scan_to_library(paths, d.get("title", ""), d.get("pdf", True))


@route("GET", "/scan/devices")
def api_scan_devices(h):
    return winsys.list_wia_devices()


@route("GET", "/ocr/langs")
def api_ocr_langs(h):
    return winsys.ocr_languages()


@route("POST", "/ocr/install")
def api_ocr_install(h):
    return {"message": winsys.install_arabic_ocr()}


@route("GET", "/ocr/status")
def api_ocr_status(h):
    return ocr.status()


@route("POST", "/ocr/text")
def api_ocr_text(h):
    """Raw image/PDF upload -> extracted text (engine=auto|tesseract|windows, clean=1 for black/white)."""
    name = h.query.get("name") or "image.png"
    data = h.body_bytes()
    if not data:
        raise ApiError("الملف فارغ.")
    ext = Path(name).suffix.lower()
    if ext not in ocr.IMAGE_EXT | {".pdf"}:
        raise ApiError("اختر صورة (PNG أو JPG …) أو ملف PDF.")
    config.SCANS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.SCANS_DIR / ("ocr-" + secrets.token_hex(6) + ext)
    tmp.write_bytes(data)
    t0 = time.time()
    try:
        r = ocr.ocr_file(tmp, h.query.get("engine", "auto"), binarize=h.query.get("clean") == "1", max_pages=60)
    finally:
        tmp.unlink(missing_ok=True)
    r["seconds"] = round(time.time() - t0, 1)
    r["chars"] = len(r["text"])
    security.audit("استخراج نص من صورة", "%s (%d حرف)" % (name, r["chars"]))
    return r


@route("POST", "/ocr")
def api_ocr(h):
    p = h.body_json().get("path", "")
    text, lang = winsys.ocr_images([p])
    return {"text": text, "lang": lang}


# ====================================================================== chat
@route("GET", "/chats")
def api_chats(h):
    return db.list_chats()


@route("POST", "/chats")
def api_chat_new(h):
    return {"id": db.create_chat()}


@route("GET", r"/chats/(\d+)")
def api_chat(h, cid):
    return {"messages": db.chat_messages(int(cid))}


@route("DELETE", r"/chats/(\d+)")
def api_chat_delete(h, cid):
    db.delete_chat(int(cid))
    return {"ok": True}


def _make_output(fmt: str, title: str, text: str) -> Path:
    if fmt == "docx":
        return office.make_docx(title, text)
    if fmt == "letter":
        return office.make_letter_docx(title, text)
    if fmt == "pptx":
        try:
            deck = assistant.slides_from(text)
            deck["title"] = deck.get("title") or title
        except Exception:
            deck = office.deck_from_markdown(title, text)
        return office.make_pptx(deck)
    if fmt == "pptx_direct":
        return office.make_pptx(office.deck_from_markdown(title, text))
    if fmt == "xlsx":
        tbl = office.table_from_markdown(text)
        if tbl:
            cols, rows = tbl
        else:
            data = assistant.table_from(text)
            cols, rows = data["columns"], data["rows"]
            title = data.get("title") or title
        return office.make_xlsx(title, cols, rows)
    raise ApiError("صيغة غير معروفة.")


@route("POST", r"/chats/(\d+)/send")
def api_chat_send(h, cid):
    cid = int(cid)
    d = h.body_json()
    text = (d.get("text") or "").strip()
    if not text:
        raise ApiError("الرسالة فارغة.")
    cmd, rest = assistant.parse_command(text)
    h.sse_start()
    if not db.chat_messages(cid):
        db.rename_chat(cid, assistant.chat_title(rest or text))
    db.add_message(cid, "user", text)

    if cmd == "remember":
        fid = db.add_fact(rest)
        msg = "تم الحفظ في الذاكرة الدائمة: «%s»" % rest
        mid = db.add_message(cid, "assistant", msg)
        h.sse("token", {"t": msg})
        h.sse("done", {"id": mid, "fact": fid})
        return
    if cmd == "search":
        hits = db.search_items(rest, limit=10)
        lines = ["نتائج البحث عن «%s»:" % rest] + ["- **%s** (%s): %s" % (x["title"], x["kind"], (x.get("snippet") or "")[:160].replace("\n", " ")) for x in hits]
        msg = "\n".join(lines) if hits else "لا توجد نتائج في المكتبة."
        mid = db.add_message(cid, "assistant", msg, {"hits": [x["id"] for x in hits]})
        h.sse("token", {"t": msg})
        h.sse("done", {"id": mid})
        return
    if cmd == "save":
        iid = ingest.add_note(rest[:60], rest)
        msg = "حُفظت الملاحظة في المكتبة."
        mid = db.add_message(cid, "assistant", msg)
        h.sse("token", {"t": msg})
        h.sse("done", {"id": mid, "item": iid})
        return

    if cmd == "open" or (not cmd and assistant.detect_open(text)):
        q = rest if cmd else text
        hits = db.search_items(db.expand_query(q), limit=8)
        files = []
        for x in hits:
            fp = x.get("file_path") or ""
            if fp and Path(fp).is_file():
                fi = file_info(Path(fp))
                fi["title"] = x["title"]
                files.append(fi)
        msg = ("وجدت %d ملفًا مطابقًا لـ «%s»:" % (len(files), q)) if files else "لم أجد ملفًا مطابقًا لـ «%s» في المكتبة وفهرس الجهاز." % q
        mid = db.add_message(cid, "assistant", msg, {"files": [f["path"] for f in files]})
        h.sse("token", {"t": msg})
        h.sse("done", {"id": mid, "files": files})
        return

    intent = cmd if cmd in ("word", "pptx", "xlsx", "image") else assistant.detect_intent(text)
    query = rest if cmd else text
    strict = bool(d.get("strict", db.get_setting("strict_mode", True))) and d.get("use_library", True) and intent is None
    try:
        if intent == "image":
            h.sse("status", {"t": "يصمم الصورة…"})
            spec = assistant.design_from(query)
            out = imaging.make_design(spec, d.get("size", "square"))
            remember_output(out, spec.get("title", "تصميم"), json.dumps(spec, ensure_ascii=False), kind="image")
            msg = "صممت لك الصورة: **%s**" % spec.get("title", "")
            mid = db.add_message(cid, "assistant", msg, {"file": str(out)})
            h.sse("token", {"t": msg})
            h.sse("done", {"id": mid, "file": file_info(out)})
            return
        msgs, sources = assistant.build_chat(cid, query, d.get("use_library", True), d.get("item_ids"), intent, strict=strict)
        h.sse("meta", {"sources": [{"id": s["id"], "title": s["title"]} for s in sources], "intent": intent, "strict": strict})
        if strict and not sources and assistant.looks_like_question(query):
            # nothing in the user's files: say so instead of letting the model guess
            msg = ("لم أجد في الملفات المفهرسة ما يجيب عن ذلك، لذلك لن أخمّن إجابة.\n\n"
                   "- أضف المستندات المتعلقة من «الإدخال والمسح» أو فعّل «فهرس الجهاز» لمجلداتك.\n"
                   "- أو أوقف «المرجع الصارم» من شريط الكتابة لطلب صياغة أو رأي عام.")
            mid = db.add_message(cid, "assistant", msg, {"strict": True, "no_source": True})
            h.sse("token", {"t": msg})
            h.sse("done", {"id": mid, "verify": {"ok": True, "checked": 0, "unverified": [], "no_source": True}})
            return
        full = []
        gen = llm.stream(msgs, max_tokens=int(d.get("max_tokens", 2048)), temperature=0.1 if strict else None)
        try:
            for piece in gen:
                full.append(piece)
                h.sse("token", {"t": piece})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # the user pressed «stop» (or closed the window): keep what was written so far
            gen.close()
            partial = "".join(full).strip()
            if partial:
                db.add_message(cid, "assistant", partial, {"stopped": True, "sources": [{"id": s["id"], "title": s["title"]} for s in sources]})
            return
        answer = "".join(full).strip()
        allowed = [s["text"] for s in sources] + [query, assistant.org_block(), "\n".join(f["text"] for f in db.list_facts()),
                   "\n".join(m["content"] for m in db.chat_messages(cid)[-8:] if m["role"] == "user"),
                   time.strftime("%Y/%m/%d"), time.strftime("%Y")]
        check = verify.check(answer, *allowed)
        meta = {"sources": [{"id": s["id"], "title": s["title"]} for s in sources], "intent": intent, "verify": check, "strict": strict}
        out = None
        if intent in ("word", "pptx", "xlsx"):
            h.sse("status", {"t": "يجهز الملف…"})
            title = assistant.chat_title(query).rstrip("…")
            fmt = {"word": "docx", "pptx": "pptx_direct", "xlsx": "xlsx"}[intent]
            try:
                out = _make_output(fmt, title, answer)
                remember_output(out, title, answer)
                meta["file"] = str(out)
            except Exception as e:
                meta["file_error"] = str(e)
        mid = db.add_message(cid, "assistant", answer, meta)
        h.sse("done", {"id": mid, "file": file_info(out) if out else None, "file_error": meta.get("file_error"), "verify": check})
    except Exception as e:
        h.sse("error", {"error": str(e)})


@route("POST", "/export")
def api_export(h):
    d = h.body_json()
    text = d.get("text", "")
    if not text.strip():
        raise ApiError("لا يوجد نص للتصدير.")
    title = d.get("title") or "مستند"
    out = _make_output(d.get("format", "docx"), title, text)
    remember_output(out, title, text)
    return file_info(out)


# ====================================================================== learning & memory
@route("POST", "/approve")
def api_approve(h):
    d = h.body_json()
    if not d.get("output", "").strip():
        raise ApiError("لا يوجد نص.")
    return {"id": db.add_example(d.get("category", "chat"), d.get("instruction", ""), d["output"], int(d.get("rating", 5)))}


@route("GET", "/examples")
def api_examples(h):
    return db.list_examples(h.query.get("category", ""))


@route("GET", "/examples/categories")
def api_example_cats(h):
    return db.example_categories()


@route("DELETE", r"/examples/(\d+)")
def api_example_delete(h, ex_id):
    db.delete_example(int(ex_id))
    return {"ok": True}


@route("POST", "/examples/import")
def api_examples_import(h):
    """Turn existing library items (e.g. old letters) into learning examples."""
    d = h.body_json()
    n = 0
    for iid in d.get("item_ids", []):
        it = db.get_item(int(iid))
        if it and it["content"].strip():
            db.add_example(d.get("category", "letter"), it["title"], it["content"][:6000], 5)
            n += 1
    return {"added": n}


@route("GET", "/facts")
def api_facts(h):
    return db.list_facts()


@route("POST", "/facts")
def api_fact_add(h):
    t = (h.body_json().get("text") or "").strip()
    if not t:
        raise ApiError("النص فارغ.")
    return {"id": db.add_fact(t)}


@route("DELETE", r"/facts/(\d+)")
def api_fact_delete(h, fid):
    db.delete_fact(int(fid))
    return {"ok": True}


# ====================================================================== letters & transactions
@route("GET", "/templates")
def api_templates(h):
    return db.list_templates()


@route("POST", "/templates")
def api_template_save(h):
    d = h.body_json()
    if not d.get("name"):
        raise ApiError("اسم القالب مطلوب.")
    tid = db.save_template(d["name"], d.get("category", "letter"), d.get("description", ""), d.get("body", ""),
                           [f for f in d.get("fields", []) if str(f).strip()], d.get("id"))
    return {"id": tid}


@route("DELETE", r"/templates/(\d+)")
def api_template_delete(h, tid):
    db.delete_template(int(tid))
    return {"ok": True}


@route("POST", "/letters/draft")
def api_letter_draft(h):
    d = h.body_json()
    t = db.get_template(int(d.get("template_id", 0)))
    if not t:
        raise ApiError("اختر قالبًا.")
    msgs, examples, data = assistant.letter_messages(t, d.get("fields", {}), d.get("notes", ""), d.get("tone", "رسمي"), d.get("length", "متوسط"))
    h.sse_start()
    h.sse("meta", {"examples": len(examples), "instruction": data})
    try:
        full = []
        for piece in llm.stream(msgs, max_tokens=1800, temperature=0.25):
            full.append(piece)
            h.sse("token", {"t": piece})
        military = t.get("category") == "military" or db.get_setting("correspondence_style") == "military"
        draft = assistant.clean_draft("".join(full), t.get("doc_type") or "letter", military)
        fields = d.get("fields", {}) or {}
        check = verify.check(draft, data, assistant.org_block(), "\n".join(str(v) for v in fields.values()),
                             time.strftime("%Y/%m/%d"))
        check["missing"] = verify.missing_values(draft, fields if t.get("doc_type") != "record" else
                                                 {k: v for k, v in fields.items() if k in ("اليوم", "التاريخ (هجري)")})
        h.sse("done", {"text": draft, "verify": check})
    except Exception as e:
        h.sse("error", {"error": str(e)})


@route("POST", "/text/improve")
def api_improve(h):
    d = h.body_json()
    msgs = assistant.improve_messages(d.get("text", ""), d.get("instruction", "حسّن الصياغة"))
    h.sse_start()
    try:
        for piece in llm.stream(msgs, max_tokens=2000):
            h.sse("token", {"t": piece})
        h.sse("done", {})
    except Exception as e:
        h.sse("error", {"error": str(e)})


@route("POST", "/letters/save")
def api_letter_save(h):
    d = h.body_json()
    text = d.get("text", "")
    title = d.get("title") or "خطاب"
    security.audit("حفظ خطاب", title)
    iid = db.add_item(kind="letter", title=title, content=text, source="الخطابات", category=d.get("template", ""),
                      size=len(text.encode("utf-8")))
    out = None
    fields = d.get("fields") or {}
    doc_type = d.get("doc_type") or "letter"
    if d.get("docx", True):
        if doc_type == "record":
            out = office.make_record_docx(d.get("template") or "محضر", fields, text, d.get("date", ""))
        else:
            out = office.make_letter_docx(title, text, d.get("ref", ""), d.get("date", ""), d.get("attachments", ""),
                                          d.get("classification", ""), fields=fields, doc_type=doc_type,
                                          cc=d.get("cc", ""))
        db.update_item(iid, file_path=str(out), original_path=str(out))
    if d.get("approve"):
        db.add_example("letter:" + d.get("template", "عام"), d.get("instruction", ""), text, 5)
    return {"id": iid, "file": file_info(out) if out else None}


@route("POST", r"/items/(\d+)/ask")
def api_item_ask(h, item_id):
    it = db.get_item(int(item_id))
    if not it:
        raise ApiError("غير موجود.", 404)
    msgs = assistant.summarize_messages(it["title"], it["content"], h.body_json().get("mode", "summary"))
    h.sse_start()
    try:
        for piece in llm.stream(msgs, max_tokens=1500):
            h.sse("token", {"t": piece})
        h.sse("done", {})
    except Exception as e:
        h.sse("error", {"error": str(e)})


# ====================================================================== documents studio
@route("POST", "/docs/slides")
def api_slides(h):
    d = h.body_json()
    text = d.get("text", "")
    if d.get("use_ai", True):
        deck = assistant.slides_from(text, int(d.get("n", 6)))
    else:
        deck = office.deck_from_markdown(d.get("title", "عرض"), text)
    if d.get("title"):
        deck["title"] = d["title"]
    out = office.make_pptx(deck, d.get("accent", "1F4E79"), d.get("accent2", "2E8B9A"))
    remember_output(out, deck.get("title", "عرض"), json.dumps(deck, ensure_ascii=False))
    return {**file_info(out), "deck": deck}


@route("POST", "/docs/table")
def api_table(h):
    d = h.body_json()
    if d.get("columns") is not None:
        out = office.make_xlsx(d.get("title", "جدول"), d["columns"], d.get("rows", []))
        remember_output(out, d.get("title", "جدول"), "\n".join("\t".join(map(str, r)) for r in [d["columns"]] + d.get("rows", [])))
        return file_info(out)
    return assistant.table_from(d.get("text", ""))


@route("POST", "/docs/word")
def api_word(h):
    d = h.body_json()
    out = office.make_docx(d.get("title", "مستند"), d.get("text", ""), d.get("accent", "1F4E79"))
    remember_output(out, d.get("title", "مستند"), d.get("text", ""))
    return file_info(out)


@route("POST", "/docs/write")
def api_docs_write(h):
    """Free writing assistant: streams text for a requested document."""
    d = h.body_json()
    sys = assistant.system_prompt("اكتب مستندًا منظمًا بعناوين (#) وبنود (-) حسب الطلب، جاهزًا للحفظ في وورد، دون مقدمات أو أسئلة.")
    msgs = [{"role": "system", "content": sys}, {"role": "user", "content": d.get("prompt", "")}]
    h.sse_start()
    try:
        for piece in llm.stream(msgs, max_tokens=2500):
            h.sse("token", {"t": piece})
        h.sse("done", {})
    except Exception as e:
        h.sse("error", {"error": str(e)})


# ====================================================================== data entry
@route("GET", "/datasets")
def api_datasets(h):
    return db.list_datasets()


@route("POST", "/datasets")
def api_dataset_save(h):
    d = h.body_json()
    if not d.get("name") or not d.get("columns"):
        raise ApiError("الاسم والأعمدة مطلوبة.")
    return {"id": db.save_dataset(d["name"], d["columns"], d.get("instructions", ""), d.get("id"))}


@route("GET", r"/datasets/(\d+)")
def api_dataset(h, ds_id):
    ds = db.get_dataset(int(ds_id))
    if not ds:
        raise ApiError("غير موجود.", 404)
    return ds


@route("DELETE", r"/datasets/(\d+)")
def api_dataset_delete(h, ds_id):
    db.delete_dataset(int(ds_id))
    return {"ok": True}


@route("POST", r"/datasets/(\d+)/extract")
def api_dataset_extract(h, ds_id):
    ds = db.get_dataset(int(ds_id))
    d = h.body_json()
    text = d.get("text", "")
    if d.get("item_id"):
        it = db.get_item(int(d["item_id"]))
        text = (it or {}).get("content", "")
    if not text.strip():
        raise ApiError("لا يوجد نص لاستخراج البيانات منه.")
    return {"rows": assistant.extract_rows(ds, text), "source_text": text[:8000]}


@route("POST", r"/datasets/(\d+)/rows")
def api_rows_add(h, ds_id):
    ds_id = int(ds_id)
    d = h.body_json()
    ids = [db.add_row(ds_id, r, d.get("source_item")) for r in d.get("rows", [])]
    if d.get("learn") and d.get("source_text") and d.get("rows"):
        # the corrected rows become a training example for this dataset
        db.add_example("data:%d" % ds_id, d["source_text"][:3000], json.dumps({"rows": d["rows"]}, ensure_ascii=False), 5)
    return {"ids": ids}


@route("PUT", r"/rows/(\d+)")
def api_row_update(h, row_id):
    db.update_row(int(row_id), h.body_json().get("data", {}))
    return {"ok": True}


@route("DELETE", r"/rows/(\d+)")
def api_row_delete(h, row_id):
    db.delete_row(int(row_id))
    return {"ok": True}


@route("POST", r"/datasets/(\d+)/export_docx")
def api_dataset_export_docx(h, ds_id):
    ds = db.get_dataset(int(ds_id))
    d = h.body_json()
    cols = ds["columns"]
    rows = [[r["data"].get(c, "") for c in cols] for r in ds["rows"]]
    out = office.make_list_docx(d.get("title") or ds["name"], cols, rows, add_index=d.get("index", True))
    remember_output(out, d.get("title") or ds["name"], "\n".join("\t".join(map(str, r)) for r in [cols] + rows))
    return file_info(out)


@route("POST", r"/datasets/(\d+)/export")
def api_dataset_export(h, ds_id):
    ds = db.get_dataset(int(ds_id))
    cols = ds["columns"]
    rows = [[r["data"].get(c, "") for c in cols] for r in ds["rows"]]
    out = office.make_xlsx(ds["name"], cols, rows, sheet=ds["name"])
    return file_info(out)


# ====================================================================== images
@route("POST", "/images/upload")
def api_image_upload(h):
    name = re.sub(r'[\\/:*?"<>|]+', "_", h.query.get("name") or "image.png")
    up = config.DATA_DIR / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    p = up / (time.strftime("%Y%m%d-%H%M%S-") + name)
    p.write_bytes(h.body_bytes())
    return file_info(p)


@route("GET", "/images/sizes")
def api_image_sizes(h):
    return {k: {"w": v[0], "h": v[1], "label": v[2]} for k, v in imaging.SIZES.items()}


@route("POST", "/images/design")
def api_design(h):
    d = h.body_json()
    spec = d.get("spec") or {}
    if d.get("prompt"):
        ai = assistant.design_from(d["prompt"])
        spec = {**ai, **{k: v for k, v in spec.items() if v}}
    if not spec.get("title"):
        raise ApiError("اكتب وصفًا أو عنوانًا للتصميم.")
    out = imaging.make_design(spec, d.get("size", "square"), d.get("background", ""), d.get("logo", ""))
    remember_output(out, spec.get("title", "تصميم"), json.dumps(spec, ensure_ascii=False), kind="image")
    return {**file_info(out), "spec": spec}


@route("POST", "/images/chart")
def api_chart(h):
    d = h.body_json()
    vals = []
    for v in d.get("values", []):
        try:
            vals.append(float(str(v).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")).replace(",", "")))
        except ValueError:
            vals.append(0.0)
    out = imaging.make_chart(d.get("kind", "bar"), d.get("title", ""), d.get("labels", []), vals)
    remember_output(out, d.get("title") or "رسم بياني", json.dumps(d, ensure_ascii=False), kind="image")
    return file_info(out)


@route("POST", "/images/process")
def api_image_process(h):
    d = h.body_json()
    p = Path(d.get("path", ""))
    if not p.is_file():
        raise ApiError("الصورة غير موجودة.")
    out = imaging.process_image(str(p), d.get("op", "resize"), d.get("params", {}))
    return file_info(out)


@route("POST", "/images/pdf")
def api_images_pdf(h):
    d = h.body_json()
    out = imaging.images_to_pdf(d.get("paths", []), d.get("title", "صور"))
    remember_output(out, d.get("title", "صور"))
    return file_info(out)


@route("POST", "/images/generate")
def api_sd(h):
    d = h.body_json()
    out = imaging.sd_generate(d.get("prompt", ""), d.get("negative", ""), int(d.get("steps", 20)))
    remember_output(out, d.get("prompt", "صورة")[:60], d.get("prompt", ""), kind="image")
    return file_info(out)


# ====================================================================== network isolation
@route("GET", "/network/status")
def api_network_status(h):
    return netguard.status()


@route("POST", "/network/check")
def api_network_check(h):
    return netguard.check()


@route("POST", "/network/policy")
def api_network_policy(h):
    d = h.body_json()
    pol = d.get("policy")
    if pol not in ("block", "allow"):
        raise ApiError("قيمة غير صالحة.")
    if security.has_pin() and not security.check_pin(str(d.get("pin", ""))):
        raise ApiError("رمز القفل غير صحيح.", 403)
    if pol == "allow" and not security.has_pin():
        raise ApiError("لتعطيل الحظر عند الاتصال بالشبكة يجب أولًا تعيين رمز قفل من صفحة الأمان والسرية.", 403)
    db.set_setting("network_policy", pol)
    security.audit("تغيير سياسة الشبكة", "حظر عند الاتصال" if pol == "block" else "السماح مع الاتصال")
    return netguard.check()


# ====================================================================== data encryption (Windows EFS)
@route("GET", "/security/encryption")
def api_encryption_status(h):
    return security.encryption_status()


@route("POST", "/security/encryption")
def api_encryption_set(h):
    d = h.body_json()
    if security.has_pin() and not security.check_pin(str(d.get("pin", ""))):
        raise ApiError("رمز القفل غير صحيح.", 403)
    return security.request_encryption(bool(d.get("enable", True)))


# ====================================================================== voice
@route("GET", "/voice/status")
def api_voice_status(h):
    return voice.status()


@route("POST", "/voice/transcribe")
def api_voice_transcribe(h):
    data = h.body_bytes()
    try:
        res = voice.transcribe(data, h.query.get("lang", "ar"))
    except RuntimeError as e:
        raise ApiError(str(e), 503)
    if h.query.get("save") and res["text"]:
        title = h.query.get("title") or ("تفريغ صوتي " + time.strftime("%Y-%m-%d %H:%M"))
        res["item_id"] = ingest.add_note(title, res["text"], kind="audio", source="تفريغ صوتي")
        security.audit("تفريغ تسجيل صوتي", title)
    return res


# ====================================================================== file recognition
def _recognize_tmp(name: str, data: bytes, use_ai: bool) -> dict:
    tmpdir = config.DATA_DIR / "incoming"
    tmpdir.mkdir(parents=True, exist_ok=True)
    tmp = tmpdir / ("rec-" + secrets.token_hex(4) + Path(name).suffix.lower())
    tmp.write_bytes(data)
    try:
        info = recognize.recognize(tmp, use_ai)
    finally:
        tmp.unlink(missing_ok=True)
    info.update(path="", name=Path(name).name)
    info["suggested_folder"] = info["doc_type"] or recognize.KINDS.get(Path(name).suffix.lower(), "ملفات")
    return info


@route("POST", "/recognize/upload")
def api_recognize_upload(h):
    name = h.query.get("name") or "file"
    data = h.body_bytes()
    if not data:
        raise ApiError("الملف فارغ.")
    return _recognize_tmp(name, data, h.query.get("ai", "1") != "0")


@route("POST", "/recognize/path")
def api_recognize_path(h):
    d = h.body_json()
    if d.get("pick"):
        picked = winsys.pick_files(multi=False)
        if not picked:
            return {"cancelled": True}
        d["path"] = picked[0]
    p = Path(d.get("path") or "")
    if not p.is_file():
        raise ApiError("الملف غير موجود.")
    return recognize.recognize(p, d.get("ai", True))


@route("POST", r"/recognize/item/(\d+)")
def api_recognize_item(h, iid):
    it = db.get_item(int(iid))
    if not it:
        raise ApiError("غير موجود.", 404)
    p = Path(it.get("file_path") or it.get("original_path") or "")
    if p.is_file():
        info = recognize.recognize(p, h.body_json().get("ai", True), text=it["content"])
    else:
        tmp = config.DATA_DIR / "incoming" / ("rec-" + secrets.token_hex(4) + ".txt")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(it["content"], "utf-8")
        try:
            info = recognize.recognize(tmp, h.body_json().get("ai", True), text=it["content"])
        finally:
            tmp.unlink(missing_ok=True)
        info.update(name=it["title"], kind="عنصر في المكتبة", path="")
    return info


@route("POST", "/recognize/rename")
def api_recognize_rename(h):
    """Rename a file on disk to the suggested (or edited) name, in the same folder."""
    d = h.body_json()
    p = Path(d.get("path") or "")
    if not p.is_file():
        raise ApiError("الملف غير موجود.")
    organize.check_folder(str(p.parent))
    new = recognize.safe_name(d.get("name") or "", 120)
    if not new:
        raise ApiError("اكتب الاسم الجديد.")
    dst = organize._unique(p.with_name(new + p.suffix))
    p.rename(dst)
    organize._repoint(str(p), str(dst))
    db.conn().commit()
    security.audit("إعادة تسمية ملف", "%s ← %s" % (dst.name, p.name))
    return {"path": str(dst), "name": dst.name}


# ====================================================================== rephrasing
@route("GET", "/rephrase/modes")
def api_rephrase_modes(h):
    return [{"id": k, "title": v[0]} for k, v in assistant.REPHRASE_MODES.items()]


@route("POST", "/rephrase")
def api_rephrase(h):
    d = h.body_json()
    text = (d.get("text") or "").strip()
    if not text:
        raise ApiError("اكتب النص المراد صياغته.")
    if len(text) > 12000:
        raise ApiError("النص طويل جدًا؛ قسّمه إلى أجزاء.")
    mode = d.get("mode", "formal")
    msgs = assistant.rephrase_messages(text, mode, d.get("extra", ""))
    h.sse_start()
    try:
        full = []
        for piece in llm.stream(msgs, max_tokens=min(3000, 400 + len(text)), temperature=0.2 if mode != "options" else 0.6):
            full.append(piece)
            h.sse("token", {"t": piece})
        out = re.sub(r"\*\*|__", "", "".join(full)).strip()
        keep = assistant.protected_values(text) if mode not in ("concise", "options") else {}
        missing = verify.missing_values(out, keep)
        if missing:   # one corrective pass: the numbers and dates must survive verbatim
            h.sse("status", {"t": "تصحيح: إعادة الأرقام والتواريخ كما وردت…"})
            fix = msgs + [{"role": "assistant", "content": out},
                          {"role": "user", "content": "النص الناتج أسقط أو غيّر هذه القيم: %s. أعد الصياغة نفسها مع كتابة كل قيمة "
                                                      "منها بالأرقام حرفيًا كما في النص الأصلي، دون أي إضافة." % "، ".join(keep.values())}]
            out2 = re.sub(r"\*\*|__", "", llm.complete(fix, max_tokens=min(3000, 400 + len(text)), temperature=0.1)).strip()
            if out2 and len(verify.missing_values(out2, keep)) < len(missing):
                out = out2
        out = assistant.restore_digits(out, keep)
        check = verify.check(out, text, assistant.org_block())
        check["missing"] = verify.missing_values(out, keep)
        h.sse("done", {"text": out, "verify": check})
    except Exception as e:
        h.sse("error", {"error": str(e)})


# ====================================================================== organize files
@route("POST", "/organize/pick")
def api_organize_pick(h):
    picked = winsys.pick_files(folder=True)
    return {"path": picked[0] if picked else ""}


@route("POST", "/organize/plan")
def api_organize_plan(h):
    d = h.body_json()
    return organize.plan(d.get("folder", ""), d.get("by", "type"), bool(d.get("rename")), bool(d.get("recursive")))


@route("POST", "/organize/apply")
def api_organize_apply(h):
    d = h.body_json()
    return organize.apply(d.get("plan_id", ""), d.get("only"))


@route("POST", "/organize/undo")
def api_organize_undo(h):
    return organize.undo(h.body_json().get("batch", ""))


@route("GET", "/organize/history")
def api_organize_history(h):
    return organize.history()


# ====================================================================== backup / restore
@route("POST", "/backup")
def api_backup(h):
    d = h.body_json()
    password = (d.get("password") or "").strip()
    if password and len(password) < 6:
        raise ApiError("كلمة المرور قصيرة (6 أحرف على الأقل).")
    out = backup.create(password, bool(d.get("include_models")))
    security.audit("نسخة احتياطية" + (" محمية بكلمة مرور" if password else ""))
    return file_info(out)


@route("POST", "/restore")
def api_restore(h):
    """Body: the backup file bytes, or JSON {path} from the file picker. Password in X-Backup-Password (url-encoded)."""
    password = urllib.parse.unquote(h.headers.get("X-Backup-Password") or "")
    if (h.headers.get("Content-Type") or "").startswith("application/json"):
        p = Path((h.body_json().get("path") or "").strip())
        if not p.is_file():
            raise ApiError("الملف غير موجود.")
        blob = p.read_bytes()
    else:
        blob = h.body_bytes()
    try:
        manifest = backup.stage(blob, password)
    except PermissionError as e:
        raise ApiError(str(e), 401)
    except ValueError as e:
        raise ApiError(str(e))
    security.audit("تجهيز استعادة نسخة احتياطية")
    return {"ok": True, "pending": True, "version": manifest.get("version"), "created": manifest.get("created"),
            "message": "جُهّزت الاستعادة. أعد تشغيل التطبيق لتطبيقها؛ ستُحفظ بياناتك الحالية في مجلد before-restore."}


@route("POST", "/restore/pick")
def api_restore_pick(h):
    files = winsys.pick_files(multi=False, kind="backup")
    return {"path": files[0] if files else ""}


@route("DELETE", "/restore")
def api_restore_cancel(h):
    p = config.DATA_DIR / backup.PENDING
    if p.exists():
        p.unlink()
    return {"ok": True}


# ====================================================================== reports
@route("GET", "/reports")
def api_reports(h):
    q = h.query
    try:
        return reports.compute(q.get("period", "week"), q.get("start", ""), q.get("end", ""))
    except ValueError:
        raise ApiError("تاريخ غير صالح.")


@route("POST", "/reports/build")
def api_reports_build(h):
    d = h.body_json()
    try:
        r = reports.build(d.get("period", "week"), d.get("start", ""), d.get("end", ""),
                          tuple(d.get("formats") or ("docx", "pdf")))
    except ValueError:
        raise ApiError("تاريخ غير صالح.")
    security.audit("تقرير إنجاز", r["report"]["label"])
    files = {k: file_info(v) for k, v in r["files"].items()}
    for v in r["files"].values():
        remember_output(v, v.stem, "\n".join(reports._summary_lines(r["report"])))
    return {"files": files, "label": r["report"]["label"]}


# ====================================================================== transfer kit
@route("GET", "/transfer/status")
def api_transfer_status(h):
    return transfer.status()


@route("POST", "/transfer/kit")
def api_transfer_kit(h):
    d = h.body_json()
    try:
        st = transfer.start(d.get("password") or "", bool(d.get("program", True)))
    except ValueError as e:
        raise ApiError(str(e))
    security.audit("إنشاء حزمة نقل", "مع البرنامج" if st.get("program") else "البيانات فقط")
    return st


@route("POST", "/transfer/import")
def api_transfer_import(h):
    try:
        m = transfer.import_incoming(h.body_json().get("password") or "")
    except PermissionError as e:
        raise ApiError(str(e), 401)
    except ValueError as e:
        raise ApiError(str(e))
    security.audit("استيراد بيانات منقولة")
    return {"ok": True, "version": m.get("version"),
            "message": "تم التحقق من البيانات المنقولة. أعد تشغيل التطبيق لتطبيقها."}


@route("DELETE", "/transfer/incoming")
def api_transfer_discard(h):
    transfer.discard_incoming()
    return {"ok": True}


# ====================================================================== models
@route("GET", "/models")
def api_models(h):
    return models.info()


@route("POST", "/models/pick")
def api_models_pick(h):
    files = winsys.pick_files(multi=False, kind="model")
    return {"path": files[0] if files else ""}


@route("POST", "/models/select")
def api_models_select(h):
    path = h.body_json().get("path", "")
    try:
        st = models.select(path)
    except (FileNotFoundError, ValueError) as e:
        raise ApiError(str(e))
    security.audit("تغيير النموذج", path or "النموذج المرفق")
    return {"engine": st, "current": str(llm.model_path() or "")}


@route("POST", "/models/benchmark")
def api_models_benchmark(h):
    try:
        return models.benchmark()
    except RuntimeError as e:
        raise ApiError(str(e), 503)


# ====================================================================== server lifecycle
def serve(port: int = 0) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd
