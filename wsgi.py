"""WSGI entrypoint.

Vercel auto-detects this file and serves the `app` object as a Python
function; Render and local gunicorn run `gunicorn wsgi:app`.
"""
from app import create_app

app = create_app()
