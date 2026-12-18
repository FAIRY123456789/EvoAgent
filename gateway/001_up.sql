BEGIN;
CREATE TABLE IF NOT EXISTS plans(
    owner TEXT PRIMARY KEY, plan_id TEXT NOT NULL UNIQUE, version INTEGER NOT NULL,
    facts INTEGER NOT NULL, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drafts(
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, base INTEGER NOT NULL, digest TEXT NOT NULL,
    created REAL NOT NULL, expires REAL NOT NULL, status TEXT NOT NULL, parent TEXT,
    base_hash TEXT NOT NULL, seed TEXT, result TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS draft_scope ON drafts(owner, status);
CREATE TABLE IF NOT EXISTS commits(
    draft_id TEXT PRIMARY KEY REFERENCES drafts(id), owner TEXT NOT NULL, response TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
    event_id TEXT PRIMARY KEY, owner TEXT NOT NULL, plan_id TEXT NOT NULL, task_id TEXT NOT NULL,
    block_id TEXT NOT NULL, reps_per_set INTEGER NOT NULL CHECK (reps_per_set>0),
    unit TEXT NOT NULL, event_time TEXT NOT NULL, UNIQUE(plan_id,block_id)
);
CREATE TABLE IF NOT EXISTS receipts(
    owner TEXT NOT NULL, op TEXT NOT NULL, request_key TEXT NOT NULL, digest TEXT NOT NULL, response TEXT NOT NULL,
    PRIMARY KEY(owner,op,request_key)
);
CREATE TABLE IF NOT EXISTS demo_events(
    kind TEXT NOT NULL, stable_id TEXT NOT NULL, recorded REAL NOT NULL,
    PRIMARY KEY(kind,stable_id)
);
PRAGMA user_version=1;
COMMIT;
