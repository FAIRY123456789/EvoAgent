-- Only for the disposable lab database.
BEGIN;
DROP TABLE IF EXISTS demo_events;
DROP TABLE IF EXISTS receipts;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS commits;
DROP TABLE IF EXISTS drafts;
DROP TABLE IF EXISTS plans;
PRAGMA user_version=0;
COMMIT;
