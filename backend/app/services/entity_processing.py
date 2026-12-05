"""Versioned read-time entity views. Raw predictions and offsets are never rewritten."""
import re
import unicodedata

PROCESSING_VERSION = 'entities-v1-word-boundaries'
_MARKS = re.compile(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')
_PARTICLES = {'إن', 'ان', 'أن', 'يا', 'في', 'من', 'على', 'إلى', 'الى', 'أو', 'او'}
_LABELS = {'PER', 'ORG', 'LOC', 'MISC'}
_COMPLETED = {'success', 'cached', 'analyzed', 'partial'}


def normalize_entity(value):
    """Orthographic equivalence only: no ة/ه, ى/ي, clitic or fuzzy alias merging."""
    value = _MARKS.sub('', unicodedata.normalize('NFKC', value))
    return ' '.join(value.split()).casefold()


def word_character(char):
    return bool(char) and (unicodedata.category(char)[0] in 'LNM' or char == '_')


def valid_entity(entity, text):
    start, end = entity.get('start_char', -1), entity.get('end_char', -1)
    surface = entity.get('text', '')
    if (entity.get('label') not in _LABELS or not 0 <= start < end <= len(text)
            or text[start:end] != surface or not surface.strip()):
        return False
    # Reject spans cut inside a word, rather than guessing the missing text/type.
    boundary = end
    while boundary < len(text) and unicodedata.category(text[boundary])[0] == 'M':
        boundary += 1
    if boundary < len(text) and word_character(text[boundary]) and word_character(text[end-1]):
        return False
    if start and word_character(text[start-1]) and word_character(text[start]):
        word_start = start
        while word_start and word_character(text[word_start-1]):
            word_start -= 1
        # Existing Arabic spans can correctly exclude an attached conjunction/preposition.
        prefix = text[word_start:start]
        if prefix not in {'و', 'ف', 'ب', 'ك', 'ل', 'وب', 'ول', 'فب', 'فل'} or not re.search(
                r'[\u0621-\u064a]', surface):
            return False
    normalized = normalize_entity(surface)
    if normalized in _PARTICLES or not any(unicodedata.category(c)[0] == 'L' for c in surface):
        return False
    if len(normalized) == 1 and not (surface.isascii() and surface.isupper()):
        return False
    return True


def present_analysis(result, text):
    """Apply current processing on every API/cache read without touching stored raw data."""
    result = dict(result)
    source = result.get('word_entities')
    if source is None:
        source = result.get('entities', [])
    groups, seen = {}, set()
    rejected = duplicates = merged = 0
    if result.get('status') in _COMPLETED and 'ner' not in result.get('task_errors', {}):
        # Legacy caches have no word logits. Repair only touching, same-type spans
        # within a word; never fill an unlabelled gap or guess conflicting labels.
        candidates, raw_seen = [], set()
        for entity in sorted(source, key=lambda e: (e['start_char'], e['end_char'], e['label'])):
            span = (entity['label'], entity['start_char'], entity['end_char'])
            if span in raw_seen:
                duplicates += 1
                continue
            raw_seen.add(span)
            start, end = entity['start_char'], entity['end_char']
            if not 0 <= start < end <= len(text) or text[start:end] != entity['text']:
                rejected += 1
                continue
            previous = candidates[-1] if candidates else None
            if (previous and previous['label'] == entity['label']
                    and previous['end_char'] == start
                    and word_character(text[start-1]) and word_character(text[start])):
                previous['end_char'] = end
                previous['text'] = text[previous['start_char']:end]
                previous['_scores'].append(entity['confidence'])
                previous['confidence'] = sum(previous['_scores'])/len(previous['_scores'])
                merged += 1
            else:
                candidates.append(dict(entity, _scores=[entity['confidence']]))
        for entity in candidates:
            if not valid_entity(entity, text):
                rejected += 1
                continue
            span = (entity['label'], entity['start_char'], entity['end_char'])
            if span in seen:
                duplicates += 1
                continue
            seen.add(span)
            key = (entity['label'], normalize_entity(entity['text']))
            if key not in groups:
                groups[key] = dict(label=key[0], normalized_text=key[1], text=entity['text'],
                                   mention_count=0, confidence=0, variants=[], mentions=[])
            group = groups[key]
            group['mention_count'] += 1
            group['confidence'] += entity['confidence']
            group['mentions'].append({field: entity[field] for field in (
                'label', 'text', 'confidence', 'start_char', 'end_char')})
            if entity['text'] not in group['variants']:
                group['variants'].append(entity['text'])
    for group in groups.values():
        group['confidence'] /= group['mention_count']
    result.update(entity_groups=list(groups.values()), processing_version=PROCESSING_VERSION,
                  entity_processing=dict(source_spans=len(source), rejected_spans=rejected,
                                         duplicate_spans=duplicates, valid_mentions=len(seen)))
    result['entity_processing']['merged_fragment_spans'] = merged
    return result
