import json
import urllib.request
import urllib.parse

USER_AGENT = "rogu/1.0 (local personal meme aggregator)"
DEFAULT_SUBREDDITS = [
    "memes", "dankmemes", "meme", "PrequelMemes", "wholesomememes",
    "comedyheaven", "terriblefacebookmemes", "okbuddyretard", "196", "dank_memes",
]
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp")


def fetch_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _pick_image(post):
    url = post.get("url") or ""
    if url.lower().split("?")[0].endswith(IMAGE_EXTS):
        return url
    preview = post.get("preview") or {}
    images = preview.get("images") or []
    if images:
        return images[0].get("source", {}).get("url", "").replace("&amp;", "&")
    return None


def _post_to_meme(post):
    data = post.get("data", {})
    image = _pick_image(data)
    if not image:
        return None
    return {
        "id": data.get("id"),
        "title": data.get("title", ""),
        "image": image,
        "url": data.get("url", ""),
        "permalink": "https://www.reddit.com" + data.get("permalink", ""),
        "author": data.get("author", ""),
        "subreddit": data.get("subreddit", ""),
        "source_score": int(data.get("score") or 0),
        "created_utc": float(data.get("created_utc") or 0),
        "over_18": bool(data.get("over_18")),
    }


def _fetch_listing(subreddit, sort, q=None, limit=25):
    if q:
        path = f"/r/{subreddit}/search.json"
        params = {"q": q, "restrict_sr": "on", "sort": sort, "limit": limit, "t": "all"}
    else:
        path = f"/r/{subreddit}/{sort}.json"
        params = {"limit": limit}
    url = "https://www.reddit.com" + path + "?" + urllib.parse.urlencode(params)
    try:
        payload = fetch_json(url)
    except Exception:
        return []
    out = []
    for child in (payload.get("data") or {}).get("children") or []:
        meme = _post_to_meme(child)
        if meme and meme["id"]:
            out.append(meme)
    return out


def search_memes(q=None, sort="hot", limit=25, subreddits=None):
    seen = set()
    results = []
    for sub in (subreddits or DEFAULT_SUBREDDITS):
        for meme in _fetch_listing(sub, sort if sort in ("hot", "new", "top") else "hot", q, limit):
            if meme["id"] not in seen:
                seen.add(meme["id"])
                results.append(meme)
    return results
