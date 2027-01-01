import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from app.errors import ReadbackError
from storage.models import Document, Sentence


def one(con, sql, *args):
    row = con.execute(sql, args).fetchone()
    if row is None:
        raise ReadbackError("NOT_FOUND", 404)
    return dict(row)


def many(con, sql, *args):
    return [dict(row) for row in con.execute(sql, args)]


def validate_seq(con, doc_id, seq):
    row = con.execute("SELECT tts_text FROM sentences WHERE doc_id=? AND seq=?", (doc_id, seq)).fetchone()
    if row is None:
        one(con, "SELECT id FROM documents WHERE id=?", doc_id)
        raise ReadbackError("BAD_SEQ")
    return row["tts_text"]


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.local = threading.local()
        self.connection.executescript(Path(__file__).with_name("schema.sql").read_text())

    @property
    def connection(self):
        if not hasattr(self.local, "con"):
            con = sqlite3.connect(self.path, isolation_level=None)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            self.local.con = con
        return self.local.con

    @contextmanager
    def write(self):
        with self.connection as con:
            con.execute("BEGIN IMMEDIATE")
            yield con

    def save(self, parsed, source, start, body_page, sentences, headings):
        key = parsed.content_hash
        with self.write() as con:
            created = con.execute(
                """
                INSERT INTO documents(id,title,source_type,source,default_start_seq,position_seq)
                VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING
            """,
                (key, parsed.title, parsed.source_type, source, start, start),
            ).rowcount
            if created:
                con.executemany(
                    "INSERT INTO pages VALUES(?,?,?,?)",
                    (
                        (key, page, label, "front_matter" if page < body_page else "body")
                        for page, label in parsed.page_labels.items()
                    ),
                )
                con.executemany(
                    "INSERT INTO sentences VALUES(?,?,?,?,?,?)",
                    ((key, s.seq, s.page, s.paragraph, s.raw_text, s.tts_text) for s in sentences),
                )
                con.executemany(
                    "INSERT INTO headings VALUES(?,?,?,?)",
                    ((key, h.level, h.title, h.start_seq) for h in headings),
                )
            row = one(
                con,
                """SELECT id,title,source_type,source,default_start_seq,created_at
                              FROM documents WHERE id=?""",
                key,
            )
            return Document(**row), bool(created)

    def summary(self, key):
        return one(
            self.connection,
            """SELECT id AS document_id,default_start_seq,position_seq AS resume_seq
                                       FROM documents WHERE id=?""",
            key,
        )

    def metadata(self, key):
        con = self.connection
        meta = self.summary(key)
        meta.update(one(con, "SELECT title,source_type FROM documents WHERE id=?", key))
        meta["pages"] = many(
            con,
            """
            SELECT p.number,p.label,p.kind,min(s.seq) AS first_seq,count(s.seq) AS sentence_count
            FROM pages p LEFT JOIN sentences s ON p.doc_id=s.doc_id AND p.number=s.page
            WHERE p.doc_id=? GROUP BY p.number ORDER BY p.number
        """,
            key,
        )
        meta["headings"] = many(
            con,
            """SELECT level,title,start_seq FROM headings
                                       WHERE doc_id=? ORDER BY start_seq""",
            key,
        )
        meta["flags"] = many(
            con,
            "SELECT start_seq,end_seq FROM flags WHERE doc_id=? ORDER BY start_seq,end_seq",
            key,
        )
        return meta

    def page(self, key, number):
        con = self.connection
        page = one(con, "SELECT number,label,kind FROM pages WHERE doc_id=? AND number=?", key, number)
        page["sentences"] = many(
            con,
            """SELECT seq,paragraph,raw_text,tts_text FROM sentences
                                         WHERE doc_id=? AND page=? ORDER BY seq""",
            key,
            number,
        )
        return page

    def sentences(self, key):
        rows = self.connection.execute(
            """
            SELECT s.doc_id,s.seq,s.page,s.paragraph,p.kind,s.raw_text,s.tts_text,p.label
            FROM sentences s JOIN pages p ON s.doc_id=p.doc_id AND s.page=p.number
            WHERE s.doc_id=? ORDER BY s.seq
        """,
            (key,),
        )
        return [Sentence(*row) for row in rows]

    def speech(self, key, seq):
        return one(self.connection, "SELECT tts_text FROM sentences WHERE doc_id=? AND seq=?", key, seq)[
            "tts_text"
        ]

    def last_speakable_seq(self, key):
        return self.connection.execute(
            "SELECT max(seq) FROM sentences WHERE doc_id=? AND tts_text!=''", (key,)
        ).fetchone()[0]
