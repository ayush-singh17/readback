import argparse
import asyncio
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from functools import partial
from pathlib import Path
from typing import Literal

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from app.errors import ReadbackError
from audio.buffer_queue import BufferQueue
from audio.session import record_played, save_position, start_seek, store_flag
from audio.tts_engine import fake_synthesize, synthesize
from config import ALLOWED_HOSTS, ALLOWED_ORIGINS, DATA_DIR, EXPORT_FLUSH_BUDGET_S, LLM_MODEL, PORT
from export.pdf_compiler import validate_diagram as chromium_validate
from export.service import export_document
from ingestion.fetcher import fetch_url, system_resolve
from ingestion.ingest import ingest
from storage.db import Database
from storage.models import LLM, DiagramValidator, Synth
from synthesis.batch_scheduler import run_pending
from synthesis.llm_client import make_ollama_llm
from synthesis.worker import SynthesisWorker

UI = Path(__file__).resolve().parents[1] / "ui"


class Article(BaseModel):
    url: str


class ExportRequest(BaseModel):
    format: Literal["md", "pdf"]


class Seek(BaseModel):
    seq: int = Field(ge=0, strict=True)


class Played(Seek):
    epoch: int = Field(gt=0, strict=True)


class Hotkey(Seek):
    mode: Literal["hotkey"]


class Selection(BaseModel):
    mode: Literal["selection"]
    start_seq: int = Field(ge=0, strict=True)
    end_seq: int = Field(ge=0, strict=True)


def create_app(
    data_dir: Path,
    *,
    synth: Synth,
    llm: LLM | None = None,
    validate_diagram: DiagramValidator | None = None,
    resolve: Callable[[str], list[str]] = system_resolve,
    transport: httpx.BaseTransport | None = None,
    auto_synthesis: bool = True,
    export_budget_s: float = EXPORT_FLUSH_BUDGET_S,
) -> FastAPI:
    if Path(data_dir).resolve().is_relative_to(UI.parent):
        raise ValueError("Choose a data directory outside the repository")
    db = Database(Path(data_dir) / "compiler.db")
    cache = Path(data_dir) / "audio"
    if synth is synthesize:
        cache = cache / "kokoro"
    elif synth is fake_synthesize:
        cache = cache / "fake"
    queue = BufferQueue(synth, db, cache)
    session = None
    playback_lock = asyncio.Lock()
    validate = validate_diagram or chromium_validate
    worker = SynthesisWorker(db, llm, validate) if auto_synthesis and llm is not None else None

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(worker.run()) if worker else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            await queue.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.queue = queue

    @app.middleware("http")
    async def local_only(request, call_next):
        hosts = request.headers.getlist("host")
        origins = request.headers.getlist("origin")
        if (
            len(hosts) != 1
            or hosts[0] not in ALLOWED_HOSTS
            or len(origins) > 1
            or any(origin not in ALLOWED_ORIGINS for origin in origins)
        ):
            return JSONResponse({"code": "FORBIDDEN"}, 403)
        if request.method == "POST":
            types = request.headers.getlist("content-type")
            media = types[0].split(";")[0].strip().lower() if len(types) == 1 else ""
            if media != "application/json" and not (
                request.url.path == "/documents" and media == "application/pdf"
            ):
                return JSONResponse({"code": "BAD_CONTENT_TYPE"}, 415)
            request.state.media = media
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; media-src 'self' blob:; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(ReadbackError)
    async def error_response(request, error):
        return JSONResponse({"code": error.code}, error.status)

    @app.exception_handler(RequestValidationError)
    async def bad_input(request, error):
        return JSONResponse({"code": "BAD_SEQ"}, 422)

    def import_document(media, body):
        if media == "application/pdf":
            doc, created = ingest(db, pdf=body)
        else:
            try:
                source = Article.model_validate_json(body).url
            except ValidationError as error:
                raise ReadbackError("FETCH_FAILED") from error
            fetch = partial(fetch_url, resolve=resolve, transport=transport)
            doc, created = ingest(db, url=source, fetch=fetch)
        return JSONResponse(db.summary(doc.id), 201 if created else 200)

    @app.post("/documents")
    async def upload(request: Request):
        return await asyncio.to_thread(import_document, request.state.media, await request.body())

    @app.get("/documents/{key}")
    def metadata(key: str):
        return db.metadata(key)

    @app.get("/documents/{key}/pages/{number}")
    def page(key: str, number: int):
        return db.page(key, number)

    @app.post("/documents/{key}/seek")
    async def seek(key: str, body: Seek):
        nonlocal session
        async with playback_lock:
            epoch = await asyncio.to_thread(start_seek, db, key, body.seq)
            session = (key, epoch)
            await queue.seek(key, body.seq)
        return {"epoch": epoch}

    @app.post("/documents/{key}/played")
    async def record(key: str, body: Played):
        async with playback_lock:
            await asyncio.to_thread(record_played, db, key, body.seq, body.epoch)
            if session == (key, body.epoch):
                await queue.advance(key, body.seq)
        if worker:
            worker.notify(key, body.seq == await asyncio.to_thread(db.last_speakable_seq, key))
        return Response(status_code=204)

    @app.post("/documents/{key}/position")
    def position(key: str, body: Seek):
        save_position(db, key, body.seq)
        return Response(status_code=204)

    @app.get("/documents/{key}/sentences/{seq}/audio")
    async def audio(key: str, seq: int):
        path = await queue.get_audio(key, seq)
        return FileResponse(path, media_type="audio/wav") if path else Response(status_code=204)

    @app.post("/documents/{key}/flags")
    def flag(key: str, body: Hotkey | Selection):
        if isinstance(body, Hotkey):
            start = end = body.seq
        else:
            start, end = sorted((body.start_seq, body.end_seq))
        flag, created = store_flag(db, key, body.mode, start, end)
        result = {
            "flag_id": flag.id,
            "start_seq": flag.start_seq,
            "end_seq": flag.end_seq,
            "status": flag.status,
            "mode": flag.mode,
        }
        return JSONResponse(result, 201 if created else 200)

    @app.post("/documents/{key}/export")
    async def export(key: str, body: ExportRequest):
        deadline = time.monotonic() + export_budget_s
        await asyncio.to_thread(db.summary, key)
        if llm is not None:
            with suppress(TimeoutError):
                async with asyncio.timeout(max(0, deadline - time.monotonic())):
                    await asyncio.to_thread(
                        run_pending, db, llm, key, flush=True, validate=validate, deadline=deadline
                    )
        return await asyncio.to_thread(export_document, db, key, body.format)

    @app.get("/ui/{asset}")
    def dev_asset(asset: str):
        if asset not in {"dev.html", "dev.js", "dev.css"}:
            raise ReadbackError("NOT_FOUND", 404)
        return FileResponse(UI / asset)

    dist = UI / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="reader")
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake-tts", action="store_true")
    args = parser.parse_args()
    voice = fake_synthesize if args.fake_tts else synthesize
    if not LLM_MODEL:
        parser.error("Set LLM_MODEL to an installed local Ollama model")
    app = create_app(DATA_DIR, synth=voice, llm=make_ollama_llm(LLM_MODEL))
    uvicorn.run(app, host="127.0.0.1", port=PORT)
