"""Simple in-memory limit on failed logins, to slow down password guessing.

Counts failures per (email, client IP). After LOGIN_MAX_FAILURES inside
LOGIN_WINDOW_SECONDS, that pair is refused until the oldest failure ages out.
A successful login clears the count.

State is per process: with N gunicorn workers an attacker gets at most N times
the limit, and a restart resets it. That's an acceptable trade-off for an app
this size; a shared store (e.g. Redis) would be the next step.
"""
import threading
import time
from collections import defaultdict, deque

from flask import current_app

_failures = defaultdict(deque)
_lock = threading.Lock()


def _prune(attempts, now, window):
    while attempts and now - attempts[0] >= window:
        attempts.popleft()


def seconds_until_allowed(key):
    """0 if this key may try to log in now, otherwise how long to wait."""
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    limit = current_app.config["LOGIN_MAX_FAILURES"]
    now = time.monotonic()
    with _lock:
        attempts = _failures.get(key)
        if not attempts:
            return 0
        _prune(attempts, now, window)
        if len(attempts) < limit:
            return 0
        return int(window - (now - attempts[0])) + 1


def record_failure(key):
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    now = time.monotonic()
    with _lock:
        attempts = _failures[key]
        _prune(attempts, now, window)
        attempts.append(now)


def reset(key):
    with _lock:
        _failures.pop(key, None)


def reset_all():
    """For tests."""
    with _lock:
        _failures.clear()
