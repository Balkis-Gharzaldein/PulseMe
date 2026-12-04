"""Worker-only image operations. Numerical/decoder imports are lazy and local."""
import io
import warnings

_RUNTIME_HANDLES = []


def prepare_native_runtime():
    """Anaconda's bundled old VC runtime can shadow the current Windows runtime.

    Load the existing system libraries in this disposable process only. No PATH,
    system files, or global installation is changed, and Torch is not imported.
    """
    import os

    if os.name == 'nt' and not _RUNTIME_HANDLES:
        import ctypes
        from pathlib import Path

        directory = Path(os.environ.get('SystemRoot', 'C:/Windows'))/'System32'
        for name in ('vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll'):
            _RUNTIME_HANDLES.append(ctypes.WinDLL(str(directory/name)))


def decode_image(data, max_pixels):
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                if width*height > max_pixels:
                    raise ValueError('image_pixel_limit')
                if min(width, height) < 64:
                    raise ValueError('image_too_small')
                format_name = image.format
                animated = getattr(image, 'n_frames', 1) > 1
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                rgb = ImageOps.exif_transpose(image).convert('RGB')
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('image_pixel_limit') from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError('image_decode_failed') from exc
    thumb = rgb.convert('L').resize((64, 64))
    entropy = thumb.entropy()
    flags = []
    if min(rgb.size) < 224:
        flags.append('low_resolution')
    if entropy < 2:
        flags.append('low_detail')
    if animated:
        flags.append('first_frame_only')
    thumb.close()
    return rgb, dict(status='valid', width=rgb.width, height=rgb.height, format=format_name,
                     bytes=len(data), flags=flags, entropy=round(entropy, 3))


def session_options(threads):
    prepare_native_runtime()
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    return options


def image_tensor(image):
    import numpy as np
    from PIL import Image

    ratio = 224/min(image.size)
    width, height = (int(side*ratio) for side in image.size)
    resized = image.resize((width, height), Image.Resampling.BICUBIC)
    left, top = (width-224)//2, (height-224)//2
    crop = resized.crop((left, top, left+224, top+224))
    pixels = np.asarray(crop, dtype=np.float32)/255
    mean = np.array([.48145466, .4578275, .40821073], dtype=np.float32)
    std = np.array([.26862954, .26130258, .27577711], dtype=np.float32)
    result = np.ascontiguousarray(((pixels-mean)/std).transpose(2, 0, 1)[None])
    resized.close()
    crop.close()
    return result


def faces(image):
    import cv2
    import numpy as np

    cv2.setNumThreads(1)
    thumbnail = image.copy()
    thumbnail.thumbnail((800, 800))
    gray = cv2.cvtColor(np.asarray(thumbnail), cv2.COLOR_RGB2GRAY)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
    if cascade.empty():
        raise RuntimeError('haar_cascade_missing')
    boxes = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5,
                                     minSize=(24, 24), flags=cv2.CASCADE_SCALE_IMAGE)
    thumbnail.close()
    return len(boxes)


def analyze_image(image, precision, threads):
    import json
    import time

    prepare_native_runtime()
    import numpy as np
    import onnxruntime as ort

    from app.services.vision_spec import (
        IMAGE_TYPES,
        MODEL_DIR,
        PROMPT_VERSION,
        SENTIMENTS,
        THEMES,
        vision_path,
    )

    started = time.perf_counter()
    prompts = json.loads((MODEL_DIR/'prompts.json').read_text(encoding='utf-8'))
    if prompts['prompt_version'] != PROMPT_VERSION:
        raise RuntimeError('prompt_version_mismatch')
    session = ort.InferenceSession(str(vision_path(precision)),
        sess_options=session_options(threads), providers=['CPUExecutionProvider'])
    loaded = time.perf_counter()
    output = next((item.name for item in session.get_outputs()
                   if item.name == 'image_embeds'), None)
    if output is None:
        raise RuntimeError('projected_clip_output_missing')
    embedding = session.run([output], {'pixel_values': image_tensor(image)})[0].reshape(-1)
    if embedding.shape != (512,) or not np.isfinite(embedding).all():
        raise RuntimeError('invalid_clip_embedding')
    embedding /= np.linalg.norm(embedding)
    inference_done = time.perf_counter()
    scores = {name: float(np.dot(embedding, np.asarray(vector, dtype=np.float32)))
              for name, vector in prompts['vectors'].items()}
    kinds = sorted(IMAGE_TYPES, key=scores.__getitem__, reverse=True)
    kind = kinds[0]
    suitable = True
    if kind in {'logo', 'placeholder'}:
        suitable = False if scores[kind]-scores[kinds[1]] >= .03 else None
    try:
        count, face_status = faces(image), 'success'
    except Exception:
        count, face_status = None, 'failed'
    return dict(status='analyzed', similarities={k: scores[k] for k in SENTIMENTS},
        theme_scores={k: scores[k] for k in THEMES}, image_type=kind,
        image_type_scores={k: scores[k] for k in IMAGE_TYPES}, suitable=suitable,
        face_count=count, face_status=face_status, embedding=embedding.tolist(),
        timings=dict(load_seconds=loaded-started,
                     inference_seconds=inference_done-loaded,
                     face_seconds=time.perf_counter()-inference_done))
