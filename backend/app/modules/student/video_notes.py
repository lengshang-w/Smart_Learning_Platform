"""Timestamped, student-owned notes with idempotent writes."""
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...core.database import utc_now


class NoteInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    noteId: str = Field(min_length=1, max_length=128)
    positionMs: int = Field(ge=0, strict=True)
    content: str = Field(min_length=1, max_length=4000)


def present(row):
    return dict(noteId=row['note_id'], videoId=row['video_id'], positionMs=row['position_ms'],
                content=row['content'], createdAt=row['created_at'])


def list_notes(db, student, video):
    with db.connection() as connection:
        rows = connection.execute("""SELECT * FROM student_video_notes
            WHERE student_id=? AND video_id=? ORDER BY position_ms,created_at,note_id""",
            (student, video)).fetchall()
    return dict(items=[present(row) for row in rows])


def save_note(db, student, video, note):
    with db.transaction() as connection:
        old = connection.execute('SELECT * FROM student_video_notes WHERE student_id=? AND note_id=?',
                                 (student, note.noteId)).fetchone()
        if old:
            if (old['video_id'], old['position_ms'], old['content']) == (video, note.positionMs, note.content):
                return present(old)
            raise HTTPException(409, '笔记已保存，请刷新列表再新建笔记。')
        row = connection.execute("""SELECT v.duration_ms FROM videos v
            JOIN video_understandings r USING(video_id)
            WHERE v.video_id=? AND r.review_status='published'""", (video,)).fetchone()
        if not row:
            raise HTTPException(404, '未找到正式发布的视频。')
        if note.positionMs > row['duration_ms']:
            raise HTTPException(422, '笔记时间超出视频范围。')
        created = utc_now()
        connection.execute('INSERT INTO student_video_notes VALUES (?,?,?,?,?,?)',
                           (student, note.noteId, video, note.positionMs, note.content, created))
    return dict(noteId=note.noteId, videoId=video, positionMs=note.positionMs,
                content=note.content, createdAt=created)
