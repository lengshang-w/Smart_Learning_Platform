"""Resolve all runtime paths independently of the working directory."""
from dataclasses import dataclass
import os
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    repository_root: Path
    database_path: Path
    busy_timeout_ms: int = 5000

    @classmethod
    def from_environment(cls, repository_root: Path = REPOSITORY_ROOT):
        root = repository_root.resolve()
        value = os.environ.get("DATABASE_PATH", ".runtime/platform.sqlite3").strip()
        if not value or value == ":memory:":
            raise ValueError("DATABASE_PATH must name a persistent SQLite file")
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = root / path
        return cls(root, path.resolve())

    @property
    def resources_path(self):
        return self.repository_root / ".runtime" / "resources"

    def prepare_directories(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        for name in ("raw", "published", "logs", "pending"):
            (self.resources_path / name).mkdir(parents=True, exist_ok=True)

    def relative_resource_path(self, path: Path) -> str:
        """Only record resource paths underneath the repository runtime area."""
        resolved = path.resolve()
        resolved.relative_to(self.resources_path.resolve())
        return resolved.relative_to(self.repository_root).as_posix()
