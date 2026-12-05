import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

try:
    from http.server import ThreadingHTTPServer
except ImportError:
    from socketserver import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True
from urllib.parse import urlparse, parse_qs

import moderation
import sources

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DB_PATH = os.path.join(BASE_DIR, "memes.db")

VOTE_WEIGHT = 20.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS memes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    image TEXT NOT NULL,
    url TEXT,
    permalink TEXT,
    author TEXT,
    subreddit TEXT,
    source_score INTEGER NOT NULL,
    created_utc REAL NOT NULL,
    fetched_at REAL NOT NULL,
    nsfw INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS prefs (
    voter TEXT PRIMARY KEY,
    nsfw INTEGER NOT NULL DEFAULT 0,
    themes TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS votes (
    voter TEXT NOT NULL,
    meme_id TEXT NOT NULL,
    dir INTEGER NOT NULL,
    PRIMARY KEY (voter, meme_id)
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meme_id TEXT NOT NULL,
    voter TEXT,
    reason TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS hidden (
    meme_id TEXT PRIMARY KEY,
    reason TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'subreddit',
    value TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    last_fetched REAL NOT NULL DEFAULT 0,
    UNIQUE(kind, value)
);
CREATE TABLE IF NOT EXISTS index_terms (
    term TEXT NOT NULL,
    meme_id TEXT NOT NULL,
    PRIMARY KEY (term, meme_id)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

CACHE_TTL = float(os.environ.get("CACHE_TTL", "60"))
FETCH_MIN_INTERVAL = float(os.environ.get("FETCH_MIN_INTERVAL", "3600"))
_cache = {}
_cache_lock = threading.Lock()
_progress = {"active": False, "total": 0, "done": 0, "label": ""}
_progress_lock = threading.Lock()


def progress_snapshot():
    with _progress_lock:
        snap = dict(_progress)
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_refresh'").fetchone()
        snap["last_refresh"] = float(row["value"]) if row else None
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_ingested'").fetchone()
        snap["last_ingested"] = int(row["value"]) if row else 0
    finally:
        conn.close()
    snap["scheduler_running"] = _scheduler_started
    snap["refresh_hour"] = int(os.environ.get("REFRESH_HOUR", "3"))
    return snap


def progress_set(**kw):
    with _progress_lock:
        _progress.update(kw)


def cache_get(key):
    with _cache_lock:
        item = _cache.get(key)
        if item and time.time() - item[0] < CACHE_TTL:
            return item[1]
    return None


def cache_set(key, value):
    with _cache_lock:
        _cache[key] = (time.time(), value)


def clear_cache():
    with _cache_lock:
        _cache.clear()


def tokenize(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def index_meme(conn, meme_id, title):
    conn.execute("DELETE FROM index_terms WHERE meme_id = ?", (meme_id,))
    for term in set(tokenize(title)):
        conn.execute("INSERT OR IGNORE INTO index_terms (term, meme_id) VALUES (?, ?)", (term, meme_id))


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(memes)").fetchall()]
    if "nsfw" not in cols:
        conn.execute("ALTER TABLE memes ADD COLUMN nsfw INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    src_cols = [r["name"] for r in conn.execute("PRAGMA table_info(sources)").fetchall()]
    if "last_fetched" not in src_cols:
        conn.execute("ALTER TABLE sources ADD COLUMN last_fetched REAL NOT NULL DEFAULT 0")
        conn.commit()
    ensure_default_sources(conn)
    return conn


def ensure_default_sources(conn):
    n = conn.execute("SELECT COUNT(*) AS c FROM sources").fetchone()["c"]
    if n == 0:
        for sub in sources.DEFAULT_SUBREDDITS:
            conn.execute(
                "INSERT OR IGNORE INTO sources (kind, value, enabled, created_at) VALUES ('subreddit', ?, 1, ?)",
                (sub, time.time()),
            )
        conn.commit()


def enabled_subreddits(conn):
    rows = conn.execute("SELECT value FROM sources WHERE enabled = 1 AND kind = 'subreddit'").fetchall()
    return [r["value"] for r in rows]


def hot_score(score, age_hours):
    sign = 1 if score > 0 else (-1 if score < 0 else 0)
    magnitude = math.log10(max(abs(score), 1))
    return sign * magnitude - age_hours / 12.5


def wilson(ups, downs, z=1.96):
    n = ups + downs
    if n == 0:
        return 0.0
    p = ups / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / denom


def store_meme(conn, meme):
    conn.execute(
        """INSERT INTO memes (id, title, image, url, permalink, author, subreddit,
           source_score, created_utc, fetched_at, nsfw)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
             source_score = excluded.source_score,
             title = excluded.title,
             nsfw = excluded.nsfw,
             fetched_at = excluded.fetched_at""",
        (
            meme["id"], meme["title"], meme["image"], meme.get("url"),
            meme.get("permalink"), meme.get("author"), meme.get("subreddit"),
            meme["source_score"], meme["created_utc"], time.time(),
            1 if meme.get("over_18") else 0,
        ),
    )
    index_meme(conn, meme["id"], meme["title"])
    conn.commit()


def refresh_from_web(conn, q=None, sort="hot", force=True):
    fetched = 0
    now = time.time()
    subs = enabled_subreddits(conn)
    progress_set(active=True, total=len(subs), done=0, label="Searching for the dankiest chronic memes...")
    try:
        for i, sub in enumerate(subs):
            row = conn.execute("SELECT id, last_fetched FROM sources WHERE kind = 'subreddit' AND value = ?", (sub,)).fetchone()
            if not force and row and now - row["last_fetched"] < FETCH_MIN_INTERVAL:
                progress_set(done=i + 1)
                continue
            for meme in sources.search_memes(q=q, sort=sort, subreddits=[sub]):
                fetched += _ingest(conn, meme)
            if row:
                conn.execute("UPDATE sources SET last_fetched = ? WHERE id = ?", (now, row["id"]))
                conn.commit()
            progress_set(done=i + 1)
    finally:
        progress_set(active=False, label="")
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('last_refresh', ?)", (str(time.time()),))
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('last_ingested', ?)", (str(fetched),))
    conn.commit()
    clear_cache()
    return fetched


def _ingest(conn, meme):
    result = moderation.classify(meme)
    if result["blocked"]:
        conn.execute(
            "INSERT OR IGNORE INTO hidden (meme_id, reason, created_at) VALUES (?, ?, ?)",
            (meme["id"], result["blocked"], time.time()),
        )
        conn.commit()
        return 0
    store_meme(conn, meme)
    return 1


def get_prefs(conn, voter):
    row = conn.execute("SELECT nsfw, themes FROM prefs WHERE voter = ?", (voter,)).fetchone()
    if not row:
        return {"nsfw": False, "themes": []}
    try:
        themes = json.loads(row["themes"])
    except Exception:
        themes = []
    return {"nsfw": bool(row["nsfw"]), "themes": themes}


def set_prefs(conn, voter, nsfw, themes):
    valid = [t for t in themes if t in moderation.THEMES]
    conn.execute(
        """INSERT INTO prefs (voter, nsfw, themes) VALUES (?, ?, ?)
           ON CONFLICT(voter) DO UPDATE SET nsfw = excluded.nsfw, themes = excluded.themes""",
        (voter, 1 if nsfw else 0, json.dumps(valid)),
    )
    conn.commit()


def source_dankness_map(conn):
    rows = conn.execute(
        """SELECT m.subreddit AS src,
           COALESCE(SUM(CASE WHEN v.dir > 0 THEN 1 ELSE 0 END), 0) AS ups,
           COALESCE(SUM(CASE WHEN v.dir < 0 THEN 1 ELSE 0 END), 0) AS downs
           FROM memes m LEFT JOIN votes v ON v.meme_id = m.id
           GROUP BY m.subreddit""",
    ).fetchall()
    return {r["src"]: {"wilson": wilson(r["ups"], r["downs"]), "voted": (r["ups"] + r["downs"]) > 0} for r in rows}


def source_leaderboard(conn):
    rows = conn.execute(
        """SELECT m.subreddit AS src,
           COUNT(DISTINCT m.id) AS memes,
           COALESCE(SUM(CASE WHEN v.dir > 0 THEN 1 ELSE 0 END), 0) AS ups,
           COALESCE(SUM(CASE WHEN v.dir < 0 THEN 1 ELSE 0 END), 0) AS downs
           FROM memes m LEFT JOIN votes v ON v.meme_id = m.id
           GROUP BY m.subreddit""",
    ).fetchall()
    board = []
    for r in rows:
        board.append({
            "source": r["src"],
            "memes": r["memes"],
            "ups": r["ups"],
            "downs": r["downs"],
            "dankness": round(100 * wilson(r["ups"], r["downs"]), 1),
        })
    board.sort(key=lambda b: (b["ups"] + b["downs"] > 0, b["dankness"]), reverse=True)
    return board


def ranked_memes(conn, sort="hot", q=None, limit=60, offset=0, allow_nsfw=False, boost_themes=(), filter_themes=()):
    now = time.time()
    src_wilson = source_dankness_map(conn)
    where = "WHERE h.meme_id IS NULL AND (m.nsfw = 0 OR ?)"
    params = [1 if allow_nsfw else 0]
    match_counts = {}
    if q:
        terms = tokenize(q)
        if terms:
            ph = ",".join("?" for _ in terms)
            rows = conn.execute(
                f"SELECT meme_id, COUNT(DISTINCT term) AS c FROM index_terms WHERE term IN ({ph}) GROUP BY meme_id",
                terms,
            ).fetchall()
            match_counts = {r["meme_id"]: r["c"] for r in rows}
            if match_counts:
                ids = ",".join("?" for _ in match_counts)
                where += f" AND m.id IN ({ids})"
                params.extend(match_counts.keys())
            else:
                like = f"%{q.lower()}%"
                where += " AND (lower(m.title) LIKE ? OR lower(m.subreddit) LIKE ?)"
                params.extend([like, like])
    rows = conn.execute(
        """SELECT m.*, h.meme_id IS NOT NULL AS hidden_flag
           FROM memes m LEFT JOIN hidden h ON h.meme_id = m.id
           """ + where,
        params,
    ).fetchall()
    out = []
    for row in rows:
        m = dict(row)
        votes = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN dir > 0 THEN 1 ELSE 0 END), 0) AS ups,"
            " COALESCE(SUM(CASE WHEN dir < 0 THEN 1 ELSE 0 END), 0) AS downs,"
            " COALESCE(SUM(dir), 0) AS delta FROM votes WHERE meme_id = ?",
            (m["id"],),
        ).fetchone()
        ups, downs, delta = votes["ups"], votes["downs"], votes["delta"]
        age_hours = max((now - m["created_utc"]) / 3600.0, 0.0)
        combined = m["source_score"] + VOTE_WEIGHT * delta
        m["community_ups"] = ups
        m["community_downs"] = downs
        m["display_score"] = combined
        m["dankness"] = round(100 * wilson(ups, downs), 1) if ups or downs else None
        m["themes"] = moderation.tag_themes(m["title"])
        m["rank_score"] = hot_score(combined, age_hours) if sort != "top" else math.log10(max(combined, 1))
        if boost_themes:
            m["rank_score"] += 0.4 * len(set(m["themes"]) & set(boost_themes))
        if match_counts.get(m["id"]):
            m["rank_score"] += 0.1 * match_counts[m["id"]]
        sw = src_wilson.get(m["subreddit"])
        if sw and sw["voted"]:
            m["source_dankness"] = round(100 * sw["wilson"], 1)
            m["rank_score"] += 0.3 * (sw["wilson"] - 0.5)
        else:
            m["source_dankness"] = None
        out.append(m)
    if filter_themes:
        wanted = set(filter_themes)
        out = [m for m in out if wanted & set(m["themes"])]
        for m in out:
            m["rank_score"] += 0.5 * len(wanted & set(m["themes"]))
    if sort == "new":
        out.sort(key=lambda m: m["created_utc"], reverse=True)
    else:
        out.sort(key=lambda m: m["rank_score"], reverse=True)
    return out[offset:offset + limit]


def community_leaderboard(conn, limit=20):
    rows = conn.execute(
        """SELECT meme_id, SUM(CASE WHEN dir > 0 THEN 1 ELSE 0 END) AS ups,
          SUM(CASE WHEN dir < 0 THEN 1 ELSE 0 END) AS downs, SUM(dir) AS delta
          FROM votes GROUP BY meme_id HAVING ups + downs > 0
          ORDER BY delta DESC, ups DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    board = []
    for r in rows:
        meme = conn.execute("SELECT * FROM memes WHERE id = ?", (r["meme_id"],)).fetchone()
        if not meme:
            continue
        m = dict(meme)
        m["meme_id"] = r["meme_id"]
        m["community_ups"] = r["ups"]
        m["community_downs"] = r["downs"]
        m["dankness"] = round(100 * wilson(r["ups"], r["downs"]), 1)
        board.append(m)
    board.sort(key=lambda m: m["dankness"], reverse=True)
    return board


class Handler(BaseHTTPRequestHandler):
    server_version = "rogu/1.0"

    def log_message(self, *args):
        pass

    def _send_json(self, obj, status=200, extra_headers=None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404)
            return
        ctype = "text/html" if path.endswith(".html") else (
            "text/css" if path.endswith(".css") else
            "application/javascript" if path.endswith(".js") else
            "image/png" if path.endswith(".png") else "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _voter_id(self):
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "voter_id":
                return v, None
        new_id = secrets.token_hex(16)
        return new_id, new_id

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path == "/" or path == "/index.html":
            self._send_file(os.path.join(STATIC_DIR, "index.html"))
            return
        if path == "/about.html":
            self._send_file(os.path.join(STATIC_DIR, "about.html"))
            return
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            safe = os.path.normpath(rel).lstrip("/\\")
            if safe.startswith(".."):
                self.send_error(403)
                return
            self._send_file(os.path.join(STATIC_DIR, safe))
            return
        if path == "/api/memes":
            sort = qs.get("sort", ["hot"])[0]
            q = qs.get("q", [None])[0] or None
            refresh = qs.get("refresh", ["0"])[0] == "1"
            voter, _ = self._voter_id()
            conn = get_db()
            try:
                prefs = get_prefs(conn, voter)
                fthemes = tuple(t for t in (qs.get("themes", [""])[0].split(",") if qs.get("themes") else []) if t in moderation.THEMES)
                offset = int(qs.get("offset", ["0"])[0] or 0)
                limit = min(max(int(qs.get("limit", ["60"])[0] or 60), 1), 100)
                key = ("memes", sort, q, offset, limit, prefs["nsfw"], tuple(prefs["themes"]), fthemes)
                memes = None if refresh else cache_get(key)
                if memes is None:
                    if refresh:
                        refresh_from_web(conn, q=q, sort=sort)
                    memes = ranked_memes(conn, sort=sort, q=q, offset=offset, limit=limit,
                                         allow_nsfw=prefs["nsfw"], boost_themes=prefs["themes"],
                                         filter_themes=fthemes)
                    if not refresh and not memes and not q and not fthemes and offset == 0:
                        refresh_from_web(conn, q=q, sort=sort, force=True)
                        memes = ranked_memes(conn, sort=sort, q=q, offset=offset, limit=limit,
                                             allow_nsfw=prefs["nsfw"], boost_themes=prefs["themes"],
                                             filter_themes=fthemes)
                    if not refresh:
                        cache_set(key, memes)
            finally:
                conn.close()
            self._send_json({"memes": memes, "prefs": prefs})
            return
        if path == "/api/prefs":
            voter, _ = self._voter_id()
            conn = get_db()
            try:
                self._send_json({"prefs": get_prefs(conn, voter)})
            finally:
                conn.close()
            return
        if path == "/api/progress":
            self._send_json(progress_snapshot())
            return
        if path == "/api/sources":
            conn = get_db()
            try:
                rows = conn.execute("SELECT id, kind, value, enabled FROM sources ORDER BY enabled DESC, value").fetchall()
                self._send_json({"sources": [dict(r) for r in rows]})
            finally:
                conn.close()
            return
        if path == "/api/source-board":
            conn = get_db()
            try:
                self._send_json({"sources": source_leaderboard(conn)})
            finally:
                conn.close()
            return
        if path == "/api/leaderboard":
            conn = get_db()
            try:
                self._send_json({"leaderboard": community_leaderboard(conn)})
            finally:
                conn.close()
            return
        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        voter, new_voter = self._voter_id()
        headers = {"Set-Cookie": f"voter_id={new_voter}; Path=/; HttpOnly; SameSite=Lax"} if new_voter else {}
        body = self._read_body()
        conn = get_db()
        try:
            if parsed.path == "/api/vote":
                meme_id = body.get("meme_id")
                dir_val = int(body.get("dir", 0))
                if dir_val not in (-1, 0, 1) or not meme_id:
                    self._send_json({"error": "invalid vote"}, 400, headers)
                    return
                exists = conn.execute("SELECT 1 FROM memes WHERE id = ?", (meme_id,)).fetchone()
                if not exists:
                    self._send_json({"error": "unknown meme"}, 404, headers)
                    return
                if dir_val == 0:
                    conn.execute("DELETE FROM votes WHERE voter = ? AND meme_id = ?", (voter, meme_id))
                else:
                    conn.execute(
                        """INSERT INTO votes (voter, meme_id, dir) VALUES (?, ?, ?)
                           ON CONFLICT(voter, meme_id) DO UPDATE SET dir = excluded.dir""",
                        (voter, meme_id, dir_val),
                    )
                conn.commit()
                clear_cache()
                row = conn.execute(
                    """SELECT COALESCE(SUM(CASE WHEN dir > 0 THEN 1 ELSE 0 END), 0) AS ups,
                       COALESCE(SUM(CASE WHEN dir < 0 THEN 1 ELSE 0 END), 0) AS downs
                       FROM votes WHERE meme_id = ?""",
                    (meme_id,),
                ).fetchone()
                self._send_json({"meme_id": meme_id, "ups": row["ups"], "downs": row["downs"]}, 200, headers)
                return
            if parsed.path == "/api/prefs":
                nsfw = bool(body.get("nsfw"))
                themes = body.get("themes") or []
                if not isinstance(themes, list):
                    self._send_json({"error": "themes must be a list"}, 400, headers)
                    return
                set_prefs(conn, voter, nsfw, [str(t) for t in themes])
                self._send_json({"prefs": get_prefs(conn, voter)}, 200, headers)
                return
            if parsed.path == "/api/sources":
                import re as _re
                action = body.get("action")
                if action == "add":
                    value = str(body.get("value", "")).strip().lstrip("r/")
                    if not _re.fullmatch(r"[A-Za-z0-9_]{2,21}", value):
                        self._send_json({"error": "invalid subreddit name"}, 400, headers)
                        return
                    conn.execute(
                        "INSERT OR IGNORE INTO sources (kind, value, enabled, created_at) VALUES ('subreddit', ?, 1, ?)",
                        (value, time.time()),
                    )
                    conn.commit()
                elif action == "toggle":
                    conn.execute("UPDATE sources SET enabled = ? WHERE id = ?", (1 if body.get("enabled") else 0, int(body.get("id", 0))))
                    conn.commit()
                elif action == "remove":
                    conn.execute("DELETE FROM sources WHERE id = ?", (int(body.get("id", 0)),))
                    conn.commit()
                else:
                    self._send_json({"error": "unknown action"}, 400, headers)
                    return
                rows = conn.execute("SELECT id, kind, value, enabled FROM sources ORDER BY enabled DESC, value").fetchall()
                self._send_json({"sources": [dict(r) for r in rows]}, 200, headers)
                return
            if parsed.path == "/api/report":
                meme_id = body.get("meme_id")
                reason = (body.get("reason") or "user_report")[:200]
                if not meme_id:
                    self._send_json({"error": "meme_id required"}, 400, headers)
                    return
                conn.execute(
                    "INSERT INTO reports (meme_id, voter, reason, created_at) VALUES (?, ?, ?, ?)",
                    (meme_id, voter, reason, time.time()),
                )
                conn.commit()
                self._send_json({"ok": True}, 200, headers)
                return
            self.send_error(404)
        finally:
            conn.close()


_scheduler_started = False


def maybe_start_scheduler():
    global _scheduler_started
    if _scheduler_started:
        return
    _scheduler_started = True
    hour = int(os.environ.get("REFRESH_HOUR", "3"))
    min_interval = float(os.environ.get("FETCH_MIN_INTERVAL", "3600"))

    def loop():
        time.sleep(15)
        while True:
            try:
                conn = get_db()
                try:
                    n = refresh_from_web(conn, force=False)
                    print(f"scheduled refresh: {n} memes ingested")
                finally:
                    conn.close()
            except Exception as exc:
                print(f"scheduled refresh failed: {exc}")
            now = time.localtime()
            target = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hour, 0, 0, 0, 0, -1))
            if target <= time.time():
                target += 86400
            time.sleep(target - time.time())

    t = threading.Thread(target=loop, daemon=True)
    t.start()


def main():
    port = int(os.environ.get("PORT", "8000"))
    conn = get_db()
    conn.close()
    maybe_start_scheduler()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"rogu running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
