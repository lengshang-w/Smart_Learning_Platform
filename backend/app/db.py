"""Run from repository root: python -m backend.app.db init|seed-demo|seed-candidates|seed-questions|check."""
import argparse
import json

from .core.config import Settings
from .core.database import Database, utc_now


def seed_demo(database: Database):
    """One explicit, unpublished fixture. Never performs OSS/model requests."""
    now = utc_now()
    with database.transaction() as connection:
        connection.execute("""INSERT INTO videos (
            video_id, title, oss_bucket, oss_object_key, file_sha256,
            size_bytes, duration_ms, media_info_json, uploaded_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO NOTHING""", (
            "demo-video-001", "[演示占位] 未上传的示例视频", "demo-not-a-real-bucket",
            "demo/not-uploaded.mp4", "0" * 64, 1, 60000,
            json.dumps({"demo": True, "playable": False}), "demo-teacher", now, now,
        ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "seed-demo", "seed-candidates", "seed-questions", "check"))
    args = parser.parse_args()
    database = Database(Settings.from_environment())
    database.initialize()
    if args.command == "seed-demo":
        seed_demo(database)
    if args.command == "seed-candidates":
        from .modules.resources.analysis import seed_test_candidates
        seed_test_candidates(database)
    if args.command == "seed-questions":
        from .core.auth import AuthService
        from .modules.resources.category import assign_test_category_owner
        from .modules.resources.question_seed import seed_question_examples
        AuthService(database).initialize()
        assign_test_category_owner(database)
        seed_question_examples(database)
    print(json.dumps(database.health(), ensure_ascii=False))


if __name__ == "__main__":
    main()
