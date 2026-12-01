"""SQLite storage: library items, learning examples, templates, chats, datasets, memory."""
import json
import sqlite3
import threading
import time

from . import config
from .textnorm import fts_query, index_text

_local = threading.local()
_init_lock = threading.Lock()
_fts_ok = True

SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL DEFAULT 'document',
  title TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  file_path TEXT NOT NULL DEFAULT '',
  original_path TEXT NOT NULL DEFAULT '',
  mime TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  size INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL DEFAULT '',
  pinned INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS items_kind ON items(kind);
CREATE INDEX IF NOT EXISTS items_sha ON items(sha256);
CREATE TABLE IF NOT EXISTS examples(
  id INTEGER PRIMARY KEY,
  category TEXT NOT NULL,
  instruction TEXT NOT NULL DEFAULT '',
  output TEXT NOT NULL,
  rating INTEGER NOT NULL DEFAULT 5,
  uses INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS examples_cat ON examples(category);
CREATE TABLE IF NOT EXISTS templates(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  fields TEXT NOT NULL DEFAULT '[]',
  builtin INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL DEFAULT 'محادثة جديدة',
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY,
  chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  meta TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id);
CREATE TABLE IF NOT EXISTS datasets(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  columns TEXT NOT NULL DEFAULT '[]',
  instructions TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rows(
  id INTEGER PRIMARY KEY,
  dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  data TEXT NOT NULL DEFAULT '{}',
  source_item INTEGER,
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS rows_ds ON rows(dataset_id);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings(
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(title, body, tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE IF NOT EXISTS examples_fts USING fts5(body, tokenize='unicode61 remove_diacritics 2');
"""


def conn() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None:
        config.ensure_dirs()
        c = sqlite3.connect(str(config.DB_PATH), timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=NORMAL")
        _local.conn = c
    return c


def init() -> None:
    global _fts_ok
    with _init_lock:
        c = conn()
        c.executescript(SCHEMA)
        try:
            c.executescript(FTS_SCHEMA)
        except sqlite3.OperationalError:
            _fts_ok = False
        # migrations
        cols = {r[1] for r in c.execute("PRAGMA table_info(templates)")}
        if "doc_type" not in cols:
            c.execute("ALTER TABLE templates ADD COLUMN doc_type TEXT NOT NULL DEFAULT 'letter'")
        icols = {r[1] for r in c.execute("PRAGMA table_info(items)")}
        if "classification" not in icols:
            c.execute("ALTER TABLE items ADD COLUMN classification TEXT NOT NULL DEFAULT ''")
        c.execute("CREATE TABLE IF NOT EXISTS glossary(id INTEGER PRIMARY KEY, term TEXT NOT NULL UNIQUE, meaning TEXT NOT NULL, created REAL NOT NULL)")
        c.commit()
        from .seed import seed_defaults
        seed_defaults()


def now() -> float:
    return time.time()


def rows_to_list(rows) -> list[dict]:
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- settings
def get_setting(key: str, default=None):
    r = conn().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if r is None:
        return default
    try:
        return json.loads(r["value"])
    except ValueError:
        return r["value"]


def set_setting(key: str, value) -> None:
    c = conn()
    c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
              (key, json.dumps(value, ensure_ascii=False)))
    c.commit()


def all_settings() -> dict:
    out = {}
    for r in conn().execute("SELECT key,value FROM settings"):
        try:
            out[r["key"]] = json.loads(r["value"])
        except ValueError:
            out[r["key"]] = r["value"]
    return out


# ---------------------------------------------------------------- items
ITEM_FIELDS = ("kind", "title", "content", "source", "file_path", "original_path", "mime",
               "tags", "category", "size", "sha256", "pinned")


def _index_item(c, item_id: int, title: str, content: str, tags: str = "") -> None:
    if not _fts_ok:
        return
    c.execute("DELETE FROM items_fts WHERE rowid=?", (item_id,))
    c.execute("INSERT INTO items_fts(rowid,title,body) VALUES(?,?,?)",
              (item_id, index_text(title + " " + tags), index_text(content[:400000])))


def add_item(**kw) -> int:
    c = conn()
    t = now()
    data = {k: kw.get(k, "" if k not in ("size", "pinned") else 0) for k in ITEM_FIELDS}
    data["kind"] = data["kind"] or "document"
    cur = c.execute(
        "INSERT INTO items(%s,created,updated) VALUES(%s,?,?)" % (",".join(ITEM_FIELDS), ",".join("?" * len(ITEM_FIELDS))),
        [data[k] for k in ITEM_FIELDS] + [t, t])
    item_id = cur.lastrowid
    _index_item(c, item_id, data["title"], data["content"], data["tags"])
    c.commit()
    return item_id


def update_item(item_id: int, **kw) -> None:
    c = conn()
    fields = {k: v for k, v in kw.items() if k in ITEM_FIELDS}
    if fields:
        c.execute("UPDATE items SET %s, updated=? WHERE id=?" % ",".join(f"{k}=?" for k in fields),
                  list(fields.values()) + [now(), item_id])
        r = c.execute("SELECT title,content,tags FROM items WHERE id=?", (item_id,)).fetchone()
        if r:
            _index_item(c, item_id, r["title"], r["content"], r["tags"])
    c.commit()


def get_item(item_id: int) -> dict | None:
    r = conn().execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def delete_item(item_id: int) -> dict | None:
    c = conn()
    item = get_item(item_id)
    c.execute("DELETE FROM items WHERE id=?", (item_id,))
    if _fts_ok:
        c.execute("DELETE FROM items_fts WHERE rowid=?", (item_id,))
    c.commit()
    return item


def find_by_sha(sha: str) -> dict | None:
    if not sha:
        return None
    r = conn().execute("SELECT id,title FROM items WHERE sha256=? LIMIT 1", (sha,)).fetchone()
    return dict(r) if r else None


def list_items(kind: str = "", limit: int = 100, offset: int = 0) -> list[dict]:
    sql = "SELECT id,kind,title,substr(content,1,300) AS snippet,source,mime,tags,category,size,pinned,created,updated,file_path FROM items"
    args: list = []
    if kind:
        sql += " WHERE kind=?"
        args.append(kind)
    sql += " ORDER BY pinned DESC, updated DESC LIMIT ? OFFSET ?"
    args += [limit, offset]
    return rows_to_list(conn().execute(sql, args))


def search_items(query: str, kind: str = "", limit: int = 30) -> list[dict]:
    c = conn()
    q = fts_query(query)
    if not q:
        return list_items(kind, limit)
    if _fts_ok:
        sql = ("SELECT i.id,i.kind,i.title,i.source,i.mime,i.tags,i.category,i.size,i.pinned,i.created,i.updated,i.file_path,"
               " snippet(items_fts,1,'[',']','…',24) AS snippet, bm25(items_fts, 4.0, 1.0) AS score"
               " FROM items_fts JOIN items i ON i.id=items_fts.rowid WHERE items_fts MATCH ?")
        args: list = [q]
        if kind:
            sql += " AND i.kind=?"
            args.append(kind)
        sql += " ORDER BY score LIMIT ?"
        args.append(limit)
        try:
            return rows_to_list(c.execute(sql, args))
        except sqlite3.OperationalError:
            pass
    like = "%" + query.strip() + "%"
    sql = "SELECT id,kind,title,substr(content,1,300) AS snippet,source,mime,tags,category,size,pinned,created,updated,file_path FROM items WHERE (title LIKE ? OR content LIKE ?)"
    args = [like, like]
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    return rows_to_list(c.execute(sql + " ORDER BY updated DESC LIMIT ?", args + [limit]))


def retrieve_context(query: str, limit: int = 4, max_chars: int = 3500, item_ids: list[int] | None = None) -> list[dict]:
    """Passages from the library relevant to a question (for grounding the model)."""
    from .textnorm import query_terms, normalize
    out: list[dict] = []
    if item_ids:
        hits = [get_item(i) for i in item_ids]
        hits = [h for h in hits if h]
    else:
        hits = [get_item(h["id"]) for h in search_items(expand_query(query), limit=limit + 4) if h]
        hits = [h for h in hits if h and h["kind"] != "chat"]
        if not get_setting("allow_classified_ai", False):
            hits = [h for h in hits if (h.get("classification") or "") not in ("سري", "سري للغاية")]
        hits = hits[:limit]
    terms = query_terms(query)
    budget = max_chars
    for h in hits:
        if budget <= 200:
            break
        text = h["content"] or ""
        share = max(600, budget // max(1, len(hits)))
        if len(text) > share and terms:
            # pick the window with most query terms
            norm = normalize(text)
            best, best_score = 0, -1
            step = max(200, share // 2)
            for start in range(0, max(1, len(text) - share + step), step):
                window = norm[start:start + share]
                score = sum(window.count(t) for t in terms)
                if score > best_score:
                    best, best_score = start, score
            text = ("…" if best else "") + text[best:best + share] + "…"
        else:
            text = text[:share]
        budget -= len(text)
        out.append({"id": h["id"], "title": h["title"], "kind": h["kind"], "text": text})
    return out


# ---------------------------------------------------------------- glossary (abbreviations / terms)
def list_glossary() -> list[dict]:
    return rows_to_list(conn().execute("SELECT * FROM glossary ORDER BY term"))


def add_glossary(term: str, meaning: str) -> int:
    c = conn()
    gid = c.execute("INSERT INTO glossary(term,meaning,created) VALUES(?,?,?) ON CONFLICT(term) DO UPDATE SET meaning=excluded.meaning",
                    (term.strip(), meaning.strip(), now())).lastrowid
    c.commit()
    return gid


def delete_glossary(gid: int) -> None:
    c = conn()
    c.execute("DELETE FROM glossary WHERE id=?", (gid,))
    c.commit()


def expand_query(query: str) -> str:
    """Adds the meaning of abbreviations (and the abbreviation of spelled-out terms) to a search."""
    from .textnorm import normalize
    qn = normalize(query)
    extra = []
    for g in list_glossary():
        t, m = normalize(g["term"]), normalize(g["meaning"])
        if t and t in qn:
            extra.append(g["meaning"])
        elif m and m in qn:
            extra.append(g["term"])
    return query + (" " + " ".join(extra) if extra else "")


def stats() -> dict:
    c = conn()
    kinds = {r["kind"]: r["n"] for r in c.execute("SELECT kind, COUNT(*) n FROM items GROUP BY kind")}
    return {
        "items": sum(kinds.values()),
        "kinds": kinds,
        "examples": c.execute("SELECT COUNT(*) FROM examples").fetchone()[0],
        "templates": c.execute("SELECT COUNT(*) FROM templates").fetchone()[0],
        "chats": c.execute("SELECT COUNT(*) FROM chats").fetchone()[0],
        "datasets": c.execute("SELECT COUNT(*) FROM datasets").fetchone()[0],
        "rows": c.execute("SELECT COUNT(*) FROM rows").fetchone()[0],
        "facts": c.execute("SELECT COUNT(*) FROM facts").fetchone()[0],
        "fts": _fts_ok,
    }


# ---------------------------------------------------------------- learning examples
def add_example(category: str, instruction: str, output: str, rating: int = 5) -> int:
    c = conn()
    cur = c.execute("INSERT INTO examples(category,instruction,output,rating,created) VALUES(?,?,?,?,?)",
                    (category, instruction, output, rating, now()))
    if _fts_ok:
        c.execute("INSERT INTO examples_fts(rowid, body) VALUES(?,?)",
                  (cur.lastrowid, index_text(category + " " + instruction + " " + output[:4000])))
    c.commit()
    return cur.lastrowid


def list_examples(category: str = "", limit: int = 200) -> list[dict]:
    sql = "SELECT * FROM examples"
    args: list = []
    if category:
        sql += " WHERE category=?"
        args.append(category)
    return rows_to_list(conn().execute(sql + " ORDER BY created DESC LIMIT ?", args + [limit]))


def delete_example(ex_id: int) -> None:
    c = conn()
    c.execute("DELETE FROM examples WHERE id=?", (ex_id,))
    if _fts_ok:
        c.execute("DELETE FROM examples_fts WHERE rowid=?", (ex_id,))
    c.commit()


def example_categories() -> list[dict]:
    return rows_to_list(conn().execute(
        "SELECT category, COUNT(*) AS n, AVG(rating) AS rating FROM examples GROUP BY category ORDER BY n DESC"))


def best_examples(category: str, query: str, k: int = 2) -> list[dict]:
    """Approved examples most similar to the request — the app's way of 'learning'."""
    c = conn()
    found: list[dict] = []
    q = fts_query(query)
    if _fts_ok and q:
        try:
            found = rows_to_list(c.execute(
                "SELECT e.* FROM examples_fts JOIN examples e ON e.id=examples_fts.rowid"
                " WHERE examples_fts MATCH ? AND e.category=? AND e.rating>=3"
                " ORDER BY bm25(examples_fts) LIMIT ?", (q, category, k)))
        except sqlite3.OperationalError:
            found = []
    if len(found) < k:
        ids = {f["id"] for f in found}
        for r in c.execute("SELECT * FROM examples WHERE category=? AND rating>=3 ORDER BY rating DESC, created DESC LIMIT ?",
                           (category, k + len(ids))):
            if r["id"] not in ids and len(found) < k:
                found.append(dict(r))
    if found:
        c.execute("UPDATE examples SET uses=uses+1 WHERE id IN (%s)" % ",".join("?" * len(found)), [f["id"] for f in found])
        c.commit()
    return found


# ---------------------------------------------------------------- facts (permanent memory)
def list_facts() -> list[dict]:
    return rows_to_list(conn().execute("SELECT * FROM facts ORDER BY created"))


def add_fact(text: str) -> int:
    c = conn()
    cur = c.execute("INSERT INTO facts(text,created) VALUES(?,?)", (text.strip(), now()))
    c.commit()
    return cur.lastrowid


def delete_fact(fact_id: int) -> None:
    c = conn()
    c.execute("DELETE FROM facts WHERE id=?", (fact_id,))
    c.commit()


# ---------------------------------------------------------------- templates
def list_templates() -> list[dict]:
    out = rows_to_list(conn().execute("SELECT * FROM templates ORDER BY builtin DESC, id"))
    for t in out:
        t["fields"] = json.loads(t["fields"] or "[]")
    return out


def get_template(tid: int) -> dict | None:
    r = conn().execute("SELECT * FROM templates WHERE id=?", (tid,)).fetchone()
    if not r:
        return None
    t = dict(r)
    t["fields"] = json.loads(t["fields"] or "[]")
    return t


def save_template(name: str, category: str, description: str, body: str, fields: list, tid: int | None = None,
                  builtin: int = 0, doc_type: str = "letter") -> int:
    c = conn()
    if tid:
        c.execute("UPDATE templates SET name=?,category=?,description=?,body=?,fields=?,doc_type=? WHERE id=?",
                  (name, category, description, body, json.dumps(fields, ensure_ascii=False), doc_type, tid))
    else:
        tid = c.execute("INSERT INTO templates(name,category,description,body,fields,builtin,created,doc_type) VALUES(?,?,?,?,?,?,?,?)",
                        (name, category, description, body, json.dumps(fields, ensure_ascii=False), builtin, now(), doc_type)).lastrowid
    c.commit()
    return tid


def delete_template(tid: int) -> None:
    c = conn()
    c.execute("DELETE FROM templates WHERE id=?", (tid,))
    c.commit()


# ---------------------------------------------------------------- chats
def create_chat(title: str = "محادثة جديدة") -> int:
    c = conn()
    t = now()
    cid = c.execute("INSERT INTO chats(title,created,updated) VALUES(?,?,?)", (title, t, t)).lastrowid
    c.commit()
    return cid


def list_chats(limit: int = 100) -> list[dict]:
    return rows_to_list(conn().execute("SELECT * FROM chats ORDER BY updated DESC LIMIT ?", (limit,)))


def chat_messages(chat_id: int) -> list[dict]:
    out = rows_to_list(conn().execute("SELECT * FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)))
    for m in out:
        m["meta"] = json.loads(m["meta"] or "{}")
    return out


def add_message(chat_id: int, role: str, content: str, meta: dict | None = None) -> int:
    c = conn()
    mid = c.execute("INSERT INTO messages(chat_id,role,content,meta,created) VALUES(?,?,?,?,?)",
                    (chat_id, role, content, json.dumps(meta or {}, ensure_ascii=False), now())).lastrowid
    c.execute("UPDATE chats SET updated=? WHERE id=?", (now(), chat_id))
    c.commit()
    return mid


def rename_chat(chat_id: int, title: str) -> None:
    c = conn()
    c.execute("UPDATE chats SET title=? WHERE id=?", (title[:120], chat_id))
    c.commit()


def delete_chat(chat_id: int) -> None:
    c = conn()
    c.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
    c.execute("DELETE FROM chats WHERE id=?", (chat_id,))
    c.commit()


# ---------------------------------------------------------------- datasets (data entry)
def list_datasets() -> list[dict]:
    out = rows_to_list(conn().execute(
        "SELECT d.*, (SELECT COUNT(*) FROM rows r WHERE r.dataset_id=d.id) AS n FROM datasets d ORDER BY d.created DESC"))
    for d in out:
        d["columns"] = json.loads(d["columns"] or "[]")
    return out


def get_dataset(ds_id: int) -> dict | None:
    r = conn().execute("SELECT * FROM datasets WHERE id=?", (ds_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["columns"] = json.loads(d["columns"] or "[]")
    d["rows"] = []
    for row in conn().execute("SELECT * FROM rows WHERE dataset_id=? ORDER BY id", (ds_id,)):
        d["rows"].append({"id": row["id"], "data": json.loads(row["data"] or "{}"), "source_item": row["source_item"]})
    return d


def save_dataset(name: str, columns: list[str], instructions: str = "", ds_id: int | None = None) -> int:
    c = conn()
    cols = json.dumps([x for x in (s.strip() for s in columns) if x], ensure_ascii=False)
    if ds_id:
        c.execute("UPDATE datasets SET name=?, columns=?, instructions=? WHERE id=?", (name, cols, instructions, ds_id))
    else:
        ds_id = c.execute("INSERT INTO datasets(name,columns,instructions,created) VALUES(?,?,?,?)",
                          (name, cols, instructions, now())).lastrowid
    c.commit()
    return ds_id


def delete_dataset(ds_id: int) -> None:
    c = conn()
    c.execute("DELETE FROM rows WHERE dataset_id=?", (ds_id,))
    c.execute("DELETE FROM datasets WHERE id=?", (ds_id,))
    c.commit()


def add_row(ds_id: int, data: dict, source_item: int | None = None) -> int:
    c = conn()
    rid = c.execute("INSERT INTO rows(dataset_id,data,source_item,created) VALUES(?,?,?,?)",
                    (ds_id, json.dumps(data, ensure_ascii=False), source_item, now())).lastrowid
    c.commit()
    return rid


def update_row(row_id: int, data: dict) -> None:
    c = conn()
    c.execute("UPDATE rows SET data=? WHERE id=?", (json.dumps(data, ensure_ascii=False), row_id))
    c.commit()


def delete_row(row_id: int) -> None:
    c = conn()
    c.execute("DELETE FROM rows WHERE id=?", (row_id,))
    c.commit()
