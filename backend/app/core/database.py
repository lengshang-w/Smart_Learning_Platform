"""Short-lived connections, explicit transactions and versioned SQL migrations."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3

from .config import Settings

MIGRATIONS_PATH = Path(__file__).resolve().parents[2] / "migrations"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sql_statements(script: str):
    # complete_statement also understands semicolons inside trigger bodies.
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        raise ValueError("Migration ends with an incomplete SQL statement")


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _open(self):
        connection = sqlite3.connect(
            self.settings.database_path,
            timeout=self.settings.busy_timeout_ms / 1000,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {self.settings.busy_timeout_ms:d}")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def connection(self):
        connection = self._open()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def initialize(self, migrations_path: Path = MIGRATIONS_PATH):
        self.settings.prepare_directories()
        with self.connection() as connection:
            if connection.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                raise RuntimeError("Could not enable SQLite WAL")
            connection.execute("PRAGMA synchronous = FULL")
        # One transaction covers version checks, DDL and migration bookkeeping.
        # Avoid executescript(): it can implicitly commit an existing transaction.
        with self.transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY NOT NULL,
                sha256 TEXT NOT NULL,
                applied_at TEXT NOT NULL
            ) STRICT""")
            files = sorted(migrations_path.glob("[0-9]*.sql"))
            if not files:
                raise RuntimeError("No database migrations found")
            known = {path.stem for path in files}
            applied = {row["version"]: row["sha256"] for row in
                       connection.execute("SELECT version, sha256 FROM schema_migrations")}
            if applied.keys() - known:
                raise RuntimeError("Database has migrations absent from this checkout")
            for path in files:
                script = path.read_text(encoding="utf-8")
                # Normalize checkout line endings so Windows/Linux hashes agree.
                digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
                if path.stem in applied:
                    if applied[path.stem] != digest:
                        raise RuntimeError(f"Applied migration changed: {path.name}")
                    continue
                for statement in sql_statements(script):
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations VALUES (?, ?, ?)",
                    (path.stem, digest, utc_now()),
                )

    def health(self):
        with self.connection() as connection:
            connection.execute("SELECT 1").fetchone()
            versions = [row[0] for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )]
        return {"status": "ok", "database": "sqlite", "migrations": versions}
