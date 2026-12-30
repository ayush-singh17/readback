import io
import logging
import time
import wave
from functools import cache
from pathlib import Path

from config import KOKORO_DIR, KOKORO_REPO, SAMPLE_RATE, VOICE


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
    if not KOKORO_DIR:
        return KPipeline(lang_code="a", repo_id=KOKORO_REPO), None

    import onnxruntime
    from kokoro_onnx import Kokoro

    directory = Path(KOKORO_DIR).expanduser()
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    session = onnxruntime.InferenceSession(str(directory / "kokoro-v1.0.int8.onnx"), options)
    engine = Kokoro.from_session(session, str(directory / "voices-v1.0.bin"))
    return KPipeline(lang_code="a", repo_id=KOKORO_REPO, model=False), engine


def synthesize(text: str) -> bytes:
    import numpy as np

    start = time.monotonic()
    pipeline, local = load_voice()
    chunks = []
    for chunk in pipeline(text, voice=None if local else VOICE):
        if local:
            audio, rate = local.create(chunk.phonemes, voice=VOICE, is_phonemes=True)
            if rate != SAMPLE_RATE:
                raise ValueError("Unexpected Kokoro sample rate")
        else:
            audio = chunk.audio.cpu().numpy()
        chunks.append(audio)
    samples = np.concatenate(chunks)
    if not samples.size:
        raise ValueError("Kokoro returned no samples")
    logging.getLogger("uvicorn.error").info(
        "synthesis_s=%.3f audio_s=%.3f", time.monotonic() - start, samples.size / SAMPLE_RATE
    )
    return wav((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
