"""Lightweight, pinned model/prompt contract. Imports no numerical or ML runtime."""
from pathlib import Path

REPO = 'Xenova/clip-vit-base-patch32'
REVISION = '6b7c523703ae26e39be4b03774966f8571c7f523'
MODEL_DIR = Path(__file__).resolve().parents[2]/'.models/vision'/REVISION
ARTIFACTS = {
    'vision_fp32': ('onnx/vision_model.onnx', 351685709,
                    'fd6e1402a588279d1723c7534d4bcba5bc0b14b47dfab0e46f8c47b8270d7d40'),
    'vision_int8': ('onnx/vision_model_int8.onnx', 88648877,
                    '0ab0c1b3ace708e539633af1744d5a95247fe4e14d3e08ff197ef82a6cb9bd93'),
    'text': ('onnx/text_model.onnx', 254058553,
             '3f6571f5bad13a97c469c1622e1cfc4d9aef78b79fdbfcff804ca357bfada8cc'),
}
PROMPT_VERSION = 'news-affect-v1'
PROCESSING_VERSION = 'clip224-haar800-mm8-v2'
PROMPTS = {
    'positive': ['A news photograph showing a joyful celebration.',
                 'A photograph showing happiness, success and people celebrating.',
                 'An uplifting news image showing relief or positive events.'],
    'neutral': ['An ordinary news photograph with no strong positive or negative emotional tone.',
                'A factual, emotionally neutral photograph of everyday activity.',
                'A neutral informational news image.'],
    'negative': ['A distressing news photograph showing suffering or grief.',
                 'A photograph showing destruction, danger or a tragic event.',
                 'An upsetting news image of hardship and loss.'],
    'celebration': ['A photograph of people celebrating a joyful event.'],
    'destruction': ['A news photograph of damaged buildings, rubble or devastation.'],
    'conflict': ['A news photograph of armed conflict or fighting.'],
    'protest': ['A photograph of a public protest, demonstrators or a march.'],
    'calm': ['A photograph of a peaceful, quiet and calm scene.'],
    'photo': ['A real news photograph of people, places or events.'],
    'graphic': ['A digital illustration, infographic or computer screenshot.'],
    'product': ['A product photograph or advertisement showing a device.'],
    'logo': ['A company logo, brand mark or simple icon on a plain background.'],
    'placeholder': ['A blank missing-image placeholder or website default image.'],
}
SENTIMENTS = ('positive', 'neutral', 'negative')
THEMES = ('celebration', 'destruction', 'conflict', 'protest', 'calm')
IMAGE_TYPES = ('photo', 'graphic', 'product', 'logo', 'placeholder')


def model_version(precision):
    return f'{REVISION}:{precision}:{PROMPT_VERSION}:{PROCESSING_VERSION}'


def vision_path(precision):
    return MODEL_DIR/('vision_int8_cpu.onnx' if precision == 'int8' else 'vision_fp32.onnx')
