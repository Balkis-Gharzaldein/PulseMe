"""Conservative date recovery: no current-year guesses, URL dates, or body scanning."""

import json
import re
from datetime import date, datetime, timedelta

from app.schemas.publication import PublicationDate
from app.utils.dates import ensure_utc, parse_datetime, utcnow

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MONTHS = {"يناير": "January", "فبراير": "February", "مارس": "March", "أبريل": "April",
           "ابريل": "April", "مايو": "May", "يونيو": "June", "يوليو": "July",
           "أغسطس": "August", "اغسطس": "August", "سبتمبر": "September",
           "أكتوبر": "October", "اكتوبر": "October", "نوفمبر": "November", "ديسمبر": "December"}
_UNITS = {
    "minute": (60, "minute"), "minutes": (60, "minute"), "min": (60, "minute"),
    "m": (60, "minute"), "دقيقة": (60, "minute"), "دقيقه": (60, "minute"),
    "دقائق": (60, "minute"), "hour": (3600, "hour"), "hours": (3600, "hour"),
    "h": (3600, "hour"), "hr": (3600, "hour"), "ساعة": (3600, "hour"),
    "ساعه": (3600, "hour"), "ساعات": (3600, "hour"), "day": (86400, "day"),
    "days": (86400, "day"), "d": (86400, "day"), "يوم": (86400, "day"),
    "يوما": (86400, "day"), "أيام": (86400, "day"), "ايام": (86400, "day"),
    "week": (604800, "day"), "weeks": (604800, "day"), "أسبوع": (604800, "day"),
    "اسبوع": (604800, "day"), "أسابيع": (604800, "day"),
}
_DUALS = {"ساعتين": (7200, "hour"), "يومين": (172800, "day"),
          "دقيقتين": (120, "minute"), "أسبوعين": (1209600, "day")}


def reported_date(value, source: str, now: datetime | None = None) -> PublicationDate:
    now = ensure_utc(now or utcnow())
    original = str(value).strip() if value is not None else ""
    normalized = original.translate(_DIGITS).replace("،", ",")
    for arabic, english in _MONTHS.items():
        normalized = normalized.replace(arabic, english)
    precision = "timestamp"
    if isinstance(value, (datetime, date)):
        parsed = parse_datetime(value)
        precision = "timestamp" if isinstance(value, datetime) else "day"
    else:
        # Require an explicit year, month and day. dateutil otherwise fills missing
        # parts from today's date, which would fabricate publication information.
        iso = bool(re.match(r"^\d{4}-\d{2}-\d{2}(?:T|\s|$)", normalized))
        named = (bool(re.search(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)",
                                normalized, re.I)) and
                 bool(re.search(r"\b\d{4}\b", normalized)) and
                 bool(re.search(r"\b\d{1,2}\b", normalized)))
        if not iso and not named:
            return PublicationDate()
        parsed = parse_datetime(normalized)
        precision = "timestamp" if re.search(r"\d{1,2}:\d{2}", normalized) else "day"
    if parsed is None or parsed > now + timedelta(days=1):
        return PublicationDate()
    return PublicationDate(published_at=parsed, date_source=source, date_precision=precision,
                           date_original_text=original[:200], date_observed_at=now)


def relative_date(value: str, now: datetime) -> PublicationDate:
    text = " ".join(value.translate(_DIGITS).lower().split()).strip(" .،")
    marked = bool(re.match(r"^(?:منذ|قبل)\s+", text) or re.search(r"\s+ago$", text))
    text = re.sub(r"^(?:منذ|قبل)\s+", "", text)
    text = re.sub(r"\s+ago$", "", text)
    seconds, precision = None, "unknown"
    if text in {"أمس", "امس", "yesterday"}:
        seconds, precision = 86400, "day"
    elif text in {"اليوم", "today"}:
        seconds, precision = 0, "day"
    elif text in _DUALS:
        seconds, precision = _DUALS[text]
    else:
        match = re.fullmatch(r"(\d{1,4})\s*([^\d]+)", text)
        if not match and not marked:
            return PublicationDate()
        amount = int(match[1]) if match else 1
        unit = match[2].strip() if match else text
        if unit in _UNITS:
            multiplier, precision = _UNITS[unit]
            seconds = amount * multiplier
    if seconds is None or seconds > 366 * 86400:
        return PublicationDate()
    return PublicationDate(
        published_at=ensure_utc(now) - timedelta(seconds=seconds),
        date_source="search_relative", date_precision=precision, date_is_estimated=True,
        date_original_text=value[:200], date_observed_at=now,
    )


