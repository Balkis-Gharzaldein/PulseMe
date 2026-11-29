"""HTML/text cleaning and article field normalisation."""

from __future__ import annotations

import logging

from bs4 import BeautifulSoup

from app.schemas.article import ContentType, RawArticle
from app.utils.language import detect_language, normalize_language
from app.utils.text import clean_plain_text, truncate

logger = logging.getLogger("pulseme.cleaning")

_REMOVABLE_TAGS = (
    "script",
    "style",
    "noscript",
    "iframe",
    "svg",
    "canvas",
    "template",
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "nav",
    "header",
    "footer",
    "aside",
)

_TITLE_FALLBACK = "Untitled"


def strip_html(value: str | None) -> str:
    """Remove markup, scripts and navigation-like elements, then normalise text."""

    if not value:
        return ""
    try:
        soup = BeautifulSoup(value, "html.parser")
    except Exception:  # pragma: no cover - BeautifulSoup is very tolerant
        return clean_plain_text(value) or ""

    for tag in soup(_REMOVABLE_TAGS):
        tag.decompose()
    for comment in soup.find_all(string=lambda text: text.__class__.__name__ == "Comment"):
        comment.extract()

    text = soup.get_text(separator="\n")
    return clean_plain_text(text) or ""


def clean_title(value: str | None) -> str:
    cleaned = strip_html(value)
    return truncate(cleaned, 1000) or _TITLE_FALLBACK


def clean_author(value: str | None) -> str | None:
    cleaned = strip_html(value)
    if not cleaned:
        return None
    return truncate(cleaned, 500)


class CleaningService:
    """Normalise collector output without changing the meaning of Arabic text."""

    def clean(self, raw: RawArticle) -> RawArticle:
        title_text = strip_html(raw.title)
        title = truncate(title_text, 1000) or _TITLE_FALLBACK
        excerpt = strip_html(raw.excerpt) or None
        content = strip_html(raw.content) or None
        author = clean_author(raw.author)
        source_name = strip_html(raw.source_name) or raw.source_name

        if content:
            content_type = ContentType.FULL
        elif excerpt:
            content_type = ContentType.EXCERPT
        else:
            content_type = ContentType.METADATA

        language = normalize_language(raw.language)
        if not language or language == "unknown":
            language = detect_language(title_text, excerpt, content)

        if not excerpt and raw.excerpt and not content:
            logger.debug("excerpt_empty_after_cleaning", extra={"url": raw.source_url})

        return raw.model_copy(
            update={
                "title": title,
                "excerpt": excerpt,
                "content": content,
                "content_type": content_type,
                "author": author,
                "language": language,
                "source_name": source_name,
                "source_url": raw.source_url.strip(),
            }
        )
