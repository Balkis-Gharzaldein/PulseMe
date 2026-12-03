"""Entity refinement tests require neither Torch nor model inference."""
from copy import deepcopy
from datetime import timedelta

import pytest

from app.database.models import AnalysisCache, ArticleAnalysis
from app.database.repository import ArticleRepository
from app.schemas.article import ArticleOut
from app.services.analysis_service import attach_analysis, prepare
from app.services.arabic_nlp import decode_entities, decode_word_entities, key_for
from app.services.entity_processing import PROCESSING_VERSION, normalize_entity, present_analysis
from app.utils.dates import utcnow
from tests.conftest import make_article
from tests.test_analysis import TEXT, item, worker


def span(text, surface, label='ORG', start=0):
    offset = text.index(surface, start)
    return dict(text=surface, label=label, start_char=offset, end_char=offset+len(surface),
                confidence=.9)


def test_subword_probability_aggregation_precedes_bio_without_changing_raw_spans():
    text = 'Claude AI'
    offsets = [(0, 0), (0, 2), (2, 3), (3, 5), (5, 6), (7, 8), (8, 9), (0, 0)]
    ids = [None, 0, 0, 0, 0, 1, 1, None]
    labels = {0: 'B-ORG', 1: 'I-ORG', 2: 'O'}
    probabilities = [[.9, .05, .05]]*8
    raw = decode_entities(text, offsets, ['B-ORG']*8, [.9]*8)
    assert [e['text'] for e in raw] == ['Cl', 'a', 'ud', 'e', 'A', 'I']
    words = decode_word_entities(text, offsets, ids, probabilities, labels)
    assert [e['text'] for e in words] == ['Claude', 'AI']
    assert all(text[e['start_char']:e['end_char']] == e['text'] for e in words)
    assert [e['text'] for e in raw] == ['Cl', 'a', 'ud', 'e', 'A', 'I']


def test_o_predictions_are_included_and_bio_keeps_multiword_entities():
    words = decode_word_entities('Claude', [(0, 2), (2, 3), (3, 6)], [0, 0, 0],
        [[.9, .05, .05], [.01, .01, .98], [.01, .01, .98]],
        {0: 'B-ORG', 1: 'I-ORG', 2: 'O'})
    assert words == []
    locations = decode_word_entities('أبو ظبي', [(0, 3), (4, 7)], [0, 1],
        [[.9, .05, .05], [.05, .9, .05]], {0: 'B-LOC', 1: 'I-LOC', 2: 'O'})
    assert locations[0]['text'] == 'أبو ظبي'


def test_cached_fragments_removed_but_short_names_and_acronyms_preserved():
    text = 'إنفيديا Claude CI Li AI علي إن يا a'
    entities = [span(text, s) for s in ['إن', 'يا', 'Cl', 'a', 'ude', 'CI', 'Li', 'AI']]
    entities += [span(text, 'علي', 'PER'), span(text, 'إن', start=20),
                 span(text, 'يا', start=20), span(text, 'a', start=len(text)-1)]
    raw = dict(status='success', entities=entities, processing_version='old',
               entity_groups=[dict(text='old-error')])
    before = deepcopy(raw)
    projected = present_analysis(raw, text)
    assert {e['text'] for e in projected['entity_groups']} == {'Claude', 'CI', 'Li', 'AI', 'علي'}
    assert projected['processing_version'] == PROCESSING_VERSION
    assert raw == before and projected['entities'] == entities


def test_normalization_deduplication_counts_and_mixed_language_offsets():
    text = '🙂 مُحَمَّد محمد AI AI'
    entities = [span(text, 'مُحَمَّد', 'PER'), span(text, 'محمد', 'PER'), span(text, 'AI')]
    entities += [span(text, 'AI', start=text.index('AI')+2), deepcopy(entities[0])]
    result = present_analysis(dict(status='cached', entities=entities), text)
    groups = result['entity_groups']
    assert [(e['text'], e['mention_count']) for e in groups] == [('مُحَمَّد', 2), ('AI', 2)]
    assert result['entity_processing']['duplicate_spans'] == 1
    assert groups[0]['variants'] == ['مُحَمَّد', 'محمد']
    assert normalize_entity('محافظة') != normalize_entity('محافظه')
    assert normalize_entity('علي') != normalize_entity('على')
    assert normalize_entity('إيران') != normalize_entity('ايران')
    assert normalize_entity('NVIDIA') == normalize_entity('Nvidia')
    assert len(result['entities']) == 5


