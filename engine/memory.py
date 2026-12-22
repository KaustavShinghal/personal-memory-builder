"""Local source archive and evidence retrieval for ChatGPT exports."""

import hashlib
import sqlite3

SCHEMA = '''
CREATE TABLE IF NOT EXISTS archives (signature TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL, updated REAL,
    current_node TEXT, private INTEGER NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    node TEXT NOT NULL, parent TEXT, role TEXT NOT NULL, created REAL,
    branch_position INTEGER, text TEXT NOT NULL,
    PRIMARY KEY (chat_id, node)
);
CREATE INDEX IF NOT EXISTS message_branch ON messages(chat_id, branch_position);
CREATE TABLE IF NOT EXISTS passages (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    position INTEGER NOT NULL, text TEXT NOT NULL, sources TEXT NOT NULL,
    UNIQUE (chat_id, position)
);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_search USING fts5(
    text, title, tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS passage_delete AFTER DELETE ON passages BEGIN
    DELETE FROM passage_search WHERE rowid=old.id;
END;
CREATE TABLE IF NOT EXISTS vectors (
    passage_id INTEGER PRIMARY KEY REFERENCES passages(id) ON DELETE CASCADE,
    vector BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, scope TEXT NOT NULL, statement TEXT NOT NULL,
    evidence TEXT NOT NULL, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    observed_at REAL, status TEXT NOT NULL DEFAULT 'candidate', supersedes TEXT
);
CREATE TABLE IF NOT EXISTS extraction (
    request_id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_calls (
    id INTEGER PRIMARY KEY, run TEXT NOT NULL, operation TEXT NOT NULL, reserve REAL NOT NULL,
    actual REAL, started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


def connect(path, read_only=False):
    if read_only:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=30)
        db.execute('PRAGMA journal_mode=DELETE')
        db.executescript(SCHEMA)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def digest(data):
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def citation_details(db, chat_id, node=None):
    origin = chat_id.split(':', 1)[0] if ':' in chat_id else 'chatgpt'
    return dict(origin=origin, url=None, citation=f"{origin} / {chat_id} / {node or 'conversation'}")


def spans(text, size=2300):
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind(sep, start + size // 2, end) for sep in ('\n', ' '))
            if boundary >= 0:
                end = boundary + 1
        yield start, end
        start = end


def windows(rows, target=2700):
    lines, sources, size = [], [], 0
    for row in rows:
        for start, end in spans(row['text']):
            line = f"{row['role']}: {row['text'][start:end]}"
            if size + len(line) > target and lines:
                yield '\n\n'.join(lines), sources
                lines, sources, size = [], [], 0
            lines.append(line)
            sources.append([row['node'], start, end])
            size += len(line) + 2
    if lines:
        yield '\n\n'.join(lines), sources


def vector_search(db, query_vector):
    import array
    import heapq
    import itertools
    import math
    try:
        import numpy as np
    except ImportError:
        np = None
    cursor = db.execute('SELECT passage_id, vector FROM vectors')
    if np is None:
        def score():
            for row in cursor:
                values = array.array('f')
                values.frombytes(row['vector'])
                yield math.fsum(a * b for a, b in zip(values, query_vector, strict=True)), row['passage_id']
        return [key for _, key in heapq.nlargest(100, score())]
    def score_blocks():
        query = np.asarray(query_vector, dtype='<f4')
        while block := list(itertools.islice(cursor, 2048)):
            matrix = np.frombuffer(b''.join(row['vector'] for row in block), dtype='<f4').reshape(-1, len(query))
            yield from zip(matrix @ query, (row['passage_id'] for row in block))
    return [key for _, key in heapq.nlargest(100, score_blocks())]
