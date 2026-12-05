from scripts.evaluate_workspace_holdout import validate_labels


def rows():
    return [dict(id=str(i), human_sentiment=label, ambiguous='no')
            for i, label in enumerate(['positive']*5+['neutral']*5+['negative']*5)]


def test_balance_is_human_supplied_and_missing_or_duplicate_labels_block_scoring():
    labels = rows()
    ids = [row['id'] for row in labels]
    assert validate_labels(labels, ids)['status'] == 'ready'
    labels[0]['human_sentiment'] = ''
    assert validate_labels(labels, ids)['status'] == 'awaiting_human_labels'
    labels[0]['human_sentiment'] = 'neutral'
    assert validate_labels(labels, ids)['status'] == 'human_balance_mismatch'
    labels[0]['human_sentiment'] = 'positive'
    labels[0]['ambiguous'] = 'yes'
    assert validate_labels(labels, ids)['status'] == 'human_review_required'
    labels[0]['id'] = '1'
    assert validate_labels(labels, ids)['status'] == 'label_ids_mismatch'


def test_unbalanced_mode_is_explicit_and_excludes_without_relabeling():
    labels = rows()
    ids = [row['id'] for row in labels]
    labels[0]['human_sentiment'] = 'neutral'
    labels[1]['ambiguous'] = 'yes'
    original = [dict(row) for row in labels]
    assert validate_labels(labels, ids)['status'] == 'human_review_required'
    result = validate_labels(labels, ids, allow_unbalanced=True)
    assert result['status'] == 'ready'
    assert result['balance'] == dict(positive=3, neutral=6, negative=5)
    assert result['submitted_balance'] == dict(positive=4, neutral=6, negative=5)
    assert result['excluded_ambiguous'] == ['1']
    assert '1' not in result['scored_ids'] and len(result['scored_ids']) == 14
    assert labels == original


def test_unbalanced_mode_still_rejects_invalid_labels_ids_and_flags():
    labels = rows()
    ids = [row['id'] for row in labels]
    labels[0]['human_sentiment'] = ''
    assert validate_labels(labels, ids, allow_unbalanced=True)['status'] == 'awaiting_human_labels'
    labels[0]['human_sentiment'] = 'positive'
    labels[0]['ambiguous'] = '0'
    result = validate_labels(labels, ids, allow_unbalanced=True)
    assert result['status'] == 'invalid_ambiguity_flags'
    labels[0]['ambiguous'] = 'no'
    labels[0]['id'] = '1'
    assert validate_labels(labels, ids, allow_unbalanced=True)['status'] == 'label_ids_mismatch'
