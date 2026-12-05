# Hosting rogu on cPanel (Passenger)

cPanel runs Python apps through Passenger, which expects a WSGI entry point —
`wsgi.py` in this repo provides it. No pip installs are needed (stdlib only).

## Steps

1. **Upload the code.** In cPanel → *File Manager*, upload the repo into a folder
   (e.g. `/home/<user>/rogu`), or `git clone` it via SSH/Terminal if available.
   Make sure the folder is writable by the app user (rogu writes `memes.db` there).
2. **Create the Python app.** cPanel → *Setup Python App* → *Create Application*:
   - Python version: 3.12 (or newest available)
   - Application mode: **Production**
   - Application root: `/home/<user>/rogu`
   - Application URL: pick a subdomain, e.g. `rogu.example.com`
   - Application startup file: `wsgi.py`
   - Application entry point: `application`
   - Click **Create**, then **Run pip install** only if you added requirements (you don't need any).
3. **Open the site.** Visit `https://rogu.example.com` — the UI loads, and
   `https://rogu.example.com/api/memes?sort=hot` returns JSON.
4. **Seed demo data (optional).** cPanel → *Terminal*:
   `cd ~/rogu && python3 seed.py` (creates `memes.db` with 22 demo memes).
   Click **Refresh** in the UI to pull live memes from Reddit (needs outbound
   HTTPS to reddit.com, which most shared hosts allow).
5. **Chat bot adapter (optional).** Create a *second* Python app the same way on
   another subdomain (e.g. `chat.example.com`, startup file `chat_adapter_wsgi.py`
   or run it as its own app) with environment variables:
   - `ROGU_API_URL=https://rogu.example.com`
   - `GOOGLE_CHAT_BEARER_TOKEN=<secret>` / `SLACK_VERIFICATION_TOKEN=<secret>`

   On shared cPanel hosting you can't open arbitrary ports, so run the adapter
   as its own Passenger app on a subdomain and point the chat platform's
   webhook/URL at `https://chat.example.com/slack` or `/googlechat`.

## Notes

- `app.py` (the standalone server) is for local use; on cPanel Passenger serves
  `wsgi.py` directly, so don't run `app.py` there.
- SQLite (`memes.db`) lives in the app root and persists across restarts.
- If Passenger shows "Errno 13" or similar, check that the app root is writable
  and that the startup file name matches exactly.
