"""Offline CAMeLBERT worker. Only explicit setup may download weights."""

import hashlib
import json
import os
from pathlib import Path

MODELS = {
    'sentiment': ('CAMeL-Lab/bert-base-arabic-camelbert-mix-sentiment',
                  '6ef16021f303c8a2bac02fd5af16601593e665d2'),
    'ner': ('CAMeL-Lab/bert-base-arabic-camelbert-mix-ner',
            '40b8059a6f3bfbb49d64038e131f49b93cc37417'),
}
MODEL_DIR = Path(__file__).resolve().parents[2] / '.models'


class Engine:
    def __init__(self, settings):
        self.settings = settings
        self.models = {}
        self.inference_calls = 0
        self.status = 'unavailable'
        self.reason = 'not_loaded'
        self.version = json.dumps(['lead-v2-per', MODELS, settings.analysis_quantize,
                                   settings.analysis_max_tokens], sort_keys=True)

    def load(self, tasks=None):
        if self.status == 'ready':
            return
        self.status = 'loading'
        try:
            for task, (_, rev) in MODELS.items():
                if tasks and task not in tasks:
                    continue
                if not (MODEL_DIR / task / rev / 'pytorch_model.bin').is_file():
                    raise FileNotFoundError('models_missing: run download_models.py')
            import torch
            from transformers import (
                AutoModelForSequenceClassification,
                AutoModelForTokenClassification,
                AutoTokenizer,
            )
            torch.set_num_threads(self.settings.analysis_torch_threads)
            loaded = {}
            for task, (_, rev) in MODELS.items():
                if tasks and task not in tasks:
                    continue
                directory = MODEL_DIR / task / rev
                tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
                cls = (AutoModelForSequenceClassification if task == 'sentiment'
                       else AutoModelForTokenClassification)
                model = cls.from_pretrained(directory, local_files_only=True).eval()
                if self.settings.analysis_quantize:
                    model = torch.ao.quantization.quantize_dynamic(
                        model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
                loaded[task] = tokenizer, model
            self.models = loaded
            self.status, self.reason = 'ready', None
        except Exception as exc:
            self.status, self.reason = 'unavailable', str(exc)[:240]
            raise

    def infer(self, texts):
        self.inference_calls += 1
        import torch
        output = [{'task_errors': {}} for _ in texts]
        with torch.inference_mode():
            for task, (tokenizer, model) in self.models.items():
                limit = self.settings.analysis_max_tokens
                try:
                    batch = tokenizer(texts, padding=True, truncation=True,
                                      max_length=min(limit, 200) if task == 'sentiment' else limit,
                                      return_tensors='pt', return_offsets_mapping=True)
                    offsets = batch.pop('offset_mapping').tolist()
                    probabilities = model(**batch).logits.softmax(-1)
                except Exception:
                    for item in output:
                        item['task_errors'][task] = 'inference_failed'
                    continue
                labels = model.config.id2label
                for i, probs in enumerate(probabilities):
                    if task == 'sentiment':
                        scores = {labels[j].lower(): p for j, p in enumerate(probs.tolist())}
                        label = max(scores, key=scores.get)
                        output[i]['sentiment'] = dict(label=label, confidence=scores[label],
                                                      scores=scores)
                    else:
                        best, ids = probs.max(-1)
                        output[i]['entities'] = decode_entities(texts[i], offsets[i],
                            [labels[j] for j in ids.tolist()], best.tolist())
                        # Preserve original token-span predictions; add a word-level view.
                        output[i]['word_entities'] = decode_word_entities(
                            texts[i], offsets[i], batch.word_ids(batch_index=i),
                            probs.tolist(), labels)
        return output


def decode_entities(text, offsets, tags, scores):
    entities = []
    active = None
    for (start, end), tag, score in zip(offsets, tags, scores, strict=True):
        if start == end or '-' not in tag:
            active = None
            continue
        prefix, label = tag.split('-', 1)
        label = 'PER' if label == 'PERS' else label
        if prefix != 'I' or active is None or active['label'] != label:
            active = dict(label=label, start_char=start, end_char=end, token_scores=[])
            entities.append(active)
        active['end_char'] = end
        active['token_scores'].append(score)
    for entity in entities:
        values = entity.pop('token_scores')
        entity.update(text=text[entity['start_char']:entity['end_char']],
                      confidence=sum(values)/len(values))
    return entities


def decode_word_entities(text, offsets, word_ids, probabilities, labels):
    """Average the complete BIO distribution per tokenizer word before BIO decoding."""
    words = {}
    for i, ((start, end), word_id) in enumerate(zip(offsets, word_ids, strict=True)):
        if word_id is not None and start < end:
            words.setdefault(word_id, []).append(i)
    word_offsets, tags, scores = [], [], []
    for indices in words.values():
        averages = [sum(probabilities[i][j] for i in indices)/len(indices)
                    for j in range(len(labels))]
        chosen = max(range(len(averages)), key=averages.__getitem__)
        word_offsets.append((offsets[indices[0]][0], offsets[indices[-1]][1]))
        tags.append(labels[chosen])
        scores.append(averages[chosen])
    return decode_entities(text, word_offsets, tags, scores)


def key_for(text, version):
    return hashlib.sha256(json.dumps([version, text], ensure_ascii=False).encode()).hexdigest()


def download():
    os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
    from huggingface_hub import snapshot_download
    for task, (repo, rev) in MODELS.items():
        snapshot_download(repo_id=repo, revision=rev, local_dir=MODEL_DIR / task / rev,
                          allow_patterns=['pytorch_model.bin', '*.json', 'vocab.txt', 'README.md'])
