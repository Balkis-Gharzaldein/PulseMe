"""Disposable one-image worker. No database/network access or retained image files."""
import base64
import json
import os
import sys
import threading
import time


def main():
    import psutil

    from app.services.vision_engine import decode_image

    request = json.load(sys.stdin)
    parent = request['parent_pid']
    reserve = request['reserve_mb']

    def watch():
        while psutil.pid_exists(parent):
            memory = psutil.Process().memory_info()
            if (psutil.virtual_memory().available/1048576 < reserve
                    or getattr(memory, 'private', memory.rss)/1048576 > 1600):
                print('memory_pressure', file=sys.stderr, flush=True)
                os._exit(75)
            time.sleep(.5)
        os._exit(70)

    threading.Thread(target=watch, daemon=True).start()
    started = time.perf_counter()
    try:
        image, validation = decode_image(base64.b64decode(request['image']), request['max_pixels'])
        result = dict(status='validated', validation=validation)
        if not request.get('validate_only'):
            from app.services.vision_engine import analyze_image

            try:
                result.update(analyze_image(image, request['precision'], request['threads'],
                    request.get('preprocessing', 'center_crop'),
                    request.get('face_strategy', 'adaptive')))
            except Exception as exc:
                # A model failure does not turn a successfully decoded image into a broken URL.
                result.update(status='failed', reason='vision_inference_failed',
                              worker_error=f'{type(exc).__name__}: {exc}'[:1000])
        image.close()
    except ValueError as exc:
        result = dict(status='invalid', reason=str(exc), validation=dict(status='invalid'))
    memory = psutil.Process().memory_info()
    result['metrics'] = dict(total_seconds=time.perf_counter()-started,
        peak_rss_mib=getattr(memory, 'peak_wset', memory.rss)/1048576,
        private_mib=getattr(memory, 'private', memory.vms)/1048576)
    json.dump(result, sys.stdout)


if __name__ == '__main__':
    main()
