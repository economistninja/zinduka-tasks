# zinduka-tasks
ATF warm-up: to-do list web app with user accounts

Built by Team Zinduka for the ATF AI Challenge warm-up.

## Stack
Flask · Flask-Login · SQLAlchemy (SQLite locally, Postgres in production) · Flask-WTF (CSRF) · gunicorn

## Run locally
```bash
python -m venv .venv && .venv/Scripts/activate   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                              # then set SECRET_KEY
flask --app wsgi run --debug
```

## Tests
```bash
python -m unittest discover -s tests -v
```

## Security notes
- Passwords hashed with Werkzeug's scrypt; never stored in plain text.
- CSRF tokens on every form, including logout (POST only).
- Session cookie is HttpOnly, SameSite=Lax, Secure in production, expires after 7 days.
- Login errors don't reveal whether an email is registered; `next=` redirects are limited to this site.
- Pages for signed-in users are sent with `Cache-Control: no-store`, so Back after logout doesn't show list data.
