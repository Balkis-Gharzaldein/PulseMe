from app.schemas.article import ContentType, RawArticle, SourceType
from app.services.cleaning_service import CleaningService, strip_html


def test_strip_html_removes_scripts_navigation_and_entities() -> None:
    html = """
    <html><body>
      <nav>قائمة التنقل</nav>
      <script>alert('x')</script>
      <article>
        <h1>عنوان &amp; مهم</h1>
        <p>نص عربي، مع علامات ترقيم: «اختبار»؟</p>
      </article>
      <footer>حقوق</footer>
    </body></html>
    """
    text = strip_html(html)
    assert "alert" not in text
    assert "قائمة التنقل" not in text
    assert "حقوق" not in text
    assert "عنوان & مهم" in text
    assert "«اختبار»؟" in text


def test_strip_html_preserves_arabic_diacritics_and_punctuation() -> None:
    text = strip_html("<p>مُحَمَّد يكتب: «الذكاء الاصطناعي».</p>")
    assert "مُحَمَّد" in text
    assert "«الذكاء الاصطناعي»." in text


def test_clean_full_article_detects_language_and_content_type() -> None:
    service = CleaningService()
    raw = RawArticle(
        title="<b>الذكاء الاصطناعي</b>",
        content="<p>محتوى المقال الكامل.</p>",
        excerpt="<p>ملخص</p>",
        source_name="Test",
        source_url="https://example.com/a",
        source_type=SourceType.RSS,
    )
    cleaned = service.clean(raw)
    assert cleaned.title == "الذكاء الاصطناعي"
    assert cleaned.content == "محتوى المقال الكامل."
    assert cleaned.excerpt == "ملخص"
    assert cleaned.content_type == ContentType.FULL
    assert cleaned.language == "ar"


def test_clean_excerpt_only_is_distinguished_from_full_content() -> None:
    service = CleaningService()
    raw = RawArticle(
        title="Technology news",
        excerpt="<p>Short summary.</p>",
        source_name="Test",
        source_url="https://example.com/b",
        source_type=SourceType.RSS,
    )
    cleaned = service.clean(raw)
    assert cleaned.content is None
    assert cleaned.excerpt == "Short summary."
    assert cleaned.content_type == ContentType.EXCERPT
    assert cleaned.language == "en"


def test_clean_metadata_only_and_missing_title() -> None:
    service = CleaningService()
    raw = RawArticle(
        title=" ",
        source_name="Test",
        source_url="https://example.com/c",
        source_type=SourceType.GDELT,
    )
    cleaned = service.clean(raw)
    assert cleaned.title == "Untitled"
    assert cleaned.content is None
    assert cleaned.excerpt is None
    assert cleaned.content_type == ContentType.METADATA
    assert cleaned.language == "unknown"
