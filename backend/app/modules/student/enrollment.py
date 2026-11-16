import json
import uuid
from fastapi import HTTPException
from ...core.database import utc_now
from ..teaching.membership import activate, deactivate, require_active


class EnrollmentService:
    def __init__(self, db, teaching):
        self.db, self.teaching = db, teaching

    def require_member(self, student, course):
        with self.db.connection() as c:require_active(c,course,student)

    def catalog(self, student):
        with self.db.connection() as c:
            requests = {r['course_id']: dict(r) for r in c.execute(
                'SELECT * FROM course_join_requests WHERE student_id=? ORDER BY rowid', (student,))}
            members={r['course_id']:dict(r) for r in c.execute('SELECT * FROM course_memberships WHERE student_id=?',(student,))}
        items = []
        for course in self.teaching.list_courses():
            member=members.get(course['courseId'])
            joined = member and member['status']=='active'
            if course['status'] != 'published' and not member and course['courseId'] not in requests:
                continue
            request = requests.get(course['courseId'])
            items.append({**course, 'membership': 'joined' if joined else 'none',
                          'memberStatus':member['status'] if member else None,
                          'membershipRevision':member['revision'] if member else None,
                          'requestId':request['request_id'] if request else None,
                          'requestStatus': request['status'] if request else None})
        return {'items': items}

    def apply(self, student, course):
        with self.db.transaction() as c:
            row = c.execute('SELECT status FROM courses WHERE course_id=?', (course,)).fetchone()
            if not row or row['status'] != 'published':
                raise HTTPException(404, '课程未发布，暂不能申请')
            if c.execute("SELECT 1 FROM course_memberships WHERE course_id=? AND student_id=? AND status='active'",(course,student)).fetchone():
                return {'status': 'joined'}
            old = c.execute("SELECT request_id FROM course_join_requests WHERE course_id=? AND student_id=? AND status='pending'", (course,student)).fetchone()
            if old:
                return {'requestId': old[0], 'status': 'pending'}
            rid = str(uuid.uuid4())
            c.execute('INSERT INTO course_join_requests VALUES (?,?,?,?,?,?,?)', (rid,course,student,'pending',utc_now(),None,None))
        return {'requestId': rid, 'status': 'pending'}

    def requests(self, course, teacher):
        with self.db.connection() as c:
            self.teaching._require_owner(c, course, teacher)
            return {'items': [dict(r) for r in c.execute('''SELECT r.request_id AS requestId,r.student_id AS studentId,
                r.status,r.requested_at AS createdAt,u.name,u.username FROM course_join_requests r
                JOIN users u ON u.user_id=r.student_id WHERE course_id=? ORDER BY r.rowid DESC''', (course,))]}

    def review(self, course, rid, decision, teacher):
        with self.db.transaction() as c:
            self.teaching._require_owner(c, course, teacher)
            row = c.execute('SELECT * FROM course_join_requests WHERE request_id=? AND course_id=?', (rid,course)).fetchone()
            if not row:
                raise HTTPException(404, '申请不存在')
            if row['status'] != 'pending':
                if row['status'] == decision:
                    return {'status': decision}
                raise HTTPException(409, '申请已经处理，请刷新')
            if decision == 'approved':
                published = c.execute('SELECT status FROM courses WHERE course_id=?',(course,)).fetchone()
                if published['status'] != 'published':
                    raise HTTPException(409, '请先发布课程再批准加入')
                activate(c,course,row['student_id'],teacher,'application')
            c.execute('UPDATE course_join_requests SET status=?,handled_at=?,handled_by=? WHERE request_id=?',
                      (decision,utc_now(),teacher,rid))
        return {'status': decision}

    def cancel(self, student, course, rid):
        with self.db.transaction() as c:
            row=c.execute('SELECT status FROM course_join_requests WHERE request_id=? AND course_id=? AND student_id=?',(rid,course,student)).fetchone()
            if not row:raise HTTPException(404,'申请不存在')
            if row['status']=='cancelled':return {'status':'cancelled'}
            if row['status']!='pending':raise HTTPException(409,'申请已处理，不能撤回；已加入课程可选择退出')
            c.execute("UPDATE course_join_requests SET status='cancelled',handled_at=?,handled_by=? WHERE request_id=?",(utc_now(),student,rid))
        return {'status':'cancelled'}

    def leave(self, student, course, revision):
        with self.db.transaction() as c:return deactivate(c,course,student,student,'left',revision)

    def members(self, course, teacher):
        with self.db.connection() as c:
            self.teaching._require_owner(c, course, teacher)
            return {'items':[dict(r) for r in c.execute('''SELECT m.student_id AS studentId,u.name,u.username,m.status,m.revision,
                m.join_source AS joinSource,m.joined_at AS joinedAt,m.left_at AS leftAt,u.status AS accountStatus
                FROM course_memberships m JOIN users u ON u.user_id=m.student_id WHERE course_id=? ORDER BY m.status,m.student_id''',(course,))]}

    def add(self, course, student, teacher, revision=None):
        with self.db.transaction() as c:
            self.teaching._require_owner(c, course, teacher)
            old=c.execute('SELECT status,revision FROM course_memberships WHERE course_id=? AND student_id=?',(course,student)).fetchone()
            if old and old['status']!='active' and old['revision']!=revision:
                raise HTTPException(409,'该学生已退出或被移除，请刷新成员列表后点击重新添加')
            result=activate(c,course,student,teacher,'teacher')
            # Resolve a real pending request, but never fabricate one for direct admission.
            c.execute("UPDATE course_join_requests SET status='approved',handled_at=?,handled_by=? WHERE course_id=? AND student_id=? AND status='pending'",(utc_now(),teacher,course,student))
            return result

    def remove(self, course, student, teacher, revision):
        with self.db.transaction() as c:
            self.teaching._require_owner(c, course, teacher)
            return deactivate(c, course, student, teacher, 'removed', revision)
