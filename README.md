# zinduka-tasks

A simple to-do list web app with user accounts, built by **Team Zinduka** for the ATF AI Challenge warm-up.

- **Live app:** https://zinduka-tasks.vercel.app <!-- update if Vercel assigns a different URL -->
- **Source:** https://github.com/economistninja/zinduka-tasks

## What it does

- **Accounts:** sign up with email and password, log in, log out. You stay logged in across refreshes for 7 days or until you log out.
- **Lists:** create, rename and delete lists (deleting asks you to confirm first). You only ever see your own lists.
- **Items:** add, edit and delete items. Tap the circle to tick an item off, and tap it again to undo. Done items are struck through and move to the bottom.
- **Open counts:** every list shows how many items are still open.
- Works on phones and desktop browsers. No JavaScript needed.

## Stack

| Part | Choice |
|---|---|
| Language / framework | Python 3.14, Flask 3 (server-rendered HTML) |
| Auth | Flask-Login sessions, Werkzeug scrypt password hashing |
| Database | Postgres on [Neon](https://neon.tech) in production; SQLite locally. SQLAlchemy ORM |
| Forms / CSRF | Flask-WTF |
| Hosting | [Vercel](https://vercel.com) Python runtime (serverless), configured by [vercel.json](vercel.json). [render.yaml](render.yaml) is kept as a fallback |

```
app/
  __init__.py   app factory, HTTPS redirect, security headers, /healthz, table creation
  config.py     settings from env vars; DATABASE_URL handling and pool settings
  auth.py       sign-up, login, logout
  lists.py      lists and items (every query is scoped to the logged-in user)
  models.py     User -> TodoList -> Item
  throttle.py   limits failed login attempts
  templates/    Jinja HTML
tests/          unit tests (unittest)
wsgi.py         entrypoint: exposes `app` (auto-detected by Vercel; `gunicorn wsgi:app` elsewhere)
```

## Run it locally

You need Python 3.12 or newer and git. No database server is needed: locally the app uses a SQLite file.

```bash
git clone https://github.com/economistninja/zinduka-tasks.git
cd zinduka-tasks
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# Windows (Git Bash):   source .venv/Scripts/activate
# macOS / Linux:        source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # Windows PowerShell: copy .env.example .env
flask --app wsgi run --debug
```

Open http://127.0.0.1:5000, sign up, and you're in. The database is created automatically at `instance/app.db`.

To use Postgres locally instead, set `DATABASE_URL` in `.env` (see [.env.example](.env.example)).

### Tests

```bash
python -m unittest discover -s tests -v
```

The tests cover sign-up, login and logout; lists and items; per-user isolation (including URL and request-body tampering and forged cookies); server-side persistence; HTTPS, security headers and login throttling.

## Deploying (Vercel + Neon)

1. **Neon:** create a project and copy its connection string (`postgresql://…?sslmode=require`). The pooled string (host contains `-pooler`) is the best fit for serverless; the direct one also works.
2. **Vercel:** choose **Add New → Project** and import this repo. No build settings are needed:
   - Vercel detects Flask from `requirements.txt`, uses `wsgi.py` (which exposes `app`) as the entrypoint, and picks Python 3.14 from [.python-version](.python-version).
   - Under **Environment Variables** (Production), add the three variables in the table below, then deploy.
3. Tables are created automatically on the first request after a deploy. A Postgres advisory lock stops simultaneous cold starts from racing each other. Every push to `main` redeploys.
4. `/healthz` returns `{"status": "ok"}` when the app and database are reachable.

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | yes (prod) | Signs session cookies. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(64))"`. The app refuses to start in production without it. |
| `DATABASE_URL` | yes (prod) | Neon connection string. `postgres://` and `postgresql://` are converted to the psycopg 3 driver automatically. The app refuses to start on Vercel without it. Leave it unset locally to use SQLite. |
| `FORCE_HTTPS` | yes (prod) | `1` = redirect HTTP to HTTPS, send HSTS, and make cookies HTTPS-only. |

**Serverless database settings** (in [app/config.py](app/config.py)): each instance keeps a small pool (1 idle connection, up to 4 more under load). Connections are checked before use (`pool_pre_ping`) and recycled after 5 minutes, so a frozen instance or a Neon compute that scaled to zero doesn't cause errors. Server-side prepared statements are off, so Neon's PgBouncer pooler is safe to use.

### Fallback: Render

[render.yaml](render.yaml) still works: on Render choose **New → Blueprint**, pick this repo, and paste the Neon string for `DATABASE_URL`. Render generates `SECRET_KEY` and runs gunicorn.

## Security

- **Passwords** are hashed with scrypt (Werkzeug) and never stored or logged in plain text. Minimum length is 8 characters.
- **Secrets** come from environment variables only (set in the Vercel dashboard). `.env` is git-ignored, and no secret has ever been committed.
- **HTTPS everywhere:** HTTP requests are redirected to HTTPS, HSTS is sent, and the session cookie is `Secure`, `HttpOnly` and `SameSite=Lax`.
- **Data isolation:** every list and item lookup is filtered by the logged-in user. Another user's list or item returns the same 404 as one that doesn't exist. Ownership comes from the session, never from the request.
- **CSRF tokens** are required on every form, including logout, toggle and delete, which are POST-only.
- **Login throttling:** 5 failed attempts per email and IP lock that pair out for 15 minutes. Error messages don't reveal whether an email is registered.
- **Headers:** a strict Content-Security-Policy (no scripts at all), `X-Frame-Options: DENY`, `nosniff`, and `Cache-Control: no-store` on signed-in pages, so the Back button doesn't reveal lists after logout.

## Known limitations

- The login throttle is kept in memory for each instance. On serverless, instances come and go and each keeps its own count, so it slows casual guessing but is not a hard limit. A shared store (Postgres or Redis) would make it exact.
- Tables are created at startup (`db.create_all()`). If the schema starts changing, the next step would be migrations (Alembic).
- After a period without traffic, the first request takes a little longer (a serverless cold start, plus Neon waking up).

## Team

Team Zinduka, ATF AI Challenge warm-up.
