"""CPU-compatible dynamic INT8: preserve patch convolution and quantize constant linears."""
import asyncio
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import Settings  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_spec import MODEL_DIR  # noqa: E402


async def main():
    settings = Settings().model_copy(update={'resource_strict_mode': True,
                                            'resource_queue_seconds': 0})
    resources = get_resources(settings)
    resources.register_profile('vision_setup', 1536)
    async with resources.slot('vision_setup'):
        started = time.monotonic()

        def watch():
            import psutil

            while True:
                if (time.monotonic()-started > 45 or psutil.virtual_memory().available/1048576 <
                        settings.resource_reserve_mb):
                    print('quantization_stopped_by_resource_guard', file=sys.stderr, flush=True)
                    os._exit(75)
                time.sleep(.5)

        threading.Thread(target=watch, daemon=True).start()
        from app.services.vision_engine import prepare_native_runtime

        prepare_native_runtime()
        import psutil
        from onnxruntime.quantization import QuantType, quantize_dynamic

        pending = MODEL_DIR/'vision_int8_cpu.pending.onnx'
        quantize_dynamic(str(MODEL_DIR/'vision_fp32.onnx'), str(pending),
            op_types_to_quantize=['MatMul', 'Gemm'], per_channel=True, reduce_range=True,
            weight_type=QuantType.QInt8, extra_options={'MatMulConstBOnly': True})
        target = MODEL_DIR/'vision_int8_cpu.onnx'
        pending.replace(target)
        sha = hashlib.sha256()
        with target.open('rb') as source:
            for block in iter(lambda: source.read(1048576), b''):
                sha.update(block)
        memory = psutil.Process().memory_info()
        result = dict(scope='constant MatMul/Gemm only; convolution stays FP32',
            sha256=sha.hexdigest(), bytes=target.stat().st_size,
            seconds=time.monotonic()-started,
            peak_rss_mib=getattr(memory, 'peak_wset', memory.rss)/1048576)
        (MODEL_DIR/'quantization.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps(result))


if __name__ == '__main__':
    asyncio.run(main())