def test_truncated_words_rejected_and_arabic_clitics_and_final_marks_retained():
    text = 'Claude وبكين محمدٌ'
    entities = [span(text, 'Cla'), span(text, 'بكين', 'LOC'), span(text, 'محمد', 'PER')]
    result = present_analysis(dict(status='analyzed', entities=entities), text)
    assert [e['text'] for e in result['entity_groups']] == ['بكين', 'محمد']


def test_legacy_touching_fragments_repair_acronyms_without_filling_o_gaps():
    text = 'CI Claude إنفيديا'
    entities = [dict(text=text[s:e], start_char=s, end_char=e, label=label, confidence=.9)
                for s, e, label in [(0, 1, 'ORG'), (1, 2, 'ORG'),
                                   (3, 5, 'ORG'), (5, 6, 'ORG'), (6, 9, 'ORG'),
                                   (10, 12, 'LOC'), (15, 17, 'LOC')]]
    result = present_analysis(dict(status='cached', entities=entities), text)
    assert [e['text'] for e in result['entity_groups']] == ['CI', 'Claude']
    assert result['entity_processing']['merged_fragment_spans'] == 3


@pytest.mark.asyncio
async def test_cache_view_refreshed_without_inference_or_raw_rewrite(session, settings):
    w = worker(settings)
    request = item()
    text, _ = prepare(request)
    payload = dict(entities=[span(text, text[:2])], processing_version='old',
                   model_version=w.engine.version, entity_groups=[dict(text='bad-old-view')])
    original = deepcopy(payload)
    key = key_for(text, w.engine.version)
    await session.merge(AnalysisCache(cache_key=key, result=payload,
                                     expires_at=utcnow()+timedelta(hours=72)))
    await session.commit()
    result, = await w.analyze(session, [request])
    assert w.engine.calls == 0 and result['status'] == 'cached'
    assert result['entity_groups'] == [] and result['processing_version'] == PROCESSING_VERSION
    assert (await session.get(AnalysisCache, key)).result == original


@pytest.mark.asyncio
async def test_archive_read_projects_existing_raw_analysis_without_reanalysis(session):
    article = await ArticleRepository(session).add(make_article(content=TEXT))
    text = article.title+'\n'+TEXT.strip()
    payload = dict(status='success', entities=[span(text, text[:2])])
    await session.merge(ArticleAnalysis(article_id=article.id, result=payload, text_snapshot=text))
    await session.commit()
    output, = await attach_analysis(session, [ArticleOut.model_validate(article)])
    assert output.analysis.entity_groups == []
    assert output.analysis.processing_version == PROCESSING_VERSION
    assert (await session.get(ArticleAnalysis, article.id)).result == payload


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['failed', 'skipped'])
async def test_missing_result_preserves_recorded_failure_or_skip_in_coverage(session, state):
    article = await ArticleRepository(session).add(make_article(content=TEXT))
    article.analysis_status = state
    article.analysis_error = 'inference_failed' if state == 'failed' else 'unsupported_language'
    await session.commit()
    output, = await attach_analysis(session, [ArticleOut.model_validate(article)])
    assert output.analysis.status == state
    assert output.analysis.reason == article.analysis_error


@pytest.mark.asyncio
async def test_current_failed_attempt_is_not_hidden_by_an_older_stale_result(session):
    article = await ArticleRepository(session).add(make_article(content=TEXT))
    old = dict(status='success', model_version='test-v1', entities=[])
    await session.merge(ArticleAnalysis(article_id=article.id, result=old,
                                        text_snapshot='old text'))
    article.analysis_status = 'failed'
    article.analysis_key = key_for(article.title+'\n'+TEXT.strip(), 'test-v1')
    article.analysis_error = 'inference_failed'
    await session.commit()
    output, = await attach_analysis(session, [ArticleOut.model_validate(article)], 'test-v1')
    assert output.analysis.status == 'failed'
    assert output.analysis.reason == 'inference_failed'
    assert (await session.get(ArticleAnalysis, article.id)).result == old
