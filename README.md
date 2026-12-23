# zinduka-tasks

[![tests](https://github.com/economistninja/zinduka-tasks/actions/workflows/tests.yml/badge.svg)](https://github.com/economistninja/zinduka-tasks/actions/workflows/tests.yml)

A simple to-do list web app with user accounts, built by **Team Zinduka** for the ATF AI Challenge warm-up.

- **Live app:** https://zinduka-tasks.vercel.app
- **Demo account (for judges):** `atf.judge@zinduka-demo.test` / `eIOuOj-UxCVmW-awsFfy-OgP8Qq`. It's shared, so please don't change its data. Sign up with any email to try the app with your own lists.
- **Source:** https://github.com/economistninja/zinduka-tasks
- **Hosting:** Hosted on Vercel, database on Neon (Frankfurt). The app's functions also run in Frankfurt (`fra1`), next to the database.

## What we built

- **Accounts:** sign up with email and password, log in, log out. You stay logged in across refreshes for 7 days or until you log out.
- **Lists:** create, rename and delete lists (deleting asks you to confirm first). You only ever see your own lists.
- **Items:** add, edit and delete items. Tap the circle to tick an item off, and tap it again to undo. Done items are struck through and move to the bottom.
- **Open counts:** every list shows how many items are still open.
- Works on phones and desktop browsers, and without JavaScript. Two small scripts add drag and drop and screen-reader announcements on top.

## Stretch goals

All six are built, tested and live:

1. **CI:** GitHub Actions runs the whole test suite on every push and pull request, on SQLite and on a real Postgres 17.
2. **Filters and clear completed:** each list has All / Open / Done tabs with counts. "Clear completed" removes this list's done items after a confirmation page.
3. **Due dates:** items can have an optional due date. Overdue items are highlighted in red ("Overdue · was due Mon 21 Dec"), items due today in amber, and the lists page shows how many are overdue. The new column was added with a safe migration that kept all existing data.
4. **Reordering:** drag items into any order on desktop, or use the ↑ ↓ buttons (keyboard and phones). The order is saved on the server, so it is the same on every device. Open and done items keep their own groups.
5. **Dark mode:** follows the device's light or dark setting by default. The "Theme: Auto / Dark / Light" button in the header overrides it, and the browser remembers the choice for a year. The theme is applied on the server, so there is no flash of the wrong colours.
6. **Accessibility pass:**
   - Everything works by keyboard. A skip link comes first and every control has a clear focus ring.
   - Every field has a label, and every button says which item it acts on ("Delete: Buy milk").
   - Each change is announced to screen readers: added, ticked off, moved "2 of 3", deleted.
   - After a tick, move or delete, focus stays where you were. A form error moves focus to the field to fix.
   - Error pages are styled.
   - All colours pass WCAG AA contrast in both themes, checked by an automated test.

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
  migrations.py safe, additive schema changes for the live database
  prefs.py      theme choice (Auto / Dark / Light), kept in a cookie
  throttle.py   limits failed login attempts
  templates/    Jinja HTML
  static/       style.css (light and dark), reorder.js (drag and drop), a11y.js (focus and announcements)
tests/          pytest suite
wsgi.py         entrypoint: exposes `app` (auto-detected by Vercel; `gunicorn wsgi:app` elsewhere)
```

## Run it locally

You need **Python 3.12 or newer** and **git**. No database server is needed: locally the app stores data in a SQLite file (`instance/app.db`), created on first run.

### Windows (PowerShell)

```powershell
git clone https://github.com/economistninja/zinduka-tasks.git
cd zinduka-tasks
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
copy .env.example .env
flask --app wsgi run --debug
```

### Linux / macOS

```bash
git clone https://github.com/economistninja/zinduka-tasks.git
cd zinduka-tasks
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
flask --app wsgi run --debug
```

Then open http://127.0.0.1:5000 and sign up.

`.env` holds local settings only and is git-ignored. To try the app against Postgres instead of SQLite, set `DATABASE_URL` in it (see [.env.example](.env.example)).

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover sign-up, login and logout errors; the signed-out redirect; list and item create, edit, tick and delete; server-side persistence; HTTPS, security headers and login throttling; and above all **per-user isolation**. [tests/test_route_isolation.py](tests/test_route_isolation.py) walks every route in the app automatically, so routes added later are covered too, and checks that another user gets 404 for every method and that nothing changes.

The stretch goals have their own tests: filters, due dates, reordering, migrations (an upgrade of a copy of the live schema with data), the theme toggle, WCAG contrast for both themes read from the CSS, and an accessibility sweep of every page (labels, button names, headings, skip link, announcements).

To run them against Postgres instead of SQLite, set `TEST_DATABASE_URL` to an empty, throwaway database.

**CI:** [GitHub Actions](.github/workflows/tests.yml) runs the suite on every push and pull request, twice: on SQLite and on a real Postgres 17 service.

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
- **Headers:** a strict Content-Security-Policy (only the app's own script file; no inline scripts), `X-Frame-Options: DENY`, `nosniff`, and `Cache-Control: no-store` on signed-in pages, so the Back button doesn't reveal lists after logout.

## Known issues

- **Login throttling is approximate on Vercel.** Failed logins are counted in memory per serverless instance, so the 5-attempt lockout slows down password guessing but isn't a hard limit. A shared store (a Postgres table or Redis) would make it exact.
- **First request after a quiet period is slow** (a few seconds): a serverless cold start plus Neon waking its compute. Later requests are fast.
- **Accounts can't be deleted or have their password reset** from the app. There's no email sending, so no "forgot password" flow.
- **Schema changes need a migration.** Tables are created automatically on first run, but `create_all` never alters existing tables, so new columns must be added by an explicit migration.
- **"Today" and "overdue" use one time zone** (`APP_TIMEZONE`, default Africa/Nairobi), not each user's own.
- **Drag and drop is for a mouse on desktop.** Browsers don't support it on touch screens. On phones, and by keyboard, use the ↑ ↓ buttons.
- **Accessibility was checked with automated tests and keyboard-only use in a real browser,** but not yet with a screen reader such as NVDA or VoiceOver.
- **The theme choice is per browser** (a cookie), not saved to the account.
- **Deleting a single item is immediate, with no undo.** Deleting a list and clearing completed items both ask first.
- **Every action reloads the page.** That keeps the app working without JavaScript, but it isn't as smooth as an app that updates in place.
- **Forms need the browser's `Referer` header over HTTPS** (part of CSRF protection). Every normal browser sends it, but a privacy extension that strips it will cause "Bad Request" on form submits.

## Team

Team Zinduka, ATF AI Challenge warm-up.
