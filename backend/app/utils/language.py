"""Lightweight language normalisation and Arabic detection."""

from __future__ import annotations

import re

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
LATIN_RE = re.compile(r"[A-Za-z]")

_LANGUAGE_ALIASES = {
    "arabic": "ar",
    "ar": "ar",
    "english": "en",
    "en": "en",
    "french": "fr",
    "fr": "fr",
    "spanish": "es",
    "es": "es",
    "german": "de",
    "de": "de",
    "undefined": "unknown",
    "und": "unknown",
    "unknown": "unknown",
}


def normalize_language(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if cleaned in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[cleaned]
    # Keep valid-looking ISO codes (e.g. ``ar``, ``en-US``) but normalise to
    # the primary subtag.  Unknown labels are preserved only when short.
    primary = re.split(r"[-_]", cleaned)[0]
    if len(primary) in {2, 3} and primary.isalpha():
        return primary
    return "unknown"


def detect_language(*texts: str | None) -> str:
    arabic = 0
    latin = 0
    for text in texts:
        if not text:
            continue
        arabic += len(ARABIC_RE.findall(text))
        latin += len(LATIN_RE.findall(text))
    if arabic == 0 and latin == 0:
        return "unknown"
    if arabic >= latin:
        return "ar"
    return "en"


def is_arabic(text: str | None) -> bool:
    return detect_language(text) == "ar"
