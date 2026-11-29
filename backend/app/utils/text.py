"""Text normalisation helpers shared by cleaning, matching and deduplication."""

from __future__ import annotations

import html
import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_TATWEEL_RE = re.compile(r"\u0640+")
_NON_WORD_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_LATIN_KEYWORD_RE = re.compile(r"[a-z0-9 ]+")

_ALEF_VARIANTS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا"})
_YEH_VARIANTS = str.maketrans({"ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"})


def normalize_whitespace(text: str) -> str:
    """Collapse whitespace while keeping meaningful line breaks."""

    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = _CONTROL_RE.sub("", text)
    lines = [normalize_line(line) for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def normalize_line(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


def clean_plain_text(text: str | None) -> str | None:
    if text is None:
        return None
    decoded = html.unescape(text)
    cleaned = normalize_whitespace(decoded)
    return cleaned or None


def normalize_for_matching(text: str | None) -> str:
    """Normalise Arabic/English text for keyword matching (not for storage)."""

    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.casefold()
    text = _ARABIC_DIACRITICS_RE.sub("", text)
    text = _TATWEEL_RE.sub("", text)
    text = text.translate(_ALEF_VARIANTS).translate(_YEH_VARIANTS)
    text = _NON_WORD_RE.sub(" ", text)
    return normalize_line(text)


def normalize_for_hash(text: str | None) -> str:
    """Aggressive normalisation used only to compute deduplication hashes."""

    return normalize_for_matching(text)


def contains_keyword(text: str | None, keyword: str) -> bool:
    """Return True when the normalised keyword appears in the normalised text.

    Latin keywords use word boundaries so short terms such as ``AI`` do not
    match inside unrelated words like ``said`` or ``chairman``.  Arabic keeps
    substring matching because of its attached prefixes and suffixes.
    """

    needle = normalize_for_matching(keyword)
    if not needle:
        return False
    haystack = normalize_for_matching(text)
    if _LATIN_KEYWORD_RE.fullmatch(needle):
        pattern = rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])"
        return re.search(pattern, haystack) is not None
    return needle in haystack


def first_matching_keyword(text: str | None, keywords: list[str]) -> str | None:
    for keyword in keywords:
        if contains_keyword(text, keyword):
            return keyword
    return None


def truncate(text: str | None, max_length: int) -> str | None:
    if text is None:
        return None
    if len(text) <= max_length:
        return text
    return text[:max_length].rstrip()
