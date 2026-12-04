from scripts.evaluate_cv import evaluate


def test_preliminary_evaluation_counts_abstention_and_does_not_fake_missing_faces():
    rows = [dict(id='1', human_sentiment='positive', human_themes='celebration',
                 human_face_count='2'),
            dict(id='2', human_sentiment='negative', human_themes='conflict', human_face_count='1')]
    predictions = {'1': dict(sentiment='positive', themes=['celebration'],
                            face_count=3, face_status='success'),
                   '2': dict(sentiment=None, themes=[], face_count=None, face_status='failed')}
    result = evaluate(rows, predictions)
    assert result['accuracy'] == .5 and result['interpretation_coverage'] == .5
    assert result['confusion']['negative']['uncertain'] == 1
    assert result['face_count_cases'] == 1 and result['face_count_mae'] == 1
    assert result['themes']['celebration']['precision'] == 1
    assert result['themes']['conflict']['recall'] == 0


def test_missing_theme_annotation_does_not_become_negative_ground_truth():
    result = evaluate([dict(id='1', human_sentiment='positive', human_themes='')],
        {'1': dict(sentiment='positive', themes=['celebration'], face_status='not_run')})
    assert result['theme_cases'] == 0
    assert result['themes']['celebration']['precision'] is None
