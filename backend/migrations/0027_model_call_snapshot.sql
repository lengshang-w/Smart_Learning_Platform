-- Each call references its immutable task inputs through task_id.
-- Keep the task snapshot and per-call execution evidence; remove the duplicate.
ALTER TABLE model_calls DROP COLUMN request_snapshot_json;
