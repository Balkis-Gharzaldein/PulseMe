from __future__ import annotations

from app.utils.text import contains_keyword


def test_latin_keyword_requires_word_boundaries() -> None:
    assert contains_keyword("The chairman said AI will change education", "AI")
    assert contains_keyword("AI-powered tools are here", "AI")
    assert contains_keyword("ai is everywhere", "AI")


def test_latin_keyword_does_not_match_inside_words() -> None:
    assert not contains_keyword("The chairman said nothing", "AI")
    assert not contains_keyword("AIs are useful", "AI")
    assert not contains_keyword("air travel", "AI")


def test_arabic_keyword_keeps_substring_matching() -> None:
    assert contains_keyword("أدوات الذكاء الاصطناعي في التعليم", "الذكاء الاصطناعي")
    assert contains_keyword("معلومات عن الذكاء الاصطناعي", "الذكاء")
    assert contains_keyword("تقنيات الذكاء الاصطناعي", "الاصطناعي")


def test_empty_keyword_never_matches() -> None:
    assert not contains_keyword("anything", "")
    assert not contains_keyword("anything", "   ")
