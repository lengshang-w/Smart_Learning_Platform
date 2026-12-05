"""Search published learning resources and recommend resources for assessed points."""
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
    if not any(test['courseId'] in courses for test in report['tests']):
        return {}, 'no_assessments'

    points = [point for point in report['points'] if point['courseId'] in courses]
    if not points:
        return {}, 'no_point_evidence'
    result = {}
    for point in points:
        if point['weak']:
            key = point['pointId']
            if key not in result or point['percentage'] < result[key]['percentage']:
                result[key] = point
    return result, 'no_weak_points' if not result else 'no_matching_resources'


def read_publication(publication, result_id):
    try:
        return publication.read_published(result_id)
    except UploadError as error:
        if error.status not in (404, 503):
            raise
        return None


def canonical_points(payload):
    try:
        return {entry['id']: entry['name'] for entry in formal_points(payload)}
    except UploadError:
        return {}


def video_resources(db, publication, kind, with_identifiers):
    with db.connection() as connection:
        rows = connection.execute("""SELECT r.result_id,v.video_id,c.name AS category_name
            FROM video_understandings r JOIN videos v USING(video_id)
            LEFT JOIN course_categories c USING(category_id)
            WHERE r.review_status='published'
            ORDER BY r.published_at DESC,r.result_id""").fetchall()

    items, unavailable = [], 0
    for row in rows:
        payload = read_publication(publication, row['result_id'])
        if payload is None:
            unavailable += 1
            continue
        video_title = payload['video_title']
        canonical = canonical_points(payload) if with_identifiers else {}
        by_name = {name: identifier for identifier, name in canonical.items()}
        if kind == 'video':
            resources = [dict(title=video_title, duration_ms=payload['duration_ms'], start_ms=0,
                              end_ms=payload['duration_ms'],
                              knowledge_points=payload.get('video_knowledge_points') or list(dict.fromkeys(
                                  name for clip in payload['segments'] for name in clip['knowledge_points'])),
                              knowledge_point_ids=list(canonical))]
        else:
            resources = payload['segments']

        for resource in resources:
            points = resource['knowledge_points']
            item = dict(videoId=row['video_id'], videoTitle=video_title, segmentId=resource.get('segment_id'),
                        categoryName=row['category_name'], title=resource['title'], summary=resource.get('summary', ''),
                        durationMs=resource['duration_ms'], startMs=resource['start_ms'], endMs=resource['end_ms'],
                        knowledgePoints=points, teachingRoles=resource.get('teaching_roles', []))
            identifiers = []
            if with_identifiers and payload.get('knowledge_point_source') != 'test_fixture':
                # Legacy segments without IDs can use exact names from the approved whole video.
                identifiers = resource.get('knowledge_point_ids') or [by_name[name] for name in points if name in by_name]
            items.append((item, identifiers))
    return items, unavailable


def document_resources(db, publication, student):
    with db.connection() as connection:
        rows = connection.execute("""SELECT d.document_id,d.title,d.original_filename,d.size_bytes,
            c.name AS category_name,co.course_id,co.name AS course_title,s.section_id,s.title AS section_title,
            r.result_id
            FROM documents d JOIN section_documents sd USING(document_id)
            JOIN sections s USING(section_id)
            JOIN courses co ON co.course_id=s.course_id AND co.category_id=d.category_id
            JOIN course_memberships m ON m.course_id=co.course_id
            JOIN course_categories c ON c.category_id=d.category_id
            LEFT JOIN section_videos sv ON sv.section_id=s.section_id
            LEFT JOIN video_understandings r ON r.video_id=sv.video_id AND r.review_status='published'
            WHERE m.student_id=? AND m.status='active' AND co.status='published'
            ORDER BY d.created_at DESC,d.document_id,co.course_id,s.section_id,r.result_id""", (student,)).fetchall()

    documents, points_by_placement, publication_points = {}, {}, {}
    for row in rows:
        placement = (row['document_id'], row['section_id'])
        if placement not in documents:
            documents[placement] = dict(documentId=row['document_id'], title=row['title'],
                originalFilename=row['original_filename'], sizeBytes=row['size_bytes'],
                categoryName=row['category_name'], courseId=row['course_id'], courseTitle=row['course_title'],
                sectionId=row['section_id'], sectionTitle=row['section_title'])
            points_by_placement[placement] = {}
        result_id = row['result_id']
        if result_id:
            if result_id not in publication_points:
                payload = read_publication(publication, result_id)
                publication_points[result_id] = canonical_points(payload) if payload is not None else {}
            points_by_placement[placement].update(publication_points[result_id])

    items = []
    for placement, item in documents.items():
        points = points_by_placement[placement]
        item['knowledgePoints'] = list(dict.fromkeys(points.values()))
        items.append((item, list(points)))
    return items


def catalog(db, publication, student, *, kind, keyword, point, max_minutes, mode, page, page_size):
    recommended = mode == 'recommended'
    weaknesses, recommendation_state = weak_points(db, student) if recommended else ({}, None)
    if recommended and not weaknesses:
        resources, unavailable = [], 0
    elif kind == 'document':
        resources, unavailable = document_resources(db, publication, student), 0
    else:
        resources, unavailable = video_resources(db, publication, kind, bool(weaknesses))

    facets, items = set(), []
    keyword = keyword.strip().casefold()
    matched = False
    for item, identifiers in resources:
        if recommended:
            worst = min((weaknesses[key] for key in identifiers if key in weaknesses),
                        key=lambda value: (value['percentage'], value['pointId']), default=None)
            if worst is None:
                continue
            matched = True
            score = round(100 - worst['percentage'], 2)
            reason = f"近 30 天「{worst['name']}」关联题得分率为 {worst['percentage']:g}%。"
            if kind == 'document':
                reason += '该文档所在小节关联此知识点。'
            item.update(score=score, breakdown={'scoreDeficit': score}, source='rule', reason=reason)

        points = item['knowledgePoints']
        facets.update(points)
        if point and point not in points:
            continue
        if kind != 'document' and max_minutes and item['durationMs'] > max_minutes * 60000:
            continue
        searchable = (item['title'], item.get('originalFilename', ''), item.get('videoTitle', ''), item.get('summary', ''), *points)
        if keyword and keyword not in ' '.join(searchable).casefold():
            continue
        items.append(item)

    if recommended:
        items.sort(key=lambda item: (-item['score'], item.get('durationMs', 0),
                                     item.get('videoId') or item['documentId'], item.get('segmentId') or ''))
        if items:
            recommendation_state = 'ready'
        elif matched:
            recommendation_state = 'filtered_out'
    if kind == 'document':
        # Keep the first matching placement, or the strongest one for recommendations.
        unique = {}
        for item in items:
            unique.setdefault(item['documentId'], item)
        items = list(unique.values())
    offset = (page - 1) * page_size
    result = dict(items=items[offset:offset + page_size], total=len(items), page=page, pageSize=page_size,
                  knowledgePoints=sorted(facets), unavailableCount=unavailable)
    if recommended:
        result.update(recommendationState=recommendation_state, weakPointCount=len(weaknesses))
    return result
