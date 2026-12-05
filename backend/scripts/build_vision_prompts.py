"""One-time, offline text-embedding setup; never runs inside FastAPI."""
import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_spec import (  # noqa: E402
    MODEL_DIR,
    PROMPT_SHA256,
    PROMPT_VERSION,
    PROMPTS,
    REVISION,
    prompt_path,
)


async def main():
    settings = Settings().model_copy(update={'resource_strict_mode': True,
                                            'resource_queue_seconds': 0})
    resources = get_resources(settings)
    async with resources.slot('vision'):
        started = time.monotonic()
        phase = 'imports'

        def watch():
            import psutil

            while True:
                available = psutil.virtual_memory().available/1048576
                if time.monotonic()-started > 45 or available < settings.resource_reserve_mb:
                    print(f'prompt_setup_stopped: phase={phase} '
                          f'elapsed={time.monotonic()-started:.1f}s '
                          f'available={available:.0f}MiB', file=sys.stderr, flush=True)
                    os._exit(75)
                time.sleep(.5)

        threading.Thread(target=watch, daemon=True).start()
        from app.services.vision_engine import prepare_native_runtime, session_options

        prepare_native_runtime()
        import numpy as np
        import onnxruntime as ort
        import psutil
        from tokenizers import Tokenizer

        phase = 'tokenizer'
        print('text_setup: runtime imported', flush=True)
        tokenizer = Tokenizer.from_file(str(MODEL_DIR/'tokenizer.json'))
        tokenizer.enable_truncation(max_length=77)
        tokenizer.enable_padding(length=77, pad_id=49407, pad_token='<|endoftext|>')
        phase = 'session_load'
        print('text_setup: loading encoder', flush=True)
        model = ort.InferenceSession(str(MODEL_DIR/'text.onnx'),
            sess_options=session_options(settings.vision_threads),
            providers=['CPUExecutionProvider'])
        if 'text_embeds' not in [item.name for item in model.get_outputs()]:
            raise RuntimeError('projected_text_output_missing')
        vectors = {}
        phase = 'embeddings'
        print('text_setup: encoder ready', flush=True)
        for name, texts in PROMPTS.items():
            embeddings = []
            for text in texts:
                tokens = tokenizer.encode(text)
                inputs = {'input_ids': np.asarray([tokens.ids], dtype=np.int64),
                          'attention_mask': np.asarray([tokens.attention_mask], dtype=np.int64)}
                values = model.run(['text_embeds'], {item.name: inputs[item.name]
                    for item in model.get_inputs()})[0].reshape(-1)
                if values.shape != (512,):
                    raise RuntimeError('invalid_text_embedding')
                embeddings.append(values/np.linalg.norm(values))
            mean = np.mean(embeddings, axis=0)
            vectors[name] = (mean/np.linalg.norm(mean)).tolist()
        memory = psutil.Process().memory_info()
        result = dict(prompt_version=PROMPT_VERSION, prompt_sha256=PROMPT_SHA256,
                      revision=REVISION, vectors=vectors,
                      prompts=PROMPTS, metrics=dict(seconds=time.monotonic()-started,
                      peak_rss_mib=getattr(memory, 'peak_wset', memory.rss)/1048576))
        pending = prompt_path().with_suffix('.pending.json')
        pending.write_text(json.dumps(result), encoding='utf-8')
        pending.replace(prompt_path())
        print(json.dumps(result['metrics']))


if __name__ == '__main__':
    asyncio.run(main())
