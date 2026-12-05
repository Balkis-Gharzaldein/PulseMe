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


def preprocessing_info(image, mode='center_crop'):
    width, height = image.size
    ratio = 224/(max(image.size) if mode == 'letterbox' else min(image.size))
    resized = [max(1, int(side*ratio)) for side in image.size]
    if mode == 'letterbox':
        region = [0, 0, 1, 1]
    else:
        left, top = (resized[0]-224)//2, (resized[1]-224)//2
        region = [left/ratio/width, top/ratio/height,
                  (left+224)/ratio/width, (top+224)/ratio/height]
    return dict(mode=mode, input_size=[224, 224], original_size=[width, height],
        resized_size=resized, source_region=region,
        retained_fraction=(region[2]-region[0])*(region[3]-region[1]),
        interpolation='bicubic', exif_orientation_applied=True,
        mean=[.48145466, .4578275, .40821073], std=[.26862954, .26130258, .27577711])


def image_tensor(image, mode='center_crop'):
    import numpy as np
    from PIL import Image

    info = preprocessing_info(image, mode)
    width, height = info['resized_size']
    if width*height > 4000000:
        raise ValueError('image_aspect_ratio_unsupported')
    resized = image.resize((width, height), Image.Resampling.BICUBIC)
    if mode == 'letterbox':
        crop = Image.new('RGB', (224, 224), (123, 117, 104))
        crop.paste(resized, ((224-width)//2, (224-height)//2))
    else:
        left, top = (width-224)//2, (height-224)//2
        crop = resized.crop((left, top, left+224, top+224))
    pixels = np.asarray(crop, dtype=np.float32)/255
    mean = np.array([.48145466, .4578275, .40821073], dtype=np.float32)
    std = np.array([.26862954, .26130258, .27577711], dtype=np.float32)
    result = np.ascontiguousarray(((pixels-mean)/std).transpose(2, 0, 1)[None])
    resized.close()
    crop.close()
    return result


def detect_faces(image, strategy='adaptive'):
    import cv2
    import numpy as np

    cv2.setNumThreads(1)
    thumbnail = image.copy()
    if strategy == 'adaptive' and max(image.size) < 480:
        ratio = 640/max(image.size)
        thumbnail = thumbnail.resize(tuple(int(side*ratio) for side in image.size))
    else:
        thumbnail.thumbnail((800, 800))
    gray = cv2.cvtColor(np.asarray(thumbnail), cv2.COLOR_RGB2GRAY)
    if strategy == 'adaptive' and max(image.size) < 480:
        gray = cv2.equalizeHist(gray)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
    if cascade.empty():
        raise RuntimeError('haar_cascade_missing')
    factor, neighbors = (1.08, 6) if strategy == 'adaptive' else (1.1, 5)
    boxes, _, weights = cascade.detectMultiScale3(gray, scaleFactor=factor,
        minNeighbors=neighbors, minSize=(24, 24), flags=cv2.CASCADE_SCALE_IMAGE,
        outputRejectLevels=True)
    raw_boxes = list(boxes)
    accepted = []
    eye = cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_eye_tree_eyeglasses.xml')
    for index in sorted(range(len(boxes)), key=lambda i: float(weights[i]), reverse=True):
        x, y, w, h = (int(value) for value in boxes[index])
        if strategy == 'adaptive':
            duplicate = False
            for ox, oy, ow, oh in accepted:
                overlap = max(0, min(x+w, ox+ow)-max(x, ox))*max(
                    0, min(y+h, oy+oh)-max(y, oy))
                if overlap/(w*h+ow*oh-overlap) > .3:
                    duplicate = True
                    break
            if duplicate:
                continue
            source_width = w*image.width/thumbnail.width
            if source_width < 16:
                continue
            if source_width < 40 or float(weights[index]) < 2:
                roi = gray[y:y+int(h*.65), x:x+w]
                if eye.empty() or len(eye.detectMultiScale(roi, scaleFactor=1.1,
                        minNeighbors=3, minSize=(8, 8))) == 0:
                    continue
        accepted.append((x, y, w, h))
    info = dict(name='Haar Cascade', cascade='haarcascade_frontalface_default.xml',
        opencv_version=cv2.__version__, strategy=strategy, scale_factor=factor,
        min_neighbors=neighbors, min_size=[24, 24], detection_size=list(thumbnail.size),
        orientation='frontal', raw_detection_count=len(raw_boxes),
        nms_iou=.3 if strategy == 'adaptive' else None,
        weak_detection_eye_check=strategy == 'adaptive',
        boxes=[dict(x=float(x/thumbnail.width),
            y=float(y/thumbnail.height), width=float(w/thumbnail.width),
            height=float(h/thumbnail.height)) for x, y, w, h in accepted],
        raw_boxes=[list(map(int, box)) for box in raw_boxes])
    thumbnail.close()
    return len(accepted), info


def faces(image, strategy='adaptive'):
    return detect_faces(image, strategy)[0]


def analyze_image(image, precision, threads, preprocessing='center_crop', face_strategy='adaptive'):
    import json
    import time

    prepare_native_runtime()
    import numpy as np
    import onnxruntime as ort

    from app.services.vision_spec import (
        IMAGE_TYPES,
        PROMPT_SHA256,
        PROMPT_VERSION,
        REVISION,
        SCENES,
        SENTIMENTS,
        THEMES,
        prompt_path,
        vision_path,
    )

    started = time.perf_counter()
    prompts = json.loads(prompt_path().read_text(encoding='utf-8'))
    if (prompts['prompt_version'] != PROMPT_VERSION or
            prompts.get('prompt_sha256') != PROMPT_SHA256):
        raise RuntimeError('prompt_version_mismatch')
    session = ort.InferenceSession(str(vision_path(precision)),
        sess_options=session_options(threads), providers=['CPUExecutionProvider'])
    loaded = time.perf_counter()
    output = next((item.name for item in session.get_outputs()
                   if item.name == 'image_embeds'), None)
    if output is None:
        raise RuntimeError('projected_clip_output_missing')
    pixels = image_tensor(image, preprocessing)
    prepared = time.perf_counter()
    embedding = session.run([output], {'pixel_values': pixels})[0].reshape(-1)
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
        count, detector = detect_faces(image, face_strategy)
        face_status = 'success'
    except Exception:
        count, face_status, detector = None, 'failed', dict(name='Haar Cascade')
    return dict(status='analyzed', similarities={k: scores[k] for k in SENTIMENTS},
        theme_scores={k: scores[k] for k in THEMES}, image_type=kind,
        image_type_scores={k: scores[k] for k in IMAGE_TYPES}, suitable=suitable,
        scene_scores={k: scores[k] for k in SCENES},
        model_info=dict(name='CLIP ViT-B/32', revision=REVISION, runtime='ONNX Runtime',
            runtime_version=ort.__version__, precision=precision, device='CPU',
            prompt_version=PROMPT_VERSION, prompt_sha256=PROMPT_SHA256,
            providers=session.get_providers()),
        preprocessing=preprocessing_info(image, preprocessing), face_detector=detector,
        face_count=count, face_status=face_status, embedding=embedding.tolist(),
        timings=dict(load_seconds=loaded-started,
                     preprocessing_seconds=prepared-loaded,
                     inference_seconds=inference_done-prepared,
                     face_seconds=time.perf_counter()-inference_done))
