# rogu

<img src="docs/rogu.png" alt="Rogu" width="180">

**rogu** is a meme search and curation app with the persona of an overconfident alien.
It searches the internet for the dankest memes, ranks them, and lets a community of
users up/down-vote to curate the best selection.

![rogu UI](docs/screenshot.svg)

## What it does

- **Searches the internet for memes** — pulls posts from public Reddit meme
  communities via their public JSON endpoints. The default source list covers
  r/memes, r/dankmemes, r/PrequelMemes, r/comedyheaven, r/terriblefacebookmemes,
  r/okbuddyretard and more — and **you can configure sources**: add any subreddit,
  or disable/remove existing ones, in the Preferences panel.
- **Dankest Sources board** — likes/dislikes don't just rank memes, they rank the
  sources themselves: each subreddit gets a Wilson-score dankness rating, and
  high-dankness sources give their memes a small ranking boost.
- **Ranking system** — Hot (time-decayed score), Top (all-time), New, plus a
  **Community Leaderboard** rated with a Wilson-score "dankness" percentage.
- **Community curation** — one vote per browser (cookie-based), changeable,
  with a report button.
- **Preferences** — optional *mild NSFW (18+)* toggle and theme boosts:
  dark humor, dark tech humor, American dad references, Rick and Morty references.
- **Moderation** — dark humor is welcome; hate speech, slurs, graphic sexual
  content, gore, and self-harm content are always blocked by a blocklist.
  Explicit content stays blocked even with NSFW on.

## Quickstart

Requires Python 3.8+. Standard library only — nothing to pip install.

```bash
python3 seed.py     # optional: 22 demo memes for offline testing
python3 app.py      # serves http://127.0.0.1:8000
```

Open http://127.0.0.1:8000, click **Refresh** to pull live memes from Reddit
(needs outbound access to reddit.com), search, vote, and watch the leaderboard.

The server binds to `127.0.0.1` only. Data lives in a local SQLite file
(`memes.db`).

**Hosting:** local dev uses `app.py`; on cPanel/Passenger or other WSGI hosts use
`wsgi.py` — see [docs/cpanel.md](docs/cpanel.md) for exact cPanel steps.

## Chat platform bots

`chat_adapter.py` turns rogu into a chat bot. The adapter receives messages from
the platform, asks rogu for the dankest matching meme, and replies in character.

```
chat platform  --webhook-->  chat_adapter.py  --HTTP-->  rogu (app.py)
```

Run both on a host with a **public HTTPS endpoint** (the platform must be able to
reach the adapter; rogu itself can stay on loopback):

```bash
python3 app.py            # rogu on 127.0.0.1:8000
ROGU_API_URL=http://127.0.0.1:8000 \
SLACK_VERIFICATION_TOKEN=... GOOGLE_CHAT_BEARER_TOKEN=... \
python3 chat_adapter.py   # adapter on :8001
```

| Platform | Setup |
|---|---|
| **Slack** | Create a Slack app → enable **Slash Commands** (`/rogu`, plus aliases `/hoedown`, `/goodmorningusa`, `/raiderdave`) and/or **Event Subscriptions** (`app_mention`) → set the Request URL to `https://<host>/slack` → set `SLACK_VERIFICATION_TOKEN` to the app's Verification Token. |
| **Google Chat** | Google Cloud Console → enable **Google Chat API** → app *Configuration* → set the Functionality URL to `https://<host>/googlechat`, enable slash commands and/or "app responds to messages" → set `GOOGLE_CHAT_BEARER_TOKEN` to a token you also configure as the app's verification (or use the OAuth bearer token flow) → publish to your Workspace domain. |
| **Discord** | Developer Portal → create app → add a bot → Interactions Endpoint URL `https://<host>/discord` (register a `/rogu` slash command). The adapter pattern is identical: verify the signature header, parse the message text, reply with the meme. |
| **Microsoft Teams** | Azure Bot / Teams app manifest with a messaging endpoint pointing at the adapter; same request/response pattern as Google Chat. |

### Chat commands

All commands are American Dad! catchphrases and take an optional search query.
Mention the bot in any space (`@rogu <query>`) or use a slash command:

| Command | Catchphrase origin | Example |
|---|---|---|
| `/rogu <query>` | Rogu's name-as-exclamation | `/rogu rick and morty` |
| `/hoedown <query>` | "Rogu Hoedown" song | `/hoedown dad joke` |
| `/goodmorningusa <query>` | Stan's theme song "Good Morning, USA!" | `/goodmorningusa dark tech` |
| `/raiderdave <query>` | Roger's persona battle cry "RAIDER DAVE!" | `/raiderdave funeral` |

No query returns the current dankest meme. The reply includes the meme image,
score, dankness, and a link back to rogu to like/dislike it.

### Bot profile picture

Rogu's face is in `docs/rogu-avatar.png` (square 586×586 crop of `docs/rogu.png`).
Set it as the app icon/avatar on each platform:

| Platform | Where to set it |
|---|---|
| **Slack** | App config → *Basic Information* → **App Icon** → upload `docs/rogu-avatar.png`. |
| **Google Chat** | Chat app *Configuration* → **Avatar URL** → `https://<host>/avatar` (the adapter serves the PNG at that path). |
| **Discord** | Developer Portal → *General Information* → **App Icon** → upload `docs/rogu-avatar.png`. |
| **Microsoft Teams** | App manifest: `icons.color` (192×192) and `icons.outline` (32×32) → use `docs/rogu-avatar.png`. |

## API

- `GET /api/memes?sort=hot|top|new&q=...&themes=dark,tech&refresh=1` — ranked memes
  (+ current prefs). `q` uses the keyword index; `themes` filters to selected
  categories (the "Search selected themes" button uses this).
- **Automation:** a background scheduler refreshes all enabled sources daily at
  `REFRESH_HOUR` (default 3 AM server time, off-peak). Per-source `last_fetched`
  tracking skips sources fetched within `FETCH_MIN_INTERVAL` (default 1 h), and
  meme ids are deduplicated on insert, so re-runs never duplicate content.
  Search results are cached for `CACHE_TTL` seconds (default 60) and the cache is
  invalidated on votes and refreshes. Titles are indexed into an inverted keyword
  index (`index_terms`) so searches rank by matched terms.
- `GET /api/leaderboard` — community-curated top memes.
- `GET /api/sources` — configured meme sources; `POST /api/sources` — `{"action": "add"|"toggle"|"remove", ...}`.
- `GET /api/source-board` — per-source dankness leaderboard from votes.
- `GET/POST /api/prefs` — `{"nsfw": bool, "themes": ["dark","tech","dad","rickmorty"]}`.
- `POST /api/vote` — `{"meme_id": "...", "dir": 1|-1|0}`.
- `POST /api/report` — `{"meme_id": "...", "reason": "..."}`.

## Project layout

- `app.py` — server, ranking engine, API, SQLite storage
- `sources.py` — Reddit meme fetcher
- `moderation.py` — blocklist + theme tagger
- `chat_adapter.py` — Slack / Google Chat bot bridge
- `seed.py` — demo data
- `static/` — web UI
- `docs/screenshot.svg` — UI illustration
