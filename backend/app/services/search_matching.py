"""Safe FTS expressions and transparent Arabic/English relevance scoring."""

import re
from datetime import datetime

from app.schemas.search import SearchArticle
from app.utils.dates import ensure_utc
from app.utils.text import contains_keyword, normalize_for_matching

STOPWORDS = set(
    "في من على عن الي الى مع هو هي هذا هذه ما هل كيف الذي التي و او ان "
    "تاثير استخدام دور اخبار احدث جديد اليوم news latest recent "
    "the a an of in on for and or to is how what with impact use".split()
)


def query_terms(keyword: str) -> list[str]:
    tokens = re.findall(r"[^\W_]+", normalize_for_matching(keyword))
    terms = [token for token in tokens if token not in STOPWORDS]
    return list(dict.fromkeys(terms or tokens))


def fts_expression(keywords: list[str], mode: str) -> str:
    groups = []
    for keyword in keywords:
        if mode == "phrase":
            value = normalize_for_matching(keyword).replace('"', '')
            if value:
                groups.append(f'"{value}"')
        else:
            terms = query_terms(keyword)
            if terms:
                groups.append("(" + " AND ".join(f'"{term}"' for term in terms) + ")")
    return " OR ".join(groups)


def rank_article(article: SearchArticle, keywords: list[str], now: datetime) -> SearchArticle:
    fields = [("title", article.title, 6), ("excerpt", article.excerpt, 3),
              ("content", article.content, 1)]
    score = 0.0
    matched = "none"
    for name, value, weight in fields:
        field_score = 0.0
        for keyword in keywords:
            if contains_keyword(value, keyword):
                field_score += weight * 2
            else:
                terms = query_terms(keyword)
                hits = sum(contains_keyword(value, term) for term in terms)
                if terms:
                    field_score += weight * hits / len(terms)
        if field_score and matched == "none":
            matched = name
        score += field_score
    if article.published_at:
        age = max(0, (now - ensure_utc(article.published_at)).total_seconds() / 86400)
        score += max(0, 1 - age / 30) * (0.5 if article.date_is_estimated else 1)
    return article.model_copy(update={"relevance_score": round(score, 4), "matched_in": matched})


def matches_query(article: SearchArticle, keywords: list[str], mode: str) -> bool:
    text = f"{article.title}\n{article.excerpt or ''}\n{article.content or ''}"
    if mode == "phrase":
        return any(contains_keyword(text, keyword) for keyword in keywords)
    return any(
        bool(terms := query_terms(keyword)) and all(contains_keyword(text, t) for t in terms)
        for keyword in keywords
    )
