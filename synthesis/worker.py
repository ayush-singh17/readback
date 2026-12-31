import asyncio
import logging

from synthesis.batch_scheduler import recover, run_pending


class SynthesisWorker:
    def __init__(self, db, llm, validate):
        self.db = db
        self.llm = llm
        self.validate = validate
        self.requests = asyncio.Queue()
        self.pending = {}

    def notify(self, doc_id, flush):
        if doc_id not in self.pending:
            self.requests.put_nowait(doc_id)
        self.pending[doc_id] = self.pending.get(doc_id, False) or flush

    async def run(self):
        await asyncio.to_thread(recover, self.db, self.llm, self.validate)
        while True:
            doc_id = await self.requests.get()
            flush = self.pending.pop(doc_id)
            try:
                await asyncio.to_thread(
                    run_pending, self.db, self.llm, doc_id, flush=flush, validate=self.validate
                )
            except Exception:
                logging.getLogger("uvicorn.error").exception("Background synthesis failed")
