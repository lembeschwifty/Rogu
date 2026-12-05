import json
import os
import secrets
import time
from urllib.parse import parse_qs

import app as rogu

rogu.maybe_start_scheduler()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


def _voter(cookie_header):
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "voter_id":
            return v, None
    new_id = secrets.token_hex(16)
    return new_id, new_id


def _json_response(start_response, obj, status="200 OK", extra=None):
    body = json.dumps(obj).encode()
    headers = [("Content-Type", "application/json"), ("Content-Length", str(len(body)))]
    headers.extend(extra or [])
    start_response(status, headers)
    return [body]


def _file_response(start_response, path):
    try:
        with open(path, "rb") as f:
            body = f.read()
    except OSError:
        start_response("404 Not Found", [("Content-Type", "text/plain")])
        return [b"not found"]
    ctype = {".html": "text/html", ".css": "text/css", ".js": "application/javascript"}.get(
        os.path.splitext(path)[1], "application/octet-stream")
    start_response("200 OK", [("Content-Type", ctype), ("Content-Length", str(len(body)))])
    return [body]


def application(environ, start_response):
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO") or "/"
    qs = parse_qs(environ.get("QUERY_STRING", ""))
    cookie = environ.get("HTTP_COOKIE", "")
    voter, new_voter = _voter(cookie)
    cookie_header = [("Set-Cookie", f"voter_id={new_voter}; Path=/; HttpOnly; SameSite=Lax")] if new_voter else []

    if path in ("/", "/index.html"):
        return _file_response(start_response, os.path.join(STATIC_DIR, "index.html"))
    if path == "/about.html":
        return _file_response(start_response, os.path.join(STATIC_DIR, "about.html"))
    if path.startswith("/static/"):
        rel = os.path.normpath(path[len("/static/"):]).lstrip("/\\")
        if rel.startswith(".."):
            start_response("403 Forbidden", [("Content-Type", "text/plain")])
            return [b"forbidden"]
        return _file_response(start_response, os.path.join(STATIC_DIR, rel))

    body = environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0)) if method == "POST" else b""
    payload = {}
    if body:
        try:
            payload = json.loads(body.decode())
        except Exception:
            payload = {}

    conn = rogu.get_db()
    try:
        if method == "GET" and path == "/api/memes":
            sort = qs.get("sort", ["hot"])[0]
            q = qs.get("q", [None])[0] or None
            refresh = qs.get("refresh", ["0"])[0] == "1"
            prefs = rogu.get_prefs(conn, voter)
            fthemes = tuple(t for t in (qs.get("themes", [""])[0].split(",") if qs.get("themes") else []) if t in rogu.moderation.THEMES)
            offset = int(qs.get("offset", ["0"])[0] or 0)
            limit = min(max(int(qs.get("limit", ["60"])[0] or 60), 1), 100)
            key = ("memes", sort, q, offset, limit, prefs["nsfw"], tuple(prefs["themes"]), fthemes)
            memes = None if refresh else rogu.cache_get(key)
            if memes is None:
                if refresh:
                    rogu.refresh_from_web(conn, q=q, sort=sort)
                memes = rogu.ranked_memes(conn, sort=sort, q=q, offset=offset, limit=limit, allow_nsfw=prefs["nsfw"], boost_themes=prefs["themes"], filter_themes=fthemes)
                if not refresh and not memes and not q and not fthemes and offset == 0:
                    rogu.refresh_from_web(conn, q=q, sort=sort, force=True)
                    memes = rogu.ranked_memes(conn, sort=sort, q=q, offset=offset, limit=limit, allow_nsfw=prefs["nsfw"], boost_themes=prefs["themes"], filter_themes=fthemes)
                if not refresh:
                    rogu.cache_set(key, memes)
            return _json_response(start_response, {"memes": memes, "prefs": prefs})
        if method == "GET" and path == "/api/leaderboard":
            return _json_response(start_response, {"leaderboard": rogu.community_leaderboard(conn)})
        if method == "GET" and path == "/api/source-board":
            return _json_response(start_response, {"sources": rogu.source_leaderboard(conn)})
        if method == "GET" and path == "/api/progress":
            return _json_response(start_response, rogu.progress_snapshot())
        if method == "GET" and path == "/api/sources":
            rows = conn.execute("SELECT id, kind, value, enabled FROM sources ORDER BY enabled DESC, value").fetchall()
            return _json_response(start_response, {"sources": [dict(r) for r in rows]})
        if method == "GET" and path == "/api/prefs":
            return _json_response(start_response, {"prefs": rogu.get_prefs(conn, voter)})
        if method == "POST" and path == "/api/vote":
            meme_id = payload.get("meme_id")
            d = int(payload.get("dir", 0))
            if d not in (-1, 0, 1) or not meme_id:
                return _json_response(start_response, {"error": "invalid vote"}, "400 Bad Request", cookie_header)
            if not conn.execute("SELECT 1 FROM memes WHERE id = ?", (meme_id,)).fetchone():
                return _json_response(start_response, {"error": "unknown meme"}, "404 Not Found", cookie_header)
            if d == 0:
                conn.execute("DELETE FROM votes WHERE voter = ? AND meme_id = ?", (voter, meme_id))
            else:
                conn.execute(
                    "INSERT INTO votes (voter, meme_id, dir) VALUES (?, ?, ?) ON CONFLICT(voter, meme_id) DO UPDATE SET dir = excluded.dir",
                    (voter, meme_id, d))
            conn.commit()
            rogu.clear_cache()
            row = conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN dir > 0 THEN 1 ELSE 0 END), 0) ups, COALESCE(SUM(CASE WHEN dir < 0 THEN 1 ELSE 0 END), 0) downs FROM votes WHERE meme_id = ?",
                (meme_id,)).fetchone()
            return _json_response(start_response, {"meme_id": meme_id, "ups": row["ups"], "downs": row["downs"]}, "200 OK", cookie_header)
        if method == "POST" and path == "/api/prefs":
            themes = payload.get("themes") or []
            if not isinstance(themes, list):
                return _json_response(start_response, {"error": "themes must be a list"}, "400 Bad Request", cookie_header)
            rogu.set_prefs(conn, voter, bool(payload.get("nsfw")), [str(t) for t in themes])
            return _json_response(start_response, {"prefs": rogu.get_prefs(conn, voter)}, "200 OK", cookie_header)
        if method == "POST" and path == "/api/sources":
            import re as _re
            action = payload.get("action")
            if action == "add":
                value = str(payload.get("value", "")).strip().lstrip("r/")
                if not _re.fullmatch(r"[A-Za-z0-9_]{2,21}", value):
                    return _json_response(start_response, {"error": "invalid subreddit name"}, "400 Bad Request", cookie_header)
                conn.execute("INSERT OR IGNORE INTO sources (kind, value, enabled, created_at) VALUES ('subreddit', ?, 1, ?)", (value, time.time()))
                conn.commit()
            elif action == "toggle":
                conn.execute("UPDATE sources SET enabled = ? WHERE id = ?", (1 if payload.get("enabled") else 0, int(payload.get("id", 0))))
                conn.commit()
            elif action == "remove":
                conn.execute("DELETE FROM sources WHERE id = ?", (int(payload.get("id", 0)),))
                conn.commit()
            else:
                return _json_response(start_response, {"error": "unknown action"}, "400 Bad Request", cookie_header)
            rows = conn.execute("SELECT id, kind, value, enabled FROM sources ORDER BY enabled DESC, value").fetchall()
            return _json_response(start_response, {"sources": [dict(r) for r in rows]}, "200 OK", cookie_header)
        if method == "POST" and path == "/api/report":
            meme_id = payload.get("meme_id")
            if not meme_id:
                return _json_response(start_response, {"error": "meme_id required"}, "400 Bad Request", cookie_header)
            conn.execute("INSERT INTO reports (meme_id, voter, reason, created_at) VALUES (?, ?, ?, ?)",
                         (meme_id, voter, str(payload.get("reason") or "user_report")[:200], time.time()))
            conn.commit()
            return _json_response(start_response, {"ok": True}, "200 OK", cookie_header)
        return _json_response(start_response, {"error": "not found"}, "404 Not Found")
    finally:
        conn.close()
