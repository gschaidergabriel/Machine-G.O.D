-- Machine God retrieval ledger (rt_*): FTS5 index over durable_memory kept in sync by triggers, query aliases, per-memory expansions, gold set + eval gate.
-- Copied from the improved stick DB (2026-12-04), idempotent (IF NOT EXISTS). Apply with executescript.
CREATE VIRTUAL TABLE IF NOT EXISTS rt_fts USING fts5(subject, value, kind, exp, memory_id UNINDEXED, tokenize='unicode61 remove_diacritics 2', prefix='2 3 4');
CREATE TABLE IF NOT EXISTS rt_alias(term TEXT, alt TEXT, n INTEGER, weight REAL, status TEXT, ts REAL, src TEXT, PRIMARY KEY(term, alt));
CREATE TABLE IF NOT EXISTS rt_eval(id INTEGER PRIMARY KEY, ts REAL, variant TEXT, accepted INTEGER, rows INTEGER, n INTEGER, mrr REAL, hit REAL, empty REAL, p50_us INTEGER, chars REAL, note TEXT);
CREATE TABLE IF NOT EXISTS rt_exp(memory_id TEXT PRIMARY KEY, text TEXT NOT NULL, src TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS rt_feedback(id INTEGER PRIMARY KEY, ts REAL, log_id INTEGER, memory_id TEXT, signal TEXT);
CREATE TABLE IF NOT EXISTS rt_gold(id INTEGER PRIMARY KEY, q TEXT, memory_id TEXT, split TEXT, src TEXT, UNIQUE(q, memory_id));
CREATE TABLE IF NOT EXISTS rt_log(id INTEGER PRIMARY KEY, ts REAL, asker TEXT, q TEXT, k INTEGER, hits TEXT, n INTEGER, top REAL, us INTEGER, chars INTEGER, ver INTEGER);
CREATE TABLE IF NOT EXISTS rt_param_hist(ver INTEGER PRIMARY KEY, json TEXT NOT NULL, ts REAL, why TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS rt_vocab USING fts5vocab(rt_fts, 'row');
CREATE INDEX IF NOT EXISTS rt_log_ts ON rt_log(ts);
CREATE TRIGGER IF NOT EXISTS rt_ad AFTER DELETE ON durable_memory BEGIN DELETE FROM rt_fts WHERE rowid = old.rowid; END;
CREATE TRIGGER IF NOT EXISTS rt_ai AFTER INSERT ON durable_memory BEGIN
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;
CREATE TRIGGER IF NOT EXISTS rt_au AFTER UPDATE OF subject, value, kind ON durable_memory BEGIN
  DELETE FROM rt_fts WHERE rowid = old.rowid;
  INSERT INTO rt_fts(rowid, subject, value, kind, exp, memory_id) VALUES (new.rowid, new.subject, new.value, new.kind, COALESCE((SELECT text FROM rt_exp WHERE memory_id = new.memory_id), ''), new.memory_id);
END;
