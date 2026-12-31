PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source TEXT NOT NULL,
    default_start_seq INTEGER NOT NULL,
    position_seq INTEGER NOT NULL,
    epoch INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pages (
    doc_id TEXT REFERENCES documents,
    number INTEGER NOT NULL,
    label TEXT NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY(doc_id, number)
);
CREATE TABLE IF NOT EXISTS sentences (
    doc_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    page INTEGER NOT NULL,
    paragraph INTEGER NOT NULL,
    raw_text TEXT NOT NULL,
    tts_text TEXT NOT NULL,
    PRIMARY KEY(doc_id, seq),
    FOREIGN KEY(doc_id, page) REFERENCES pages
);
CREATE INDEX IF NOT EXISTS page_sentences ON sentences(doc_id, page, seq);
CREATE TABLE IF NOT EXISTS headings (
    doc_id TEXT NOT NULL,
    level INTEGER NOT NULL,
    title TEXT NOT NULL,
    start_seq INTEGER NOT NULL,
    FOREIGN KEY(doc_id, start_seq) REFERENCES sentences
);
CREATE TABLE IF NOT EXISTS play_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(doc_id, seq) REFERENCES sentences
);
CREATE INDEX IF NOT EXISTS heard ON play_log(doc_id, seq, epoch);
CREATE INDEX IF NOT EXISTS recent ON play_log(doc_id, id);
CREATE TABLE IF NOT EXISTS flags (
    id INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL,
    start_seq INTEGER NOT NULL,
    end_seq INTEGER NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    highlight_id INTEGER,
    UNIQUE(doc_id, start_seq, end_seq),
    FOREIGN KEY(doc_id, start_seq) REFERENCES sentences,
    FOREIGN KEY(doc_id, end_seq) REFERENCES sentences
);
CREATE TABLE IF NOT EXISTS highlights (
    id INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents,
    start_seq INTEGER NOT NULL,
    end_seq INTEGER NOT NULL,
    body_json TEXT NOT NULL,
    FOREIGN KEY(doc_id, start_seq) REFERENCES sentences,
    FOREIGN KEY(doc_id, end_seq) REFERENCES sentences
);
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','done','failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    brief_json TEXT,
    diagram_mermaid TEXT,
    UNIQUE(doc_id,id)
);
CREATE TABLE IF NOT EXISTS batch_pages (
    doc_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    PRIMARY KEY(doc_id,page),
    FOREIGN KEY(doc_id,page) REFERENCES pages,
    FOREIGN KEY(doc_id,batch_id) REFERENCES batches(doc_id,id)
);
CREATE INDEX IF NOT EXISTS pages_by_batch ON batch_pages(batch_id,page);
