import json
import threading
import time
from collections import defaultdict
from dataclasses import asdict

from audio.session import listened_pages
from config import (
    BATCH_PAGES,
    CONTEXT_PARAGRAPHS,
    FIRST_BATCH_PAGES,
    LLM_MAX_INPUT_TOKENS,
    MAX_FLAG_SENTENCES,
)
from storage.models import LLM, DiagramValidator, Flag
from synthesis.brief_pass import brief_pass
from synthesis.diagram_gate import diagram_pass
from synthesis.highlight_pass import highlight_pass
from synthesis.llm_client import BudgetExpired, LLMError, remaining, source_data, with_retries

WORKER = threading.Lock()


def merge_flags(flags: list[Flag]) -> list[tuple[int, int, list[int]]]:
    groups = []
    for flag in sorted(flags, key=lambda f: (f.start_seq, f.end_seq)):
        if groups:
            start, end, ids = groups[-1]
            if flag.start_seq <= end + 1 and flag.end_seq - start < MAX_FLAG_SENTENCES:
                ids.append(flag.id)
                groups[-1] = (start, max(end, flag.end_seq), ids)
                continue
        groups.append((flag.start_seq, flag.end_seq, [flag.id]))
    return groups


def next_batch(
    pages: list[int], listened: set[int], claimed: set[int], *, is_first: bool, flush: bool
) -> list[int] | None:
    size = FIRST_BATCH_PAGES if is_first else BATCH_PAGES
    run = []
    for page in pages:
        if page in claimed or page not in listened:
            if run and flush:
                return run
            run = []
        else:
            run.append(page)
            if len(run) == size:
                return run
    return run if flush and run else None


def flag_context(sentences, start, end):
    left, right = start, end
    for offset in range(CONTEXT_PARAGRAPHS + 1):
        first = sentences[left].paragraph
        while left > 0 and sentences[left - 1].paragraph == first:
            left -= 1
        last = sentences[right].paragraph
        while right + 1 < len(sentences) and sentences[right + 1].paragraph == last:
            right += 1
        if offset < CONTEXT_PARAGRAPHS:
            left = max(0, left - 1)
            right = min(len(sentences) - 1, right + 1)
    return sentences[left : right + 1]


def claim(db, doc_id, pages):
    with db.write() as con:
        batch_id = con.execute("INSERT INTO batches(doc_id) VALUES(?)", (doc_id,)).lastrowid
        con.executemany(
            "INSERT INTO batch_pages(doc_id,page,batch_id) VALUES(?,?,?)",
            ((doc_id, page, batch_id) for page in pages),
        )
    return batch_id


def save_results(db, doc_id, batch_id, results, brief, diagram):
    with db.write() as con:
        for highlight, ids in results:
            highlight_id = con.execute(
                "INSERT INTO highlights(doc_id,start_seq,end_seq,body_json) VALUES(?,?,?,?)",
                (doc_id, highlight.start_seq, highlight.end_seq, json.dumps(asdict(highlight))),
            ).lastrowid
            con.executemany(
                "UPDATE flags SET highlight_id=?,status='done' WHERE id=?",
                ((highlight_id, flag_id) for flag_id in ids),
            )
        if batch_id is not None:
            con.execute(
                "UPDATE batches SET status='done',brief_json=?,diagram_mermaid=? WHERE id=?",
                (brief.model_dump_json(), diagram, batch_id),
            )


def process(db, doc_id, ask, validate, sentences, flags, groups, batch_id=None, source=None):
    if batch_id is not None:
        db.connection.execute(
            "UPDATE batches SET status='running',attempts=attempts+1 WHERE id=?", (batch_id,)
        )
    results = []
    brief = diagram = None
    try:
        for start, end, ids in groups:
            mode = "selection" if any(flags[i].mode == "selection" for i in ids) else "hotkey"
            context = flag_context(sentences, start, end)
            results.append((highlight_pass(ask, context, start, end, mode), ids))
        if batch_id is not None:
            brief = brief_pass(ask, source, [h for h, ids in results])
            diagram = diagram_pass(ask, source, brief, validate)
    except (BudgetExpired, LLMError) as exc:
        status = "pending" if isinstance(exc, BudgetExpired) else "failed"
        with db.write() as con:
            if batch_id is not None:
                con.execute("UPDATE batches SET status=? WHERE id=?", (status, batch_id))
            con.executemany(
                "UPDATE flags SET status=? WHERE id=?",
                ((status, i) for start, end, ids in groups for i in ids),
            )
        if status == "pending":
            raise
    else:
        save_results(db, doc_id, batch_id, results, brief, diagram)


