"""Student search and revision recommendations over verified publications."""
from datetime import datetime, timedelta, timezone

from ..resources.formal_points import formal_points
from ..resources.uploads import UploadError
from .quiz_analytics import personal


def weak_points(db, student):
    now = datetime.now(timezone.utc)

    def stamp(value):
        return value.isoformat(timespec='milliseconds').replace('+00:00', 'Z')

    report = personal(db, student, stamp(now - timedelta(days=30)), stamp(now))
    with db.connection() as connection:
        courses = {row[0] for row in connection.execute("""SELECT m.course_id
            FROM course_memberships m JOIN courses c USING(course_id)
            WHERE m.student_id=? AND m.status='active' AND c.status='published'""", (student,))}
    result = {}
    for point in report['points']:
        if point['status'] == 'failed' and point['courseId'] in courses:
            key = point['pointId']
            if key not in result or point['percentage'] < result[key]['percentage']:
                result[key] = point
    return result


def catalog(db, publication, student, *, kind, keyword, point, max_minutes, mode, page, page_size):
    with db.connection() as connection:
        rows = connection.execute("""SELECT r.result_id,v.video_id,c.name AS category_name
            FROM video_understandings r JOIN videos v USING(video_id)
            LEFT JOIN course_categories c USING(category_id)
            WHERE r.review_status='published'
            ORDER BY r.published_at DESC,r.result_id""").fetchall()

    weaknesses = weak_points(db, student) if mode == 'recommended' else {}
    facets, items, unavailable = set(), [], 0
    keyword = keyword.strip().casefold()
    for row in rows:
        try:
            payload = publication.read_published(row['result_id'])
        except UploadError as error:
            if error.status not in (404, 503):
                raise
            unavailable += 1
            continue
        video_title = payload['video_title']
        if weaknesses:
            try:
                canonical = {entry['name']: entry['id'] for entry in formal_points(payload)}
            except UploadError:
                canonical = {}  # Broken identifiers cannot serve as recommendation evidence.
        else:
            canonical = {}
        if kind == 'video':
            segments = [dict(title=video_title, duration_ms=payload['duration_ms'], start_ms=0,
                             end_ms=payload['duration_ms'],
                             knowledge_points=payload.get('video_knowledge_points') or list(dict.fromkeys(
                                 name for clip in payload['segments'] for name in clip['knowledge_points'])),
                             knowledge_point_ids=list(canonical.values()))]
        else:
            segments = payload['segments']
        for resource in segments:
            points = resource['knowledge_points']
            facets.update(points)
            if point and point not in points:
                continue
            if max_minutes and resource['duration_ms'] > max_minutes * 60000:
                continue
            summary = resource.get('summary', '')
            if keyword and keyword not in ' '.join([video_title, resource['title'], summary, *points]).casefold():
                continue
            item = dict(videoId=row['video_id'], videoTitle=video_title, segmentId=resource.get('segment_id'),
                        categoryName=row['category_name'], title=resource['title'], summary=summary,
                        durationMs=resource['duration_ms'], startMs=resource['start_ms'], endMs=resource['end_ms'],
                        knowledgePoints=points, teachingRoles=resource.get('teaching_roles', []))
            if mode == 'recommended':
                # Legacy clips without IDs can inherit an exact-name match from their approved video.
                identifiers = resource.get('knowledge_point_ids') or [canonical[name] for name in points if name in canonical]
                worst = min((weaknesses[key] for key in identifiers if key in weaknesses),
                            key=lambda value: (value['percentage'], value['pointId']), default=None)
                if worst is None:
                    continue
                score = round(100 - worst['percentage'], 2)
                item.update(score=score, breakdown={'scoreDeficit': score}, source='rule',
                            reason=f"近30天「{worst['name']}」测验得分率为 {worst['percentage']:g}%，可复习相关内容。")
            items.append(item)
    if mode == 'recommended':
        items.sort(key=lambda item: (-item['score'], item['durationMs'], item['videoId'], item['segmentId'] or ''))
    offset = (page - 1) * page_size
    return dict(items=items[offset:offset + page_size], total=len(items), page=page, pageSize=page_size,
                knowledgePoints=sorted(facets), unavailableCount=unavailable)
