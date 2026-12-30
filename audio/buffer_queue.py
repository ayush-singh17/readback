import asyncio
import logging
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from app.errors import ReadbackError
from config import LOOKAHEAD_PAGES, WARMUP_PAGES
from storage.models import Sentence, Synth


class TTSError(ReadbackError):
    def __init__(self):
        super().__init__("TTS_FAILED", 503)


def plan_queue(sentences: Sequence[Sentence], current_seq: int, start_page: int) -> list[int]:
    current = next(s.page for s in sentences if s.seq == current_seq)
    pages = sorted({s.page for s in sentences if s.tts_text})
    warmup = [page for page in pages if page >= start_page][:WARMUP_PAGES]
    ahead = [page for page in pages if page > current][:LOOKAHEAD_PAGES]
    end = max([current] + ahead + (warmup if current in warmup else []))
    return [s.seq for s in sentences if current_seq <= s.seq and s.page <= end and s.tts_text]


class BufferQueue:
    def __init__(self, synth: Synth, db, cache_dir: Path):
        self.synth = synth
        self.db = db
        self.cache_dir = cache_dir
        self.pending = OrderedDict()
        self.waiters = {}
        self.active = None
        self.worker = None
        self.doc_id = None
        self.sentences = []
        self.start_page = None
        self.failed = set()
        self.generation = 0

    def path(self, job):
        doc_id, seq = job
        return self.cache_dir / doc_id / f"{seq}.wav"

    def plan(self, doc_id, seq):
        if self.doc_id != doc_id:
            start = self.db.summary(doc_id)["default_start_seq"]
            self.sentences = self.db.sentences(doc_id)
            self.start_page = self.sentences[start].page
            self.doc_id = doc_id
        seqs = plan_queue(self.sentences, seq, self.start_page)
        return {
            (doc_id, i): self.sentences[i].tts_text for i in seqs if not self.path((doc_id, i)).is_file()
        }

    async def seek(self, doc_id: str, seq: int) -> None:
        self.generation += 1
        self.pending.clear()
        self.failed.clear()
        for job in list(self.waiters):
            if job != self.active:
                self.waiters.pop(job).set_result(None)
        await self.advance(doc_id, seq)

    async def advance(self, doc_id: str, seq: int) -> None:
        jobs = await asyncio.to_thread(self.plan, doc_id, seq)
        for job, text in jobs.items():
            if job != self.active and job not in self.failed:
                self.pending[job] = text
        self.start()

    def start(self):
        if self.pending and (self.worker is None or self.worker.done()):
            self.worker = asyncio.create_task(self.run())

    async def get_audio(self, doc_id: str, seq: int) -> Path | None:
        generation = self.generation
        job = (doc_id, seq)
        text = await asyncio.to_thread(self.db.speech, doc_id, seq)
        if not text:
            return None
        if await asyncio.to_thread(self.path(job).is_file):
            return self.path(job)
        if generation != self.generation:
            return None
        if job in self.failed:
            raise TTSError()
        if job not in self.waiters:
            self.waiters[job] = asyncio.get_running_loop().create_future()
        if self.active != job:
            self.pending[job] = text
            self.pending.move_to_end(job, last=False)
            self.start()
        return await asyncio.shield(self.waiters[job])

    def store(self, job, data):
        path = self.path(job)
        if not data:
            raise TTSError()
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "clip"
            temp.write_bytes(data)
            temp.replace(path)
        return path

    async def run(self) -> None:
        while self.pending:
            self.active, text = self.pending.popitem(last=False)
            result = None
            for _ in range(2):
                try:
                    if await asyncio.to_thread(self.path(self.active).is_file):
                        result = self.path(self.active)
                    else:
                        data = await asyncio.to_thread(self.synth, text)
                        result = await asyncio.to_thread(self.store, self.active, data)
                    break
                except Exception:
                    logging.getLogger(__name__).exception("Audio generation failed")
            waiter = self.waiters.pop(self.active, None)
            if result is None:
                self.failed.add(self.active)
                if waiter:
                    waiter.set_exception(TTSError())
            elif waiter:
                waiter.set_result(result)
            self.active = None

    async def drain(self) -> None:
        while self.worker and not self.worker.done():
            await self.worker

    async def close(self):
        self.pending.clear()
        await self.drain()