def schedule(db, llm, doc_id, flush, validate, deadline, retry_failed):
    con = db.connection
    ask = with_retries(llm, deadline)
    claimed = set()
    queued = defaultdict(list)
    for batch_id, status, page in con.execute(
        """SELECT b.id,b.status,p.page FROM batches b JOIN batch_pages p ON b.id=p.batch_id
           WHERE b.doc_id=? ORDER BY b.id,p.page""",
        (doc_id,),
    ):
        claimed.add(page)
        if status == "pending" or (retry_failed and status == "failed"):
            queued[batch_id].append(page)
    heard = listened_pages(db, doc_id)
    pages = [
        r[0]
        for r in con.execute(
            """SELECT DISTINCT s.page FROM sentences s JOIN pages p ON s.doc_id=p.doc_id AND s.page=p.number
           WHERE s.doc_id=? AND p.kind='body' AND s.tts_text!='' ORDER BY s.page""",
            (doc_id,),
        )
    ]
    if (
        not queued
        and not flush
        and not retry_failed
        and not next_batch(pages, heard, claimed, is_first=not claimed, flush=False)
    ):
        return
    sentences = db.sentences(doc_id)
    by_page = defaultdict(list)
    for sentence in sentences:
        by_page[sentence.page].append(sentence)
    flags = {
        row["id"]: Flag(**row)
        for row in con.execute(
            "SELECT id,doc_id,start_seq,end_seq,mode,status FROM flags WHERE doc_id=? AND status!='done'",
            (doc_id,),
        )
        if row["status"] == "pending" or retry_failed
    }
    groups = merge_flags(list(flags.values()))

    def run_batch(batch_id, batch):
        chosen = [g for g in groups if sentences[g[1]].page in batch]
        groups[:] = [g for g in groups if sentences[g[1]].page not in batch]
        source = [s for page in batch for s in by_page[page]]
        process(db, doc_id, ask, validate, sentences, flags, chosen, batch_id, source)

    for batch_id, batch in queued.items():
        remaining(deadline)
        run_batch(batch_id, batch)
    while batch := next_batch(pages, heard, claimed, is_first=not claimed, flush=flush):
        remaining(deadline)
        while (
            len(batch) > 1
            and len(source_data([s for page in batch for s in by_page[page]])) > 3 * LLM_MAX_INPUT_TOKENS
        ):
            batch.pop()
        batch_id = claim(db, doc_id, batch)
        claimed.update(batch)
        run_batch(batch_id, batch)
    for group in groups:
        if flush or any(flags[i].status == "failed" for i in group[2]):
            remaining(deadline)
            process(db, doc_id, ask, validate, sentences, flags, [group])


def run_pending(
    db, llm: LLM, doc_id: str, *, flush: bool, validate: DiagramValidator, deadline: float | None = None
) -> None:
    timeout = -1 if deadline is None else max(0, deadline - time.monotonic())
    if llm is None or not WORKER.acquire(timeout=timeout):
        return
    try:
        remaining(deadline)
        schedule(db, llm, doc_id, flush, validate, deadline, retry_failed=flush)
    except BudgetExpired:
        return
    finally:
        WORKER.release()


def recover(db, llm, validate):
    with WORKER:
        db.connection.execute("UPDATE batches SET status='pending' WHERE status='running'")
        docs = db.connection.execute("SELECT id FROM documents").fetchall()
        for (doc_id,) in docs:
            schedule(db, llm, doc_id, False, validate, None, retry_failed=True)
