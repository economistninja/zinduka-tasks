"""WCAG AA contrast for both colour themes, read straight from style.css.

Text pairs need 4.5:1; control outlines and icons need 3:1 (WCAG 1.4.11).
"""
import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "style.css").read_text()


def _block(selector_regex):
    match = re.search(selector_regex + r"\s*\{([^}]*)\}", CSS)
    assert match, selector_regex
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", match.group(1)))


LIGHT = _block(r":root")
DARK = _block(r':root\[data-theme="dark"\]')
DARK_AUTO = _block(r':root:not\(\[data-theme="light"\]\)')


def _luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


TEXT_PAIRS = [
    ("text", "bg"), ("text", "card"), ("muted", "bg"), ("muted", "card"),
    ("accent", "bg"), ("accent", "card"), ("accent", "info-bg"), ("accent-dark", "info-bg"),
    ("on-accent", "accent"), ("on-accent", "accent-dark"),
    ("error", "card"), ("error", "bg"), ("error", "error-bg"), ("on-error", "error"), ("on-error", "error-hover"),
    ("ok", "card"), ("ok", "ok-bg"), ("today-text", "today-bg"), ("text", "info-bg"),
]
UI_PAIRS = [("control", "card"), ("control", "bg"), ("accent", "card")]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("fg,bg", TEXT_PAIRS)
def test_text_contrast(theme, fg, bg):
    colours = LIGHT if theme == "light" else DARK
    assert ratio(colours[fg], colours[bg]) >= 4.5, f"{theme}: --{fg} on --{bg}"


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("fg,bg", UI_PAIRS)
def test_control_contrast(theme, fg, bg):
    colours = LIGHT if theme == "light" else DARK
    assert ratio(colours[fg], colours[bg]) >= 3, f"{theme}: --{fg} on --{bg}"


def test_device_dark_mode_matches_chosen_dark_mode():
    assert DARK_AUTO == DARK


def test_both_themes_define_the_same_colours():
    assert set(LIGHT) == set(DARK)
