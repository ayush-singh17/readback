import io
import logging
import time
import wave
from functools import cache

from config import KOKORO_REPO, SAMPLE_RATE, VOICE


def wav(pcm):
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return output.getvalue()


def fake_synthesize(text: str) -> bytes:
    return wav(bytes(2 * (SAMPLE_RATE // 10)))


@cache
def load_voice():
    import torch
    from kokoro import KPipeline

    torch.set_num_threads(min(torch.get_num_threads(), 4))
    return KPipeline(lang_code="a", repo_id=KOKORO_REPO)


def synthesize(text: str) -> bytes:
    import numpy as np

    start = time.monotonic()
    pipeline = load_voice()
    chunks = [chunk.audio.cpu().numpy() for chunk in pipeline(text, voice=VOICE)]
    samples = np.concatenate(chunks)
    if not samples.size:
        raise ValueError("Kokoro returned no samples")
    logging.getLogger("uvicorn.error").info(
        "synthesis_s=%.3f audio_s=%.3f", time.monotonic() - start, samples.size / SAMPLE_RATE
    )
    return wav((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
