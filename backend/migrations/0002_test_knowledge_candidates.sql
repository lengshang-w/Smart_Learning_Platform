CREATE TABLE resource_knowledge_candidates (
    candidate_id TEXT PRIMARY KEY NOT NULL,
    pool_id TEXT NOT NULL,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    source TEXT NOT NULL CHECK(source IN ('test_fixture')),
    created_at TEXT NOT NULL,
    UNIQUE(pool_id, name),
    UNIQUE(pool_id, sort_order)
) STRICT;
