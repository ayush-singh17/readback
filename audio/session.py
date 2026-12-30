from app.errors import ReadbackError
from config import LISTENED_RATIO, LOOKBACK_SENTENCES, MAX_FLAG_SENTENCES
from storage.db import one, validate_seq
from storage.models import Flag, Heading


def start_seek(db, doc_id: str, seq: int) -> int:
    with db.write() as con:
        validate_seq(con, doc_id, seq)
        return one(
            con,
            """UPDATE documents SET position_seq=?,epoch=epoch+1
                           WHERE id=? RETURNING epoch""",
            seq,
            doc_id,
        )["epoch"]


def save_position(db, doc_id, seq):
    with db.write() as con:
        validate_seq(con, doc_id, seq)
        con.execute("UPDATE documents SET position_seq=? WHERE id=?", (seq, doc_id))


def record_played(db, doc_id: str, seq: int, epoch: int) -> None:
    with db.write() as con:
        current = one(con, "SELECT epoch FROM documents WHERE id=?", doc_id)["epoch"]
        if not validate_seq(con, doc_id, seq) or not 0 < epoch <= current:
            raise ReadbackError("BAD_SEQ")
        last = con.execute(
            "SELECT seq,epoch FROM play_log WHERE doc_id=? ORDER BY id DESC LIMIT 1", (doc_id,)
        ).fetchone()
        if last is None or tuple(last) != (seq, epoch):
            con.execute("INSERT INTO play_log(doc_id,seq,epoch) VALUES(?,?,?)", (doc_id, seq, epoch))
        if epoch == current:
            con.execute("UPDATE documents SET position_seq=? WHERE id=?", (seq, doc_id))


def listened_pages(db, doc_id: str) -> set[int]:
    return {
        row[0]
        for row in db.connection.execute(
            """
        SELECT s.page FROM sentences s
        LEFT JOIN (SELECT DISTINCT seq FROM play_log WHERE doc_id=?) p ON s.seq=p.seq
        WHERE s.doc_id=? AND s.tts_text!=''
        GROUP BY s.page HAVING count(p.seq) >= ? * count(*)
    """,
            (doc_id, doc_id, LISTENED_RATIO),
        )
    }


def store_flag(db, doc_id, mode, start, end):
    start, end = sorted((start, end))
    with db.write() as con:
        epoch = one(con, "SELECT epoch FROM documents WHERE id=?", doc_id)["epoch"]
        validate_seq(con, doc_id, start)
        validate_seq(con, doc_id, end)
        if mode == "hotkey":
            rows = con.execute(
                """
                SELECT s.seq, EXISTS(SELECT 1 FROM play_log p
                    WHERE p.doc_id=s.doc_id AND p.seq=s.seq AND p.epoch=?)
                FROM sentences s WHERE s.doc_id=? AND s.seq<? AND s.tts_text!=''
                ORDER BY s.seq DESC LIMIT ?
            """,
                (epoch, doc_id, end, LOOKBACK_SENTENCES),
            )
            for seq, heard in rows:
                if not heard:
                    break
                start = seq
        elif end - start + 1 > MAX_FLAG_SENTENCES:
            raise ReadbackError("TOO_LONG")
        created = con.execute(
            """
            INSERT INTO flags(doc_id,start_seq,end_seq,mode) VALUES(?,?,?,?)
            ON CONFLICT(doc_id,start_seq,end_seq) DO NOTHING
        """,
            (doc_id, start, end, mode),
        ).rowcount
        row = one(
            con,
            """SELECT id,doc_id,start_seq,end_seq,mode,status FROM flags
                          WHERE doc_id=? AND start_seq=? AND end_seq=?""",
            doc_id,
            start,
            end,
        )
        return Flag(**row), bool(created)


def flag_from_hotkey(db, doc_id: str, current_seq: int) -> Flag:
    return store_flag(db, doc_id, "hotkey", current_seq, current_seq)[0]


def flag_from_selection(db, doc_id: str, start_seq: int, end_seq: int) -> Flag:
    return store_flag(db, doc_id, "selection", start_seq, end_seq)[0]


def next_heading_seq(headings: list[Heading], current_seq: int) -> int | None:
    return min((h.start_seq for h in headings if h.start_seq > current_seq), default=None)
