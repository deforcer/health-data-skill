PRAGMA application_id = 1212437297;
PRAGMA user_version = 1;
CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE documents (
    id TEXT PRIMARY KEY, bytes INTEGER NOT NULL, adapter TEXT NOT NULL,
    options TEXT NOT NULL, cache_key TEXT NOT NULL, state TEXT NOT NULL,
    series TEXT NOT NULL, coverage TEXT NOT NULL
);
CREATE TABLE origins (
    batch TEXT, received TEXT NOT NULL, source TEXT, path TEXT,
    document TEXT REFERENCES documents, PRIMARY KEY(batch, source, path, document)
);
CREATE INDEX origin_doc ON origins(document);
CREATE TABLE records (
    id TEXT PRIMARY KEY, document TEXT REFERENCES documents, locator TEXT NOT NULL,
    method TEXT NOT NULL, raw TEXT NOT NULL, kind TEXT NOT NULL,
    body TEXT NOT NULL, issues TEXT NOT NULL, UNIQUE(document,locator,kind)
);
CREATE INDEX record_order ON records(kind, document, locator);
CREATE TABLE edits (
    seq INTEGER PRIMARY KEY, record TEXT NOT NULL, changed TEXT NOT NULL,
    reason TEXT NOT NULL, prior TEXT NOT NULL, changes TEXT NOT NULL,
    verified INTEGER NOT NULL, raw_hash TEXT NOT NULL
);
CREATE INDEX edited ON edits(record);
CREATE TABLE history (seq INTEGER PRIMARY KEY, stamp TEXT, operation TEXT, detail TEXT);
CREATE TABLE targets (name TEXT PRIMARY KEY, current TEXT, confirmed TEXT);
