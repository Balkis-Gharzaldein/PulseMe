import pytest

from app.services.vision_service import project_result
from app.services.vision_spec import version_for
from app.utils.image_metadata import rss_image, search_image


def test_metadata_prefers_declared_large_image_without_rewriting_urls():
    entry = {'media_thumbnail': [
        {'url': 'https://cdn.example.com/small.jpg?w=240', 'width': '240', 'height': '135'},
        {'url': 'https://cdn.example.com/large.jpg?signature=keep',
         'width': '1024', 'height': '576'}]}
    assert rss_image(entry, 'https://example.com')[0].endswith('large.jpg?signature=keep')
    assert search_image({'img_src': 'https://cdn.example.com/full.jpg',
                         'thumbnail': 'https://cdn.example.com/thumb.jpg'},
                        'http://localhost:8888') == (
                            'https://cdn.example.com/full.jpg', 'search_image')


def test_neutral_health_theme_is_not_suppressed_by_neutral_sentiment(settings):
    raw = dict(status='analyzed', suitable=True, image_type='photo',
        similarities=dict(positive=.1, neutral=.36, negative=.2),
        image_type_scores=dict(photo=.20), theme_scores=dict(health_medicine=.30),
        scene_scores=dict(scene_laboratory=.34, scene_healthcare=.25))
    result = project_result(raw, settings)
    assert result['sentiment'] == 'neutral'
    assert 'health_medicine' in result['themes']
    assert result['scene'] == 'scene_laboratory'
    assert result['sentiment_ranking'] == ['neutral', 'negative', 'positive']
    assert result['decision_policy']['theme_baseline'] == 'generic_photo'
    assert 'scene' not in raw  # Read-time projection must not rewrite stored raw outputs.


def test_ambiguous_scene_and_unsuitable_images_do_not_get_specific_descriptions(settings):
    raw = dict(suitable=True, image_type='photo', similarities=dict(
        positive=.1, neutral=.3, negative=.2), scene_scores=dict(
        scene_laboratory=.30, scene_healthcare=.295))
    assert project_result(raw, settings)['scene'] is None
    raw.update(suitable=False, scene_scores=dict(scene_laboratory=.4, scene_healthcare=.2))
    result = project_result(raw, settings)
    assert result['scene'] is None and result['sentiment'] is None and not result['themes']


def test_preprocessing_modes_are_bounded_and_keep_source_geometry(settings):
    Image = pytest.importorskip('PIL.Image')
    np = pytest.importorskip('numpy')
    from app.services.vision_engine import image_tensor, preprocessing_info

    image = Image.new('RGB', (400, 200), 'red')
    center = preprocessing_info(image, 'center_crop')
    full = preprocessing_info(image, 'letterbox')
    assert center['retained_fraction'] == pytest.approx(.5)
    assert full['retained_fraction'] == 1
    tensor = image_tensor(image, 'center_crop')
    assert tensor.shape == (1, 3, 224, 224) and tensor.dtype == np.float32
    assert tensor[0, 0, 0, 0] > 1 and tensor[0, 1, 0, 0] < 0
    image.close()
    assert version_for(settings) != version_for(settings.model_copy(
        update={'vision_preprocessing': 'letterbox'}))


def test_schema_keeps_recorded_technical_fields():
    from app.schemas.vision import VisionResult

    result = VisionResult(status='cached', model_info={'runtime_version': 'recorded-version'},
        timings={'inference_seconds': .08}, preprocessing={'mode': 'center_crop'},
        face_detector={'raw_detection_count': 3}, decision_policy={'theme_threshold': .23})
    output = result.model_dump()
    assert output['timings']['inference_seconds'] == .08
    assert output['model_info']['runtime_version'] == 'recorded-version'
