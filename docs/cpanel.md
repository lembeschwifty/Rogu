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

## "Phusion Passenger" (generic) instead of "Setup Python App"

Some hosts only show a generic **Phusion Passenger** app with just *Application
root* and *Startup file* — no Python version or entry point fields. That still
works:

- **Application root:** `/home/<user>/rogu`
- **Startup file:** `passenger_wsgi.py` (shim included in this repo; it just
  re-exports `application` from `wsgi.py`). If the UI insists on `wsgi.py`,
  that works too — the default entry point `application` exists there as well.
- Passenger picks the system Python 3; rogu needs 3.6+ (works on 3.6.8).
  No pip packages to install.
- Environment variables (adapter app): add them via the app panel's env-var
  fields if present, otherwise put them in an `.htaccess` in the app root:
  `SetEnv ROGU_API_URL https://rogu.example.com`
- Restart the app, then check `https://<domain>/api/sources` for JSON.

## Daily search: scheduler + cron fallback

rogu's built-in scheduler runs a refresh once ~15 s after the app starts and
then daily at `REFRESH_HOUR` (default 03:00 server time). The header shows
"daily search scheduled at HH:00 · last search <time> (N new memes)".

If Passenger kills the idle process, the in-process scheduler can't fire — so
also add a **cron job** (cPanel → *Cron Jobs*) that hits the refresh endpoint
daily at your off-peak hour:

```
0 3 * * * curl -s "https://rogu.example.com/api/memes?sort=hot&refresh=1" > /dev/null
```

## Notes

- `app.py` (the standalone server) is for local use; on cPanel Passenger serves
  `wsgi.py` directly, so don't run `app.py` there.
- SQLite (`memes.db`) lives in the app root and persists across restarts.
- If Passenger shows an error page, read the app's **error log** in the same
  panel. Usual causes: wrong startup-file name, non-writable app root
  (fix: File Manager → app folder → Permissions 755), or a Python syntax error
  (test locally first with `python3 -c "import wsgi"`).
