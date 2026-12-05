"""Freeze the candidate before collecting/scoring the fresh human holdout."""
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.vision_spec import (  # noqa: E402
    PROMPT_SHA256,
    PROMPT_VERSION,
    PROMPTS,
    REVISION,
    version_for,
)

FIELDS = ('vision_precision', 'vision_preprocessing', 'vision_face_strategy',
          'vision_sentiment_margin', 'vision_theme_threshold', 'vision_theme_margin',
          'vision_scene_threshold', 'vision_scene_margin')
FILES = ('backend/app/services/vision_spec.py', 'backend/app/services/vision_engine.py',
         'backend/app/services/vision_service.py')


def candidate():
    settings = Settings()
    return dict(model_revision=REVISION, model_version=version_for(settings),
        prompt_version=PROMPT_VERSION, prompt_sha256=PROMPT_SHA256, prompts=PROMPTS,
        parameters={key: getattr(settings, key) for key in FIELDS},
        code_sha256={name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES})


def main():
    state = candidate()
    path = ROOT/'reports/workspace-candidate-freeze.json'
    if path.exists():
        original = json.loads(path.read_text(encoding='utf-8'))
        if any(original[key] != value for key, value in state.items()):
            raise RuntimeError('candidate_changed_after_freeze')
        print('Candidate already frozen and unchanged; no inference run.')
        return
    state.update(frozen_at=datetime.now(UTC).isoformat(), evaluation_images=15,
                 required_human_balance=dict(positive=5, neutral=5, negative=5),
                 holdout_scored=False)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in state.items()
                      if key not in {'prompts', 'code_sha256'}}, indent=2))


if __name__ == '__main__':
    main()