def search_publication(item: dict, now: datetime | None = None) -> PublicationDate:
    now = now or utcnow()
    for key in ("publishedDate", "published_at", "pubdate", "published_time", "date"):
        parsed = reported_date(item.get(key), "search", now)
        if parsed.published_at:
            return parsed
    metadata = item.get("metadata")
    if isinstance(metadata, str):
        # Engine metadata separates its time label and source name with '|'.
        # Never search article bodies/snippets for dates about unrelated events.
        fragments = [part.strip() for part in metadata.split("|")]
        for fragment in fragments:
            parsed = reported_date(fragment.strip(), "search", now)
            if parsed.published_at:
                return parsed
        for fragment in fragments:
            parsed = relative_date(fragment.strip(), now)
            if parsed.published_at:
                return parsed
    return PublicationDate()


def publisher_publication(soup, now: datetime | None = None) -> PublicationDate:
    now = now or utcnow()
    published, modified = [], []

    def visit(node):
        if isinstance(node, list):
            for value in node:
                visit(value)
        elif isinstance(node, dict):
            types = node.get("@type", [])
            types = [types] if isinstance(types, str) else types
            types = types if isinstance(types, list) else []
            if any(str(t).lower().endswith(("article", "blogposting")) for t in types):
                published.append(node.get("datePublished"))
                modified.append(node.get("dateModified"))
            for key in ("@graph", "mainEntity"):
                if key in node:
                    visit(node[key])

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            visit(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError):
            continue
    for selector in ('meta[property="article:published_time"]', 'meta[itemprop="datePublished"]',
                     'meta[name="pubdate"]', 'meta[name="datePublished"]'):
        published.extend(tag.get("content") for tag in soup.select(selector))
    for selector in ('meta[property="article:modified_time"]', 'meta[property="og:updated_time"]',
                     'meta[itemprop="dateModified"]'):
        modified.extend(tag.get("content") for tag in soup.select(selector))
    for tag in soup.select('time[itemprop="datePublished"][datetime], '
                           'article header time[datetime], article time.published[datetime], '
                           'article time[pubdate][datetime]'):
        if tag.find_parent(["aside", "footer", "nav"]) or tag.find_parent(
            class_=lambda value: value and "comment" in str(value).lower()
        ):
            continue
        if "modified" not in str(tag.get("itemprop", "")).lower() and not any(
            "updat" in str(part).lower() for part in tag.get("class", [])
        ):
            published.append(tag.get("datetime"))
    publication = next((p for value in published if
                        (p := reported_date(value, "publisher", now)).published_at),
                       PublicationDate())
    modification = next((p.published_at for value in modified if
                         (p := reported_date(value, "publisher", now)).published_at), None)
    if modification and (not publication.published_at or modification >= publication.published_at):
        publication.modified_at = modification
    return publication


def merge_publication(article, evidence: dict):
    """A cached unknown/estimate must never erase a reported publication date."""
    evidence = PublicationDate.model_validate(evidence).model_dump()
    priorities = {"unknown": 0, "search_relative": 1, "search": 2, "publisher": 3, "rss": 4}
    updates = {}
    if evidence.get("modified_at"):
        updates["modified_at"] = evidence["modified_at"]
    if evidence.get("published_at") and (
        not article.published_at or priorities.get(evidence.get("date_source"), 0) >
        priorities.get(article.date_source, 0)
    ):
        updates.update({key: evidence.get(key) for key in PublicationDate.model_fields})
        if evidence.get("modified_at") is None and article.modified_at:
            updates["modified_at"] = article.modified_at
    return article.model_copy(update=updates)
