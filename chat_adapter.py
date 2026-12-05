import hashlib
import hmac
import json
import os
import random
import re
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("ADAPTER_PORT", "8001"))
ROGU_API_URL = os.environ.get("ROGU_API_URL", "http://127.0.0.1:8000").rstrip("/")
SLACK_VERIFICATION_TOKEN = os.environ.get("SLACK_VERIFICATION_TOKEN", "")
GOOGLE_CHAT_BEARER_TOKEN = os.environ.get("GOOGLE_CHAT_BEARER_TOKEN", "")

PERSONA_LINES = [
    "Everyone make way for old Rogu — the dankest meme is coming through!",
    "Rogu is daddy! And daddy found you a meme.",
    "Kiss Rogu once again... and enjoy this meme.",
    "Dammmm. That's a dank one, Stan.",
    "This meme? Flawless. Much like myself.",
    "I have seen a thousand memes across a thousand dimensions. This one reigns supreme.",
]

COMMANDS = ("/rogu", "/hoedown", "/goodmorningusa", "/raiderdave")


def query_rogu(q="", sort="hot", refresh=False):
    params = {"sort": sort, "refresh": "1" if refresh else "0"}
    if q:
        params["q"] = q
    url = ROGU_API_URL + "/api/memes?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            memes = json.loads(resp.read())["memes"]
    except Exception:
        return None
    return memes[0] if memes else None


def slack_blocks(meme, q):
    title = meme["title"]
    if len(title) > 140:
        title = title[:137] + "..."
    opener = random.choice(PERSONA_LINES)
    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{opener}*\nDankest match for `{q or 'hot right now'}`"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\nScore {meme['display_score']} · r/{meme.get('subreddit','?')} · dankness {meme.get('dankness') or 'n/a'}%"}},
    ]
    if meme.get("image"):
        blocks.append({"type": "image", "image_url": meme["image"], "alt_text": title})
    rogu = ROGU_API_URL.replace("127.0.0.1", "localhost")
    blocks.append({"type": "actions", "elements": [
        {"type": "button", "text": {"type": "plain_text", "text": "Vote / open in rogu"}, "url": rogu + "/"},
    ]})
    return blocks


def googlechat_card(meme, q):
    title = meme["title"]
    if len(title) > 140:
        title = title[:137] + "..."
    opener = random.choice(PERSONA_LINES)
    widgets = [{"textParagraph": {"text": f"<b>{opener}</b> Dankest match for '{q or 'hot right now'}'"}},
               {"textParagraph": {"text": f"{title}<br>Score {meme['display_score']} · r/{meme.get('subreddit','?')}"}}]
    if meme.get("image"):
        widgets.append({"image": {"imageUrl": meme["image"], "altText": title}})
    widgets.append({"buttonList": {"buttons": [{"text": "Vote / open in rogu", "onClick": {"openLink": {"url": ROGU_API_URL + "/"}}}]}})
    return {"cardsV2": [{"cardId": "rogu-meme", "card": {"sections": [{"widgets": widgets}]}}]}


class Handler(BaseHTTPRequestHandler):
    server_version = "rogu-chat-adapter/1.0"

    def log_message(self, *args):
        pass

    def _send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        ctype = self.headers.get("Content-Type", "")
        if "application/x-www-form-urlencoded" in ctype:
            return {k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()}, "form"
        try:
            return json.loads(raw.decode() or "{}"), "json"
        except Exception:
            return {}, "json"

    def _slack_sig_ok(self):
        if not SLACK_VERIFICATION_TOKEN:
            return True
        ts = self.headers.get("X-Slack-Request-Timestamp", "")
        sig = self.headers.get("X-Slack-Signature", "")
        if not ts or abs(time.time() - int(ts or 0)) > 300:
            return False
        body = getattr(self, "_raw_body", b"")
        base = b"v0:" + ts.encode() + b":" + body
        digest = "v0=" + hmac.new(SLACK_VERIFICATION_TOKEN.encode(), base, hashlib.sha256).hexdigest()
        return hmac.compare_digest(digest, sig)

    def do_GET(self):
        path = urlparse_path(self.path)
        if path == "/health":
            self._send_json({"ok": True, "rogu": ROGU_API_URL})
        elif path == "/avatar":
            avatar = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "rogu-avatar.png")
            try:
                with open(avatar, "rb") as f:
                    body = f.read()
            except OSError:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlparse_path(self.path)
        if path == "/slack":
            self._raw_body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.rfile.seek(0) if False else None
            ctype = self.headers.get("Content-Type", "")
            if "application/x-www-form-urlencoded" in ctype:
                data = {k: v[0] for k, v in urllib.parse.parse_qs(self._raw_body.decode()).items()}
            else:
                try:
                    data = json.loads(self._raw_body.decode() or "{}")
                except Exception:
                    data = {}
            if not self._slack_sig_ok():
                self._send_json({"error": "bad signature"}, 401)
                return
            if data.get("type") == "url_verification":
                self._send_json({"challenge": data.get("challenge", "")})
                return
            token = data.get("token", "")
            if SLACK_VERIFICATION_TOKEN and token and token != SLACK_VERIFICATION_TOKEN:
                self._send_json({"error": "bad token"}, 401)
                return
            text = data.get("text", "") or ""
            for cmd in COMMANDS:
                text = text.replace(cmd, "")
            text = text.strip()
            if data.get("type") == "event_callback":
                event = data.get("event", {})
                text = re.sub(r"<@\w+>", "", event.get("text", "")).strip()
            meme = query_rogu(q=text, refresh=bool(text))
            if not meme:
                self._send_json({"response_type": "ephemeral", "text": "No memes found. Try another query, or check that rogu is running."})
                return
            self._send_json({"response_type": "in_channel", "blocks": slack_blocks(meme, text)})
            return
        if path == "/googlechat":
            if GOOGLE_CHAT_BEARER_TOKEN:
                auth = self.headers.get("Authorization", "")
                if auth != "Bearer " + GOOGLE_CHAT_BEARER_TOKEN:
                    self._send_json({"error": "unauthorized"}, 401)
                    return
            body, _ = self._read()
            if body.get("type") == "MESSAGE":
                text = re.sub(r"<@\w+>", "", body.get("message", {}).get("text", "")).strip()
                meme = query_rogu(q=text, refresh=bool(text))
                if meme:
                    self._send_json(googlechat_card(meme, text))
                    return
                self._send_json({"text": "No memes found. Try another query."})
                return
            self._send_json({"text": "rogu adapter alive"})
            return
        self.send_error(404)


def urlparse_path(p):
    return p.split("?")[0]


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"rogu chat adapter on :{PORT} -> rogu at {ROGU_API_URL}")
    server.serve_forever()


if __name__ == "__main__":
    main()
