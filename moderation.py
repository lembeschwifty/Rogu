import re

BLOCKED_PATTERNS = [
    r"\bn[i1]gg[ae3]r\b",
    r"\bf[a4]gg?ot\b",
    r"\bk[i1]ke\b",
    r"\bch[i1]nk\b",
    r"\bsp[i1]c\b",
    r"\btr[a4]nny\b",
    r"\braghead\b",
    r"\btowel\s?head\b",
    r"\bheil\s*hitler\b",
    r"hitler\s*(did|does)\s*nothing\s*wrong",
    r"\b1488\b",
    r"white\s*power",
    r"\bsieg\s*heil\b",
    r"\bkkk\b",
    r"lynch",
    r"gas\s*the\b",
    r"kill\s*(all|the)\s*\w*\s*(jews|muslims|gays|blacks|trans|asians)",
    r"\brape\b",
    r"\bmolest\b",
    r"\bcp\b|child\s*porn|child\s*abuse",
    r"kill\s*yourself|\bkys\b|end\s*your\s*life|self[- ]?harm\s*(joke|encourag)",
    r"\bporn\b|\bhentai\b|\bxxx\b",
    r"\bdick\b|\bpussy\b|\bvagina\b|\bpenis\b|\bcum\b|\bjizz\b",
    r"\btits\b|\bboobs\b|\basshole\b.*\bsex\b",
    r"incest|bestiality|zoophil|necrophil",
    r"\bgore\b|behead|dismember|mutilat|\btorture\b",
]

BLOCKED_RE = [re.compile(p, re.IGNORECASE) for p in BLOCKED_PATTERNS]

THEMES = {
    "dark": [
        "death", "dead", "die", "dying", "grave", "graveyard", "funeral",
        "coffin", "cemetery", "morgue", "grim", "corpse", "skeleton", "reaper",
        "afterlife", "hell", "doomed", "dark", "cursed", "ghost",
    ],
    "tech": [
        "code", "coding", "programmer", "programming", "python", "javascript",
        "java\b", "bug", "glitch", "server", "computer", "ai\b", "robot",
        "hack", "hacker", "software", "hardware", "terminal", "linux", "windows",
        "update", "microsoft", "wifi", "internet", "data", "algorithm", "database",
        "it guy", "tech support", "404",
    ],
    "dad": [
        "dad", "father", "hi hungry", "im hungry", "back in my day", "grill",
        "bbq", "lawn", "socks", "sandals", "new balance", "minivan", "cargo shorts",
        "dad joke", "pun intended", "thermostat", "tv remote",
    ],
    "rickmorty": [
        "rick", "morty", "wubba lubba", "pickle rick", "szechuan", "schwifty",
        "burp", "citadel", "portal", "multiverse", "get schwifty", "mr meeseeks",
        "szechuan sauce", "plumbus",
    ],
}

THEME_RE = {
    name: re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")", re.IGNORECASE)
    for name, words in THEMES.items()
}


def check_blocked(text):
    if not text:
        return None
    for rx in BLOCKED_RE:
        if rx.search(text):
            return "blocked_content"
    return None


def tag_themes(text):
    if not text:
        return []
    return [name for name, rx in THEME_RE.items() if rx.search(text)]


def classify(post):
    reason = check_blocked(post.get("title", ""))
    if reason:
        return {"blocked": reason, "nsfw": False}
    return {"blocked": None, "nsfw": bool(post.get("over_18"))}
