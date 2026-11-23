"""Section-scoped quiz prerequisites; new attempts freeze this evidence."""
import json


def section_evidence(c, student, course, section):
    scope = json.dumps([course, section], ensure_ascii=False, separators=(',', ':'))
    rows = c.execute('''SELECT sv.video_id, v.title, f.source_event_id
        FROM section_videos sv JOIN videos v USING(video_id)
        LEFT JOIN learning_completions f ON f.video_id=sv.video_id AND f.student_id=? AND f.scope_key=?
        WHERE sv.section_id=? ORDER BY sv.sort_order,sv.video_id''', (student, scope, section))
    items = [dict(videoId=r['video_id'], title=r['title'], completionEventId=r['source_event_id']) for r in rows]
    pending = [item for item in items if not item['completionEventId']]
    return dict(rule='section-videos-v1', courseId=course, sectionId=section,
                unlocked=not pending, videoCount=len(items), completedVideos=len(items)-len(pending),
                videos=items, pendingVideos=pending)


def active_attempt(c, student, quiz):
    return c.execute('''SELECT a.* FROM quiz_attempts a
        JOIN course_memberships m ON m.course_id=json_extract(a.paper_snapshot_json,'$.courseId')
        AND m.student_id=a.student_id AND m.status='active'
        AND m.revision=json_extract(a.paper_snapshot_json,'$.membershipRevision')
        WHERE a.student_id=? AND a.quiz_id=? AND a.status='in_progress' AND a.validity='valid'
        LIMIT 1''', (student, quiz)).fetchone()


def resumable(c, student, quiz):
    return active_attempt(c, student, quiz) is not None
