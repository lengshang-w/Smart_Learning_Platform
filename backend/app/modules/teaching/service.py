"""Course organization service: catalog CRUD, binding, publishing, roster, points."""
import hashlib
import json
import uuid
from unicodedata import normalize

from ...core.database import utc_now
from ..resources.formal_points import formal_points
from ..resources.publication import PublicationService
from ..resources.uploads import UploadError
from .errors import TeachingError


def _list(value):
    return value if isinstance(value, list) else []


class TeachingService:
    def __init__(self, database):
        self.db = database

    def _editable(self, connection, course_id, user_id=None):
        course = connection.execute('SELECT * FROM courses WHERE course_id=?', (course_id,)).fetchone()
        if not course:
            raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
        self._require_owner(connection, course_id, user_id, course)
        if course['status'] == 'published':
            raise TeachingError('COURSE_PUBLISHED', '请先下架课程，再编辑课程内容', 409)

    @staticmethod
    def _require_owner(connection, course_id, user_id, course=None):
        if user_id is None:
            return
        course = course or connection.execute('SELECT teacher_id FROM courses WHERE course_id=?', (course_id,)).fetchone()
        if not course:
            raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
        if course['teacher_id'] != user_id:
            raise TeachingError('COURSE_FORBIDDEN', '仅课程创建教师可操作', 403)

    def _swap_order(self, c, table, key, parent, row, order):
        other = c.execute(f'SELECT * FROM {table} WHERE {parent}=? AND sort_order=? AND {key}!=?',
                          (row[parent], order, row[key])).fetchone()
        if other:
            temporary = c.execute(f'SELECT MAX(sort_order)+1 FROM {table} WHERE {parent}=?', (row[parent],)).fetchone()[0]
            c.execute(f'UPDATE {table} SET sort_order=? WHERE {key}=?', (temporary, other[key]))
            c.execute(f'UPDATE {table} SET sort_order=? WHERE {key}=?', (order, row[key]))
            c.execute(f'UPDATE {table} SET sort_order=?,updated_at=? WHERE {key}=?', (row['sort_order'], utc_now(), other[key]))
            if table == 'sections' and other['revision'] > 0:
                c.execute('UPDATE sections SET revision=revision+1 WHERE section_id=?', (other[key],))

    def _arrangement_hash(self, c, course_id):
        course = c.execute('SELECT name FROM courses WHERE course_id=?', (course_id,)).fetchone()
        chapters = c.execute('SELECT chapter_id,title,sort_order FROM chapters WHERE course_id=? ORDER BY sort_order, chapter_id', (course_id,)).fetchall()
        sections = c.execute('''SELECT s.section_id,s.chapter_id,s.title,s.sort_order FROM sections s
            JOIN chapters ch USING(chapter_id) WHERE ch.course_id=? ORDER BY s.sort_order, s.section_id''', (course_id,)).fetchall()
        videos = c.execute('''SELECT sv.section_id,sv.video_id,sv.sort_order,sv.is_required FROM section_videos sv
            JOIN sections s USING(section_id) JOIN chapters ch USING(chapter_id)
            WHERE ch.course_id=? ORDER BY sv.section_id, sv.sort_order''', (course_id,)).fetchall()
        quizzes = c.execute('''SELECT q.section_id,q.quiz_id,q.title,i.question_id,i.sort_order,i.max_score
            FROM quizzes q LEFT JOIN quiz_items i USING(quiz_id)
            JOIN sections s ON s.section_id=q.section_id WHERE s.course_id=?
            ORDER BY q.section_id,i.sort_order,i.question_id''', (course_id,)).fetchall()
        payload = {
            'name': course['name'],
            'chapters': [[ch['chapter_id'], ch['title'], ch['sort_order']] for ch in chapters],
            'sections': [[s['section_id'], s['chapter_id'], s['title'], s['sort_order']] for s in sections],
            'videos': [[v['section_id'], v['video_id'], v['sort_order'], v['is_required']] for v in videos],
        }
        if quizzes:
            payload['quizzes'] = [list(q) for q in quizzes]
        documents = c.execute('''SELECT sd.section_id,sd.document_id,sd.sort_order
            FROM section_documents sd JOIN sections s USING(section_id) WHERE s.course_id=?
            ORDER BY sd.section_id,sd.sort_order,sd.document_id''', (course_id,)).fetchall()
        # Preserve existing publication hashes for courses with no documents.
        if documents:
            payload['documents'] = [list(d) for d in documents]
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()

    def publish_course(self, course_id, user_id):
        with self.db.transaction() as c:
            course = c.execute('SELECT * FROM courses WHERE course_id=?', (course_id,)).fetchone()
            if not course:
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            self._require_owner(c, course_id, user_id, course)
            sections = c.execute('SELECT * FROM teaching_sections WHERE course_id=?', (course_id,)).fetchall()
            if not sections:
                raise TeachingError('COURSE_EMPTY', '请先建立至少一个小节', 409)
            for section in sections:
                self._validate_videos(c, json.loads(section['video_ids_json']), json.loads(section['required_video_ids_json']), course_id)
            if c.execute('''SELECT 1 FROM section_documents sd JOIN sections s USING(section_id)
                    JOIN documents d USING(document_id) WHERE s.course_id=? AND d.category_id IS NOT ?''',
                    (course_id,course['category_id'])).fetchone():
                raise TeachingError('RESOURCE_CATEGORY_MISMATCH', '文档与课程必须属于同一类别', 409)
            # First publication raises every section from V0 to V1; later publications keep it.
            c.execute("UPDATE sections SET revision=MAX(revision,1) WHERE chapter_id IN (SELECT chapter_id FROM chapters WHERE course_id=?)", (course_id,))
            digest = self._arrangement_hash(c, course_id)
            changed = course['published_arrangement_hash'] != digest
            version = course['published_version'] + (1 if changed else 0)
            now = utc_now()
            published_at = now if (changed or course['published_at'] is None) else course['published_at']
            c.execute('''UPDATE courses SET status='published', published_version=?, published_arrangement_hash=?,
                published_at=?, updated_at=? WHERE course_id=?''', (version, digest, published_at, now, course_id))
            row = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
        return {**self._course_summary(row, row['teacher_name']), 'sectionCount': len(sections)}

    def unpublish_course(self, course_id, user_id=None):
        with self.db.transaction() as c:
            course = c.execute('SELECT * FROM courses WHERE course_id=?', (course_id,)).fetchone()
            if not course:
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            self._require_owner(c, course_id, user_id, course)
            c.execute("UPDATE courses SET status='draft',updated_at=? WHERE course_id=?", (utc_now(), course_id))
            row = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
        return self._course_summary(row, row['teacher_name'])

    def _section_course_id(self, section_id):
        with self.db.connection() as c:
            row = c.execute('SELECT course_id FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
        if not row:
            raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
        return row['course_id']

    def _section_row(self, section_id):
        with self.db.connection() as c:
            return c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()

    def publish_section_course(self, section_id, user_id):
        course_id = self._section_course_id(section_id)
        self.publish_course(course_id, user_id)
        return self._publish_receipt(self._section_row(section_id))

    def unpublish_section_course(self, section_id, user_id=None):
        course_id = self._section_course_id(section_id)
        self.unpublish_course(course_id, user_id)
        return self._section_summary(self._section_row(section_id))

    # Backward-compatible aliases for the retired section-level publish API.
    def publish(self, section_id, user_id):
        return self.publish_section_course(section_id, user_id)

    def unpublish(self, section_id):
        return self.unpublish_section_course(section_id)


    def student_courses(self):
        return {'items': [c for c in self.list_courses() if c['status'] == 'published']}

    def student_tree(self, course_id):
        tree = self.published_tree(course_id)
        if tree is None:
            raise TeachingError('COURSE_NOT_FOUND', '课程不存在或尚未发布', 404)
        with self.db.connection() as c:
            videos = {r['video_id']: r for r in c.execute("SELECT v.video_id,v.title,v.duration_ms FROM videos v JOIN video_understandings r USING(video_id) WHERE r.review_status='published'")}
        for chapter in tree['chapters']:
            for section in chapter['sections']:
                section['videos'] = [{'videoId': vid, 'title': videos[vid]['title'],
                    'durationMs': videos[vid]['duration_ms'], 'required': vid in section['requiredVideoIds']}
                    for vid in section['videoIds'] if vid in videos]
        return tree

    # -- courses -----------------------------------------------------------

    def list_courses(self, user_id=None):
        with self.db.connection() as c:
            where = 'WHERE c.teacher_id=?' if user_id is not None else ''
            rows = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id
                ''' + where + ' ORDER BY c.created_at, c.course_id',
                (user_id,) if user_id is not None else ()).fetchall()
        return [self._course_summary(row, row['teacher_name']) for row in rows]

    def create_course(self, data, user_id):
        course_id = str(uuid.uuid4())
        now = utc_now()
        category_id = getattr(data, 'category_id', None)
        with self.db.transaction() as c:
            if category_id and not c.execute('SELECT 1 FROM course_categories WHERE category_id=?', (category_id,)).fetchone():
                raise TeachingError('CATEGORY_NOT_FOUND', '课程类别不存在', 404)
            c.execute('''INSERT INTO courses (course_id,category_id,teacher_id,name,status,published_version,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?)''',
                      (course_id, category_id, user_id, data.name.strip(), 'draft', 0, now, now))
            row = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
        return self._course_summary(row, row['teacher_name'])

    def update_course(self, course_id, data, user_id=None):
        with self.db.transaction() as c:
            self._editable(c, course_id, user_id)
            row = c.execute('SELECT * FROM courses WHERE course_id=?', (course_id,)).fetchone()
            if not row:
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            name = data.name.strip() if data.name is not None else row['name']
            c.execute('UPDATE courses SET name=?,updated_at=? WHERE course_id=?', (name, utc_now(), course_id))
            row = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
        return self._course_summary(row, row['teacher_name'])

    def get_course_tree(self, course_id, user_id=None):
        with self.db.connection() as c:
            course = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
            if not course:
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            self._require_owner(c, course_id, user_id, course)
            chapters = c.execute('SELECT * FROM chapters WHERE course_id=? ORDER BY sort_order, chapter_id', (course_id,)).fetchall()
            sections = c.execute("""SELECT s.*,q.title AS quiz_title FROM teaching_sections s
                LEFT JOIN quizzes q USING(section_id) WHERE s.course_id=? ORDER BY chapter_id, s.sort_order, section_id""",
                                 (course_id,)).fetchall()
            resources = c.execute("""SELECT sv.section_id,v.video_id,v.title,v.duration_ms FROM section_videos sv
                JOIN sections s USING(section_id) JOIN videos v USING(video_id) WHERE s.course_id=?""", (course_id,)).fetchall()
            documents = self._course_documents(c, course_id)
        metadata = {}
        for video in resources:
            metadata.setdefault(video['section_id'], {})[video['video_id']] = {
                'title': video['title'], 'durationMs': video['duration_ms']}
        by_chapter = {}
        for section in sections:
            by_chapter.setdefault(section['chapter_id'], []).append(section)
        return {
            'courseId': course['course_id'], 'name': course['name'], 'teacher': course['teacher_name'],
            'teacherId': course['teacher_id'],
            'categoryId': course['category_id'],
            'status': course['status'], 'publishedVersion': course['published_version'],
            'chapters': [{
                'chapterId': chapter['chapter_id'], 'title': chapter['title'], 'sortOrder': chapter['sort_order'],
                'sections': [{**self._section_summary(s), 'quizTitle': s['quiz_title'],
                              'documents': documents.get(s['section_id'], []),
                              'videoDetails': metadata.get(s['section_id'], {})}
                             for s in by_chapter.get(chapter['chapter_id'], [])],
            } for chapter in chapters],
        }

    # -- chapters -------------------------------------------------------------

    def create_chapter(self, course_id, data, user_id=None):
        chapter_id = str(uuid.uuid4())
        now = utc_now()
        with self.db.transaction() as c:
            self._editable(c, course_id, user_id)
            if not c.execute('SELECT 1 FROM courses WHERE course_id=?', (course_id,)).fetchone():
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            if c.execute('SELECT 1 FROM chapters WHERE course_id=? AND sort_order=?', (course_id, data.sort_order)).fetchone():
                raise TeachingError('SORT_ORDER_CONFLICT', '该课程下已存在相同顺序的章', 409)
            c.execute('INSERT INTO chapters (chapter_id,course_id,title,sort_order,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                      (chapter_id, course_id, data.title.strip(), data.sort_order, now, now))
            row = c.execute('SELECT * FROM chapters WHERE chapter_id=?', (chapter_id,)).fetchone()
        return self._chapter_summary(row)

    def update_chapter(self, chapter_id, data, user_id=None):
        with self.db.transaction() as c:
            row = c.execute('SELECT * FROM chapters WHERE chapter_id=?', (chapter_id,)).fetchone()
            if not row:
                raise TeachingError('CHAPTER_NOT_FOUND', '章不存在', 404)
            self._editable(c, row['course_id'], user_id)
            title = data.title.strip() if data.title is not None else row['title']
            sort_order = data.sort_order if data.sort_order is not None else row['sort_order']
            self._swap_order(c, 'chapters', 'chapter_id', 'course_id', row, sort_order)
            c.execute('UPDATE chapters SET title=?,sort_order=?,updated_at=? WHERE chapter_id=?', (title, sort_order, utc_now(), chapter_id))
            row = c.execute('SELECT * FROM chapters WHERE chapter_id=?', (chapter_id,)).fetchone()
        return self._chapter_summary(row)

    # -- sections ----------------------------------------------------------

    def create_section(self, course_id, data, user_id=None):
        section_id = str(uuid.uuid4())
        now = utc_now()
        chapter_id = data.chapter_id
        with self.db.transaction() as c:
            self._editable(c, course_id, user_id)
            chapter = c.execute('SELECT * FROM chapters WHERE chapter_id=? AND course_id=?', (chapter_id, course_id)).fetchone()
            if not chapter:
                raise TeachingError('CHAPTER_NOT_FOUND', '章不存在或不属于该课程', 404)
            if c.execute('SELECT 1 FROM teaching_sections WHERE chapter_id=? AND sort_order=?', (chapter_id, data.sort_order)).fetchone():
                raise TeachingError('SORT_ORDER_CONFLICT', '该章下已存在相同顺序的小节', 409)
            c.execute('''INSERT INTO sections (section_id,course_id,chapter_id,title,sort_order,revision,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?)''',
                      (section_id, course_id, chapter_id, data.title.strip(), data.sort_order, 0, now, now))
            row = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
        return self._section_summary(row)

    def update_section(self, section_id, data, user_id=None):
        with self.db.transaction() as c:
            row = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
            if not row:
                raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
            self._editable(c, row['course_id'], user_id)
            title = data.title.strip() if data.title is not None else row['title']
            sort_order = data.sort_order if data.sort_order is not None else row['sort_order']
            self._swap_order(c, 'sections', 'section_id', 'chapter_id', row, sort_order)
            changed = title != row['title'] or sort_order != row['sort_order']
            revision = row['revision'] + int(changed and row['revision'] > 0)
            c.execute('UPDATE sections SET title=?,sort_order=?,revision=?,updated_at=? WHERE section_id=?',
                      (title, sort_order, revision, utc_now(), section_id))
            row = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
        return self._section_summary(row)

    # -- binding -----------------------------------------------------------

    @staticmethod
    def section_upload_target(c, section_id):
        row = c.execute("""SELECT s.section_id AS sectionId,s.title AS sectionTitle,
            ch.title AS chapterTitle,co.course_id AS courseId,co.name AS courseName,
            co.category_id AS categoryId FROM sections s JOIN chapters ch USING(chapter_id)
            JOIN courses co ON co.course_id=s.course_id WHERE s.section_id=?""", (section_id,)).fetchone()
        if not row:
            raise TeachingError('SECTION_NOT_FOUND', '目标小节不存在', 404)
        return dict(row)

    def check_upload_target(self, section_id, course_id, category_id, user_id):
        with self.db.connection() as c:
            target = self.section_upload_target(c, section_id)
            self._editable(c, target['courseId'], user_id)
            if target['courseId'] != course_id or target['categoryId'] != category_id:
                raise TeachingError('SECTION_CONTEXT_MISMATCH', '目标小节与所选课程或类别不一致', 409)

    def finish_pending_binding(self, video_id):
        with self.db.transaction() as c:
            video = c.execute('SELECT pending_section_id,uploaded_by,category_id FROM videos WHERE video_id=?',
                              (video_id,)).fetchone()
            section_id = video['pending_section_id']
            if section_id is None:
                return None
            target = self.section_upload_target(c, section_id)
            self._editable(c, target['courseId'], video['uploaded_by'])
            if target['categoryId'] != video['category_id']:
                raise TeachingError('RESOURCE_CATEGORY_MISMATCH', '视频与课程类别不一致', 409)
            self._validate_videos(c, [video_id], [video_id], target['courseId'])
            exists = c.execute('SELECT 1 FROM section_videos WHERE section_id=? AND video_id=?',
                               (section_id, video_id)).fetchone()
            if not exists:
                c.execute("""INSERT INTO section_videos (section_id,video_id,sort_order,is_required)
                    SELECT ?,?,coalesce(max(sort_order),0)+1,1 FROM section_videos WHERE section_id=?""",
                          (section_id, video_id, section_id))
                c.execute("""UPDATE sections SET revision=CASE WHEN revision>0 THEN revision+1 ELSE 0 END,
                    updated_at=? WHERE section_id=?""", (utc_now(), section_id))
            c.execute('UPDATE videos SET pending_section_id=NULL WHERE video_id=?', (video_id,))
            return target

    def bind_videos(self, section_id, video_ids, required_video_ids=None, user_id=None):
        with self.db.transaction() as c:
            section = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
            if not section:
                raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
            self._editable(c, section['course_id'], user_id)
            bound_ids = json.loads(section['video_ids_json'])
            previous_required = set(json.loads(section['required_video_ids_json']))
            if required_video_ids is None:
                previously_bound = set(bound_ids)
                required_video_ids = [vid for vid in video_ids if vid not in previously_bound or vid in previous_required]
            required_video_ids = list(dict.fromkeys(required_video_ids))
            self._validate_videos(c, video_ids, required_video_ids, section['course_id'])
            video_ids = list(dict.fromkeys(video_ids))
            revision = section['revision']
            changed = video_ids != bound_ids or set(required_video_ids) != previous_required
            if changed and revision > 0:
                revision += 1
            c.execute('DELETE FROM section_videos WHERE section_id=?', (section_id,))
            c.executemany('INSERT INTO section_videos VALUES (?,?,?,?)',
                          [(section_id,vid,index,int(vid in required_video_ids)) for index,vid in enumerate(video_ids,1)])
            c.execute('UPDATE sections SET revision=?,updated_at=? WHERE section_id=?',
                      (revision, utc_now(), section_id))
            row = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
        return self._section_summary(row)

    def set_required_items(self, section_id, required_video_ids, user_id=None):
        required_video_ids = list(dict.fromkeys(required_video_ids))
        with self.db.transaction() as c:
            section = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
            if not section:
                raise TeachingError('SECTION_NOT_FOUND', '小节不存在', 404)
            self._editable(c, section['course_id'], user_id)
            video_ids = json.loads(section['video_ids_json'])
            missing = [v for v in required_video_ids if v not in video_ids]
            if missing:
                raise TeachingError('REQUIRED_ITEM_NOT_BOUND', '必学视频必须已绑定到本小节', 409)
            revision = section['revision']
            if set(required_video_ids) != set(json.loads(section['required_video_ids_json'])) and revision > 0:
                revision += 1
            c.executemany('UPDATE section_videos SET is_required=? WHERE section_id=? AND video_id=?',
                          [(int(vid in required_video_ids),section_id,vid) for vid in video_ids])
            c.execute('UPDATE sections SET revision=?,updated_at=? WHERE section_id=?',
                      (revision,utc_now(),section_id))
            row = c.execute('SELECT * FROM teaching_sections WHERE section_id=?', (section_id,)).fetchone()
        return self._section_summary(row)

    # -- roster ------------------------------------------------------------

    def set_roster(self, course_id, student_ids, user_id):
        from .membership import require_student, activate, deactivate, touch
        student_ids = list(dict.fromkeys(student_ids))
        with self.db.transaction() as c:
            if not c.execute('SELECT 1 FROM courses WHERE course_id=?', (course_id,)).fetchone():
                raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
            self._require_owner(c, course_id, user_id)
            for student in student_ids:require_student(c,student)
            current=c.execute("SELECT * FROM course_memberships WHERE course_id=? AND status='active'",(course_id,)).fetchall()
            for row in current:
                if row['student_id'] not in student_ids:deactivate(c,course_id,row['student_id'],user_id,'removed',row['revision'])
            for student in student_ids:activate(c,course_id,student,user_id,'teacher')
            touch(c,course_id,user_id,utc_now())
            # The legacy bulk endpoint follows the same approval semantics as direct admission.
            for student in student_ids:
                c.execute("UPDATE course_join_requests SET status='approved',handled_at=?,handled_by=? WHERE course_id=? AND student_id=? AND status='pending'",(utc_now(),user_id,course_id,student))
        return {'courseId': course_id, 'studentCount': len(student_ids), 'studentIds': student_ids}

    def roster(self, course_id):
        with self.db.connection() as c:
            row = c.execute('SELECT student_ids_json FROM course_rosters WHERE course_id=?', (course_id,)).fetchone()
        if not row:
            return None
        return json.loads(row['student_ids_json'])

    def roster_detail(self, course_id, user_id=None):
        with self.db.connection() as c:
            self._require_owner(c, course_id, user_id)
            row = c.execute('SELECT * FROM course_rosters WHERE course_id=?', (course_id,)).fetchone()
        if not row:
            return {'courseId': course_id, 'studentIds': None, 'configured': False}
        return {'courseId': course_id, 'studentIds': json.loads(row['student_ids_json']), 'configured': True,
                'updatedAt': row['updated_at'], 'updatedBy': row['updated_by']}

    # -- knowledge points --------------------------------------------------

    @staticmethod
    def _category(c, category_id):
        row = c.execute("""SELECT category.*, owner.name AS owner_name
            FROM course_categories category LEFT JOIN users owner ON owner.user_id=category.owner_teacher_id
            WHERE category.category_id=?""", (category_id,)).fetchone()
        if not row:
            raise TeachingError('CATEGORY_NOT_FOUND', '课程类别不存在', 404)
        return row

    @staticmethod
    def _category_summary(row, user_id):
        has_set = row['knowledge_set_created_at'] is not None
        return {'categoryId': row['category_id'], 'name': row['name'], 'ownerName': row['owner_name'],
                'canManage': row['owner_teacher_id'] == user_id,
                'knowledgeSetName': row['knowledge_set_name'] if has_set else None}

    @staticmethod
    def _require_category_owner(category, user_id):
        if not user_id or user_id != category['owner_teacher_id']:
            raise TeachingError('CATEGORY_OWNER_REQUIRED', '仅类别负责人可维护知识点集', 403)

    @staticmethod
    def _valid_name(name, label):
        name = normalize('NFC', name.strip())
        if not 1 <= len(name) <= 128:
            raise TeachingError('INVALID_NAME', f'{label}须为 1–128 个字符', 422)
        return name

    def list_categories(self, user_id):
        with self.db.connection() as c:
            rows = c.execute("""SELECT category.*, owner.name AS owner_name
                FROM course_categories category LEFT JOIN users owner ON owner.user_id=category.owner_teacher_id
                ORDER BY category.created_at,category.category_id""").fetchall()
        return [self._category_summary(row, user_id) for row in rows]

    def create_category(self, name, user_id):
        name = self._valid_name(name, '类别名称')
        category_id, now = str(uuid.uuid4()), utc_now()
        with self.db.transaction() as c:
            if c.execute('SELECT 1 FROM course_categories WHERE name=?', (name,)).fetchone():
                raise TeachingError('CATEGORY_NAME_DUPLICATE', '已存在同名课程类别', 409)
            c.execute("""INSERT INTO course_categories
                (category_id,name,knowledge_set_name,owner_teacher_id,created_at) VALUES (?,?,?,?,?)""",
                (category_id, name, name, user_id, now))
            return self._category_summary(self._category(c, category_id), user_id)

    def category_detail(self, category_id, user_id):
        with self.db.connection() as c:
            c.execute('BEGIN')
            category = self._category(c, category_id)
            detail = self._category_summary(category, user_id)
            detail['knowledgeSet'] = None
            if category['knowledge_set_created_at'] is not None:
                rows = c.execute("""SELECT point_id,name,created_at FROM knowledge_points
                    WHERE category_id=? ORDER BY sort_order,point_id""", (category_id,))
                detail['knowledgeSet'] = {
                    'name': category['knowledge_set_name'], 'revision': category['knowledge_revision'],
                    'points': [{'pointId': row['point_id'], 'name': row['name'], 'createdAt': row['created_at']} for row in rows],
                }
        return detail

    def create_knowledge_set(self, category_id, name, user_id):
        name = self._valid_name(name, '知识点集名称')
        with self.db.transaction() as c:
            category = self._category(c, category_id)
            self._require_category_owner(category, user_id)
            if category['knowledge_set_created_at'] is not None:
                raise TeachingError('KNOWLEDGE_SET_EXISTS', '该类别已有知识点集', 409)
            c.execute("""UPDATE course_categories SET knowledge_set_name=?,knowledge_set_created_at=?
                WHERE category_id=?""", (name, utc_now(), category_id))
        return self.category_detail(category_id, user_id)

    def add_category_point(self, category_id, name, user_id):
        name = self._valid_name(name, '知识点名称')
        with self.db.transaction() as c:
            category = self._category(c, category_id)
            self._append_category_point(c, category, name, user_id)
        return self.category_detail(category_id, user_id)

    def _append_category_point(self, c, category, name, user_id):
        self._require_category_owner(category, user_id)
        if category['knowledge_set_created_at'] is None:
            raise TeachingError('KNOWLEDGE_SET_MISSING', '请先创建知识点集', 409)
        return self._insert_point(c, 'category_id', category['category_id'], name, user_id)

    @staticmethod
    def _insert_point(c, column, scope_id, name, creator=None):
        if c.execute(f'SELECT 1 FROM knowledge_points WHERE {column}=? AND name=?', (scope_id, name)).fetchone():
            raise TeachingError('POINT_NAME_DUPLICATE', '该知识点集中已存在同名知识点', 409)
        order = c.execute(f'SELECT COALESCE(MAX(sort_order),0)+1 FROM knowledge_points WHERE {column}=?', (scope_id,)).fetchone()[0]
        point_id, now = str(uuid.uuid4()), utc_now()
        c.execute(f'INSERT INTO knowledge_points (point_id,{column},name,sort_order,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
                  (point_id, scope_id, name, order, creator, now, now))
        return {'pointId': point_id, 'name': name, 'sortOrder': order}

    @staticmethod
    def _point_scope(c, course_id):
        course = c.execute('SELECT category_id,knowledge_revision FROM courses WHERE course_id=?', (course_id,)).fetchone()
        if not course:
            raise TeachingError('COURSE_NOT_FOUND', '课程不存在', 404)
        if course['category_id'] is None:
            # Legacy course-scoped vocabulary: revision counter kept on the course row.
            return 'course_id', course_id, {'knowledge_revision': course['knowledge_revision']}
        category = c.execute('SELECT * FROM course_categories WHERE category_id=?', (course['category_id'],)).fetchone()
        return 'category_id', category['category_id'], category

    def list_points(self, course_id, user_id=None):
        with self.db.connection() as c:
            self._require_owner(c, course_id, user_id)
            column, scope_id, scope = self._point_scope(c, course_id)
            rows = c.execute(f'SELECT * FROM knowledge_points WHERE {column}=? ORDER BY sort_order, point_id', (scope_id,)).fetchall()
        return {'courseId': course_id, 'knowledgeRevision': scope['knowledge_revision'], 'points': [{'pointId': r['point_id'], 'name': r['name'], 'sortOrder': r['sort_order']} for r in rows]}

    def add_point(self, course_id, name, user_id=None):
        name = normalize('NFC', name.strip())
        if not name or len(name) > 128:
            raise TeachingError('INVALID_POINT_NAME', '知识点名称须为 1–128 个字符', 422)
        with self.db.transaction() as c:
            column, scope_id, scope = self._point_scope(c, course_id)
            if column == 'category_id':
                return self._append_category_point(c, scope, name, user_id)
            self._require_owner(c, course_id, user_id)
            point = self._insert_point(c, column, scope_id, name)
            c.execute('UPDATE courses SET knowledge_revision=knowledge_revision+1 WHERE course_id=?', (course_id,))
        return point

    def set_points(self, course_id, points, user_id=None):
        now = utc_now()
        with self.db.transaction() as c:
            self._require_owner(c, course_id, user_id)
            column, _, _ = self._point_scope(c, course_id)
            if column == 'category_id':
                raise TeachingError('CATEGORY_POINTS_APPEND_ONLY', '类别知识点集只允许逐条新增', 409)
            before = [(r['name'], r['sort_order']) for r in c.execute('SELECT name,sort_order FROM knowledge_points WHERE course_id=? ORDER BY sort_order', (course_id,))]
            old = {r['name']: r['point_id'] for r in c.execute('SELECT point_id,name FROM knowledge_points WHERE course_id=?', (course_id,)).fetchall()}
            names, orders, specs = set(), set(), []
            for spec in points:
                name = spec.name.strip()
                if name in names:
                    raise TeachingError('POINT_NAME_DUPLICATE', f'知识点名称重复：{name}', 409)
                if spec.sort_order in orders:
                    raise TeachingError('SORT_ORDER_CONFLICT', f'知识点顺序重复：{spec.sort_order}', 409)
                names.add(name); orders.add(spec.sort_order)
                specs.append((name, spec.sort_order))
            changed = sorted(specs, key=lambda x:x[1]) != before
            if not changed:
                return self.list_points(course_id)
            removed = [pid for name,pid in old.items() if name not in names]
            affected = set()
            for pid in removed:
                affected.update(r[0] for r in c.execute('SELECT video_id FROM video_points WHERE point_id=?', (pid,)))
            if affected:
                self._editable(c, course_id)
            # Vacate all old positions above both old and requested positions.
            offset = max([o for _,o in before] + [o for _,o in specs] + [0]) + 1
            c.execute('UPDATE knowledge_points SET sort_order=sort_order+? WHERE course_id=?', (offset, course_id))
            for name, sort_order in specs:
                if name in old:
                    c.execute('UPDATE knowledge_points SET sort_order=?,updated_at=? WHERE point_id=?', (sort_order, now, old[name]))
                else:
                    c.execute('INSERT INTO knowledge_points (point_id,course_id,name,sort_order,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                              (str(uuid.uuid4()), course_id, name, sort_order, now, now))
            # Detach mapping for removed points, then delete them.
            for name, point_id in old.items():
                if name not in names:
                    c.execute('DELETE FROM video_points WHERE point_id=?', (point_id,))
                    c.execute('DELETE FROM knowledge_points WHERE point_id=?', (point_id,))
            self._bump_mapping_sections(c, course_id, affected)
            c.execute('UPDATE courses SET knowledge_revision=knowledge_revision+1 WHERE course_id=?', (course_id,))
        return self.list_points(course_id)

    def _bump_mapping_sections(self, c, course_id, video_ids):
        if not video_ids:
            return
        sections = c.execute('SELECT section_id,video_ids_json FROM teaching_sections WHERE course_id=? AND revision>0', (course_id,)).fetchall()
        for section in sections:
            if set(json.loads(section['video_ids_json'])) & set(video_ids):
                c.execute('UPDATE sections SET revision=revision+1,updated_at=? WHERE section_id=?', (utc_now(),section['section_id']))

    def video_points(self, video_id, course_id, user_id=None):
        with self.db.connection() as c:
            self._require_owner(c, course_id, user_id)
            column, scope_id, scope = self._point_scope(c, course_id)
            video = c.execute('SELECT category_id FROM videos WHERE video_id=?', (video_id,)).fetchone()
            if not video:
                raise TeachingError('VIDEO_NOT_FOUND', '视频不存在', 404)
            if column == 'category_id' and video['category_id'] != scope_id:
                raise TeachingError('RESOURCE_CATEGORY_MISMATCH', '视频与课程必须属于同一类别', 409)
        return {'videoId': video_id, 'courseId': course_id, 'knowledgeRevision': scope['knowledge_revision'],
                **self._published_video_points(video_id)}

    def points_for_video(self, video_id, course_id=None):
        if course_id is not None:
            return self.video_points(video_id, course_id)['points']
        return self._published_video_points(video_id)['points']

    def _published_video_points(self, video_id):
        with self.db.connection() as c:
            result = c.execute("""SELECT result_id FROM video_understandings
                WHERE video_id=? AND review_status='published'""", (video_id,)).fetchone()
        if result is None:
            return {'points': [], 'reason': '视频暂无 C 端正式发布结果'}
        try:
            payload = PublicationService(self.db).read_published(result['result_id'])
            if 'video_knowledge_point_ids' not in payload:
                return {'points': [], 'reason': '正式发布文件缺少整视频知识点 ID 字段，请核对 C 端发布版本'}
            points = formal_points(payload)
        except UploadError as error:
            return {'points': [], 'reason': error.message}
        return {'points': points, 'reason': None if points else '正式发布结果暂无可用的整视频知识点'}

    # -- gateway (A reads through here) ------------------------------------

    def get_binding(self, course_id, chapter_id, section_id, video_id):
        with self.db.connection() as c:
            row = c.execute('''SELECT s.video_ids_json, w.title AS chapter_title, w.course_id, c.name AS course_name, s.title AS section_title
                FROM teaching_sections s JOIN chapters w USING(chapter_id) JOIN courses c ON c.course_id=w.course_id
                WHERE s.section_id=? AND w.chapter_id=? AND w.course_id=? AND c.status='published' ''',
                (section_id, chapter_id, course_id)).fetchone()
        if not row or video_id not in json.loads(row['video_ids_json']):
            return None
        return {'course_id': course_id, 'chapter_id': chapter_id, 'section_id': section_id, 'video_id': video_id,
                'course_name': row['course_name'], 'chapter_title': row['chapter_title'], 'section_title': row['section_title']}

    def progress_context(self, course_id, connection=None):
        if connection is None:
            with self.db.connection() as c:
                c.execute('BEGIN')
                return self.progress_context(course_id, c)
        c = connection
        course = c.execute('SELECT * FROM courses WHERE course_id=?', (course_id,)).fetchone()
        if not course:
            return {'roster': None, 'required': None, 'courseStatus': 'missing', 'courseVersion': None, 'excludedRequiredCount': 0}
        roster = c.execute('SELECT student_ids_json FROM course_rosters WHERE course_id=?', (course_id,)).fetchone()
        ids = json.loads(roster[0]) if roster else None
        # Ignore stale IDs and non-student accounts in legacy JSON rosters.
        students = {r[0] for r in c.execute("SELECT user_id FROM users WHERE role='student'")}
        ids = sorted(set(ids) & students) if ids is not None else None
        meta = dict(roster=ids, courseStatus=course['status'], courseVersion=course['published_version'], excludedRequiredCount=0)
        if course['status'] != 'published':
            return dict(meta, required=None)
        videos = {r['video_id']: r['title'] for r in c.execute("SELECT v.video_id,v.title FROM videos v JOIN video_understandings r USING(video_id) WHERE r.review_status='published'")}
        items, excluded = {}, set()
        for row in c.execute("SELECT * FROM teaching_sections WHERE course_id=? AND course_status='published' ORDER BY chapter_id,sort_order,section_id", (course_id,)):
            bindings = set(json.loads(row['video_ids_json']))
            for vid in dict.fromkeys(json.loads(row['required_video_ids_json'])):
                key = (row['section_id'], vid)
                if vid not in bindings or vid not in videos:
                    excluded.add(key)
                    continue
                items[key] = dict(kind='video', video_id=vid, section_id=row['section_id'],
                                  chapter_id=row['chapter_id'], title=videos[vid], section_title=row['title'])
        return dict(meta, required=list(items.values()), excludedRequiredCount=len(excluded))

    def required_items(self, course_id):
        with self.db.connection() as c:
            if not c.execute('SELECT 1 FROM courses WHERE course_id=?', (course_id,)).fetchone():
                return None
            rows = c.execute("SELECT section_id,required_video_ids_json FROM teaching_sections WHERE course_id=? AND course_status='published'", (course_id,)).fetchall()
        items = []
        for row in rows:
            for video_id in json.loads(row['required_video_ids_json']):
                items.append({'kind': 'video', 'video_id': video_id, 'section_id': row['section_id']})
        return items

    def published_tree(self, course_id):
        with self.db.connection() as c:
            course = c.execute('''SELECT c.*, t.name AS teacher_name FROM courses c
                LEFT JOIN users t ON t.user_id=c.teacher_id WHERE c.course_id=?''', (course_id,)).fetchone()
            if not course or course['status'] != 'published':
                return None
            chapters = c.execute('SELECT * FROM chapters WHERE course_id=? ORDER BY sort_order, chapter_id', (course_id,)).fetchall()
            sections = c.execute("SELECT * FROM teaching_sections WHERE course_id=? AND course_status='published' ORDER BY chapter_id, sort_order, section_id", (course_id,)).fetchall()
            documents = self._course_documents(c, course_id)
        by_chapter = {}
        for section in sections:
            by_chapter.setdefault(section['chapter_id'], []).append(section)
        return {'courseId': course['course_id'], 'name': course['name'], 'teacher': course['teacher_name'],
                'chapters': [{'chapterId': chapter['chapter_id'], 'title': chapter['title'], 'sections': [
                    {'sectionId': s['section_id'], 'title': s['title'], 'videoIds': json.loads(s['video_ids_json']),
                     'documents': documents.get(s['section_id'], []),
                     'requiredVideoIds': json.loads(s['required_video_ids_json']), 'publishedVersion': s['revision']}
                    for s in by_chapter.get(chapter['chapter_id'], [])]} for chapter in chapters]}

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _course_documents(c, course_id):
        result = {}
        for row in c.execute('''SELECT sd.section_id,sd.document_id,sd.sort_order,d.title,d.original_filename,d.size_bytes
                FROM section_documents sd JOIN sections s USING(section_id) JOIN documents d USING(document_id)
                WHERE s.course_id=? ORDER BY sd.section_id,sd.sort_order,sd.document_id''', (course_id,)):
            result.setdefault(row['section_id'], []).append(dict(documentId=row['document_id'], title=row['title'],
                originalFilename=row['original_filename'],sizeBytes=row['size_bytes'],sortOrder=row['sort_order']))
        return result

    def _validate_videos(self, connection, video_ids, required_video_ids, course_id):
        if len(video_ids) != len(set(video_ids)):
            raise TeachingError('DUPLICATE_RESOURCE_IN_SECTION', '同一小节内不能重复绑定同一视频', 409)
        extra = [v for v in required_video_ids if v not in video_ids]
        if extra:
            raise TeachingError('REQUIRED_ITEM_NOT_BOUND', '必学视频必须已绑定到本小节', 409)
        if not video_ids:
            return
        placeholders = ','.join('?' * len(video_ids))
        found = {r['video_id']: r['category_id'] for r in connection.execute(
            f'SELECT video_id,category_id FROM videos WHERE video_id IN ({placeholders})', video_ids)}
        missing = [v for v in video_ids if v not in found]
        if missing:
            raise TeachingError('RESOURCE_NOT_FOUND', '视频不存在', 404)
        category_id = connection.execute('SELECT category_id FROM courses WHERE course_id=?', (course_id,)).fetchone()[0]
        if category_id and any(value != category_id for value in found.values()):
            raise TeachingError('RESOURCE_CATEGORY_MISMATCH', '视频与课程必须属于同一类别', 409)
        published = {r['video_id'] for r in connection.execute(
            f"SELECT v.video_id FROM videos v JOIN video_understandings r USING(video_id) WHERE r.review_status='published' AND v.video_id IN ({placeholders})", video_ids)}
        unpublished = [v for v in video_ids if v not in published]
        if unpublished:
            raise TeachingError('RESOURCE_NOT_PUBLISHED', '视频尚未正式发布，不能绑定或发布', 409)

    @staticmethod
    def _course_summary(row, teacher_name=None):
        return {'courseId': row['course_id'], 'name': row['name'], 'teacher': teacher_name,
                'teacherId': row['teacher_id'], 'categoryId': row['category_id'],
                'status': row['status'], 'publishedVersion': row['published_version']}

    @staticmethod
    def _chapter_summary(row):
        return {'chapterId': row['chapter_id'], 'courseId': row['course_id'], 'title': row['title'], 'sortOrder': row['sort_order']}

    @staticmethod
    def _section_summary(row):
        status = 'published' if row['course_status'] == 'published' else 'draft'
        return {'sectionId': row['section_id'], 'courseId': row['course_id'], 'chapterId': row['chapter_id'],
                'title': row['title'], 'sortOrder': row['sort_order'],
                'videoIds': json.loads(row['video_ids_json']), 'requiredVideoIds': json.loads(row['required_video_ids_json']),
                'status': status, 'publishedVersion': row['revision']}

    @staticmethod
    def _publish_receipt(row):
        return {'sectionId': row['section_id'], 'publishedVersion': row['revision'],
                'videoCount': len(json.loads(row['video_ids_json'])), 'questionCount': 0, 'warnings': []}
