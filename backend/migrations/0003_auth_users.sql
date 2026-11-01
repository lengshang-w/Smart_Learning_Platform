CREATE TABLE auth_users (
    id TEXT PRIMARY KEY NOT NULL,
    username TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'admin')),
    name TEXT NOT NULL,
    salt TEXT NOT NULL,
    hash TEXT NOT NULL CHECK (length(hash) = 128)
) STRICT;
