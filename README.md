# rogu

The dankest meme search and curation app.

A local web app that searches the internet for memes and lets you curate the
selection with up/down votes.

## Features

- Searches public Reddit meme communities (r/memes, r/dankmemes, ...) via their
  public JSON endpoints, with a Refresh button to pull fresh posts.
- Ranking system:
  - **Hot** — Reddit-style time-decayed ranking of (platform score + community votes).
  - **Top** — all-time score ranking.
  - **New** — newest first.
  - **Community Leaderboard** — memes ranked by a Wilson-score "dankness" rating
    from user votes.
- One vote per browser (cookie-based voter id); votes can be changed or removed.
- Preferences (per browser, saved automatically):
  - **Mild NSFW (18+)** toggle — opt in to 18+-flagged memes. Explicit/graphic
    sexual content, gore, and hate are hard-blocked regardless of the toggle.
  - **Theme boosts** — dark humor, dark tech humor, American dad references,
    and Rick and Morty references. Enabled themes are auto-tagged on meme
    titles and boost matching memes in the ranking.
- Content moderation: a blocklist filters hate speech, slurs, graphic sexual
  content, gore, and abuse. Dark humor is allowed; hate and explicit content
  are not. Users can report memes.

## Run

Requires Python 3.8+ (standard library only, no pip installs).

```bash
cd meme-rank-app
python3 seed.py        # optional: load demo memes for offline testing
python3 app.py         # serves on http://127.0.0.1:8000
```

Open http://127.0.0.1:8000 in a browser. Click **Refresh** to fetch live memes
from the internet (needs outbound network access to reddit.com).

## API

- `GET /api/memes?sort=hot|top|new&q=...&refresh=1` — ranked meme list.
- `GET /api/leaderboard` — community-curated top memes.
- `POST /api/vote` — `{"meme_id": "...", "dir": 1|-1|0}` (1 up, -1 down, 0 remove).
- `GET /api/prefs` — current voter preferences.
- `POST /api/prefs` — `{"nsfw": bool, "themes": ["dark", "tech", "dad", "rickmorty"]}`.
- `POST /api/report` — `{"meme_id": "...", "reason": "..."}`.

## Notes

- Data is stored locally in `memes.db` (SQLite).
- The app binds to 127.0.0.1 only; it is not exposed publicly.
