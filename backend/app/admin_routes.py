from fastapi import APIRouter, Depends, Request

from .core.auth import require_roles

router = APIRouter(prefix='/api/admin', tags=['admin'], dependencies=[Depends(require_roles('admin'))])


@router.get('/activity')
def activity(request: Request):
    with request.app.state.database.connection() as connection:
        tasks = connection.execute("""
            SELECT t.task_id AS id, v.title, t.status, t.created_at AS time, t.error_code AS error
            FROM video_analysis_tasks t JOIN videos v USING(video_id)
            ORDER BY t.created_at DESC, t.task_id DESC LIMIT 100
        """).fetchall()
        calls = connection.execute("""
            SELECT c.call_id AS id, c.task_id AS taskId, c.model, c.status,
                   c.started_at AS time, c.elapsed_ms AS elapsedMs, c.error_code AS error
            FROM model_calls c ORDER BY c.started_at DESC, c.call_id DESC LIMIT 100
        """).fetchall()
    return {'tasks': [dict(row) for row in tasks], 'calls': [dict(row) for row in calls]}
