"""Lightweight, pinned model/prompt contract. Imports no numerical or ML runtime."""
import hashlib
import json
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
PROMPT_VERSION = 'news-context-v2'
PROCESSING_VERSION = 'clip-context-haar-nms-v4'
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
PROMPTS.update({
    'positive': ['A news photograph of a joyful celebration or a sporting victory.',
                 'A hopeful photograph showing relief, recovery or people enjoying a happy event.',
                 'A photograph of a cheerful community gathering or a successful achievement.',
                 'A positive news image showing happiness and optimism.'],
    'neutral': ['An informational news photograph without a strong emotional tone.',
                'A routine photograph of work, research or a professional meeting.',
                'A neutral portrait, interview or press photograph.',
                'An ordinary factual image of daily activity or an object.'],
    'negative': ['A distressing news photograph of destruction, loss or suffering.',
                 'A dangerous wildfire, flood or disaster '
                 'threatening people and their surroundings.',
                 'A news photograph of angry, distressed demonstrators or violent unrest.',
                 'An upsetting image of grief, hardship, fear or damaged homes.'],
    'celebration': ['A news photograph of a celebration, cheering or a victory.',
                    'People visibly celebrating a joyful public event.'],
    'destruction': ['A photograph of ruined buildings, burned land or damaged homes.',
                    'Rubble and visible destruction after a disaster or conflict.'],
    'protest': ['A photograph of demonstrators carrying signs at a public protest.',
                'A close-up news photograph of angry protesters in a demonstration.'],
    'disaster': ['A news photograph of a wildfire, flooding or a natural disaster.',
                 'Fire and smoke spreading across a landscape.'],
    'health_medicine': ['A photograph in a medical, healthcare or laboratory setting.',
                        'Medical workers or researchers in a clinical work environment.'],
    'professional_work': ['A photograph of people at work in a professional setting.',
                          'A workplace team in a laboratory, office or industrial facility.'],
    'agriculture': ['A photograph of farming, crops, livestock or agricultural activity.',
                    'An agricultural or food-production environment.'],
    'education_research': ['A photograph of teaching, scientific research or laboratory work.',
                           'People studying or working on an educational research activity.'],
    'sports': ['A news photograph of sport, an athletic competition or a team victory.'],
    'scene_laboratory': ['A photograph inside a scientific laboratory with research equipment.',
                         'A laboratory work environment with a team of researchers.'],
    'scene_healthcare': ['A photograph inside a hospital or medical clinic.',
                         'A clinical healthcare work environment.'],
    'scene_workplace': ['An office, professional meeting or work environment.',
                        'A team pictured in its workplace.'],
    'scene_gathering': ['A crowd at a public gathering, demonstration or ceremony.',
                        'People gathered at a public event.'],
    'scene_nature': ['A natural landscape or quiet outdoor environment.'],
    'scene_disaster': ['An outdoor disaster scene with fire, flooding or damaged buildings.'],
    'scene_urban': ['A street, town or city scene.'],
    'scene_sports': ['A sports competition or sporting venue.'],
    'scene_agriculture': ['A farm, cultivated field or agricultural facility.'],
    'scene_transport': ['A transport scene involving roads, vehicles or travel.'],
})
SENTIMENTS = ('positive', 'neutral', 'negative')
THEMES = ('celebration', 'destruction', 'conflict', 'protest', 'calm', 'disaster',
          'health_medicine', 'professional_work', 'agriculture', 'education_research', 'sports')
IMAGE_TYPES = ('photo', 'graphic', 'product', 'logo', 'placeholder')
SCENES = tuple(key for key in PROMPTS if key.startswith('scene_'))
PROMPT_SHA256 = hashlib.sha256(json.dumps(PROMPTS, sort_keys=True).encode()).hexdigest()


def model_version(precision, preprocessing='center_crop', face_strategy='adaptive'):
    return (f'{REVISION}:{precision}:{PROMPT_VERSION}-{PROMPT_SHA256[:12]}:'
            f'{PROCESSING_VERSION}:{preprocessing}:{face_strategy}')


def version_for(settings):
    return model_version(settings.vision_precision, settings.vision_preprocessing,
                         settings.vision_face_strategy)


def prompt_path():
    return MODEL_DIR/f'prompts-{PROMPT_VERSION}.json'


def vision_path(precision):
    return MODEL_DIR/('vision_int8_cpu.onnx' if precision == 'int8' else 'vision_fp32.onnx')
