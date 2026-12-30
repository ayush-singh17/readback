import asyncio
import threading
import time

from test_v01 import book, env


def test_superseded_audio_request_is_not_a_tts_failure(env, book):
    env.synth.block_text = env.tts(book, 20)
    env.seek(book, 20)
    assert env.synth.entered.wait(5)
    result = {}

    def request():
        result["response"] = env.c.get(f"/documents/{book}/sentences/25/audio")

    waiting = threading.Thread(target=request)
    waiting.start()

    async def registered():
        for _ in range(200):
            if (book, 25) in env.app.state.queue.waiters:
                return True
            await asyncio.sleep(0.01)
        return False

    assert env.c.portal.call(registered)
    env.seek(book, 114)
    time.sleep(0.2)
    env.synth.release.set()
    waiting.join(10)
    response = result["response"]
    assert response.status_code != 503, response.text
