"""Read-only score evidence for learning paths; no inferred question attribution."""
from collections import defaultdict
import json


class AssessmentGateway:
    def __init__(self, db, threshold=60):
        if not 0<threshold<=100:
            raise ValueError('threshold must be in (0,100]')
        self.db,self.threshold=db,threshold

    @staticmethod
    def formal(c, student, courses):
        """Use frozen per-question scores; never join today's mutable quiz items."""
        latest, counts = {}, defaultdict(int)
        allowed = {course['course_id'] for course in courses}
        for row in c.execute('''SELECT * FROM quiz_attempts WHERE student_id=?
                ORDER BY started_at,rowid''', (student,)):
            counts[row['quiz_id']] += 1
            if row['status'] != 'submitted' or row['validity'] != 'valid':
                continue
            paper = json.loads(row['paper_snapshot_json'])
            if paper['courseId'] not in allowed:
                continue
            key = (paper['courseId'], row['quiz_id'])
            order = (row['submitted_at'], row['submission_order'])
            if key not in latest or order > latest[key][0]:
                latest[key] = (order, dict(row), paper, counts[row['quiz_id']])
        reports = defaultdict(list)
        for (cid, _), (_, row, paper, number) in latest.items():
            answers = {a['question_id']: a for a in json.loads(row['answers_json'])}
            section_title = paper.get('sectionTitle')
            if not section_title:
                section = c.execute('SELECT title FROM sections WHERE course_id=? AND section_id=?',
                                    (cid, paper['sectionId'])).fetchone()
                section_title = section['title'] if section else paper['sectionId']
            parts, unmapped = [], 0
            for item in paper['items']:
                if not item['knowledgePoints']:
                    unmapped += 1
                # Each tagged question contributes one ratio to each linked point.
                for point in {p['pointId']: p for p in item['knowledgePoints']}.values():
                    parts.append(dict(point_id=point['pointId'], name=point['name'],
                        score=answers[item['questionId']]['score'], max_score=item['maxScore'],
                        questionId=item['questionId'], questionTitle=item['stem'],
                        sectionId=paper['sectionId'], sectionTitle=section_title))
            reports[cid].append(dict(result_id=row['attempt_id'], attemptId=row['attempt_id'],
                quizId=row['quiz_id'], title=paper['title'], attempt=number, source='official',
                score=row['total_score'], max_score=row['total_max_score'],
                submitted_at=row['submitted_at'], parts=parts, unmapped=unmapped))
        return reports

    def read(self, student):
        with self.db.connection() as c:
            c.execute('BEGIN')
            courses=[dict(r) for r in c.execute("""SELECT co.course_id,co.name,co.category_id
                FROM courses co JOIN course_memberships m USING(course_id)
                WHERE m.student_id=? AND m.status='active' AND co.status='published'
                ORDER BY co.course_id""",(student,))]
            rows=[dict(r) for r in c.execute("""SELECT a.* FROM student_assessment_results a
                JOIN course_memberships m ON m.course_id=a.course_id AND m.student_id=a.student_id
                JOIN courses co ON co.course_id=a.course_id
                WHERE a.student_id=? AND a.status='final' AND m.status='active' AND co.status='published'
                ORDER BY a.submitted_at,a.attempt,a.result_id""",(student,))]
            details=defaultdict(list)
            for r in c.execute("""SELECT p.*,k.name,k.category_id,k.course_id FROM student_assessment_point_scores p
                JOIN knowledge_points k USING(point_id)
                JOIN student_assessment_results a USING(result_id)
                WHERE a.student_id=? AND a.status='final'""",(student,)):
                details[r['result_id']].append(dict(r))
            formal = self.formal(c, student, courses)
        # Official results supersede demonstration attempts of the same quiz.
        latest={}
        for row in rows:
            key=(row['course_id'],row['quiz_key'])
            old=latest.get(key)
            if old is None or (row['source']=='official',row['attempt'],row['submitted_at'],row['result_id']) > (old['source']=='official',old['attempt'],old['submitted_at'],old['result_id']):
                latest[key]=row
        reports=[]
        for course in courses:
            # Once real submissions exist, legacy/demo records cannot invent additional weaknesses.
            real = formal.get(course['course_id'], [])
            selected=real or [r for (cid,_),r in latest.items() if cid==course['course_id']]
            grouped=defaultdict(list)
            unmapped=[]
            for row in selected:
                parts=row['parts'] if real else details[row['result_id']]
                if not parts or row.get('unmapped'): unmapped.append(row['title'])
                for point in parts:
                    if not real and not (point['course_id']==course['course_id'] or (point['category_id'] is not None and point['category_id']==course['category_id'])):
                        continue
                    grouped[point['point_id']].append((row,point))
            points=[]
            for pid,entries in grouped.items():
                # Never dilute a real score with demo evidence, even across quizzes.
                official=[entry for entry in entries if entry[0]['source']=='official']
                used=official or entries
                score=sum(point['score'] for _,point in used)
                maximum=sum(point['max_score'] for _,point in used)
                ratio=100*sum(pt['score']/pt['max_score'] for _,pt in used)/len(used) if real else 100*score/maximum
                points.append(dict(pointId=pid,name=used[0][1]['name'],score=score,maxScore=maximum,
                    percentage=round(ratio,2),status='failed' if ratio<self.threshold else 'passed',
                    source='official' if official else 'demo',
                    aggregation='question_mean' if real else 'legacy_total',
                    questionCount=len(used) if real else None,
                    quizCount=len({r['result_id'] for r,_ in used}),
                    evidence=[dict(resultId=r['result_id'],quizTitle=r['title'],attempt=r['attempt'],
                        attemptId=r.get('attemptId'), questionId=pt.get('questionId'),
                        questionTitle=pt.get('questionTitle'),sectionId=pt.get('sectionId'),sectionTitle=pt.get('sectionTitle'),
                        score=pt['score'],maxScore=pt['max_score'],source=r['source'],submittedAt=r['submitted_at']) for r,pt in used]))
            points.sort(key=lambda p:(p['percentage'],p['pointId']))
            reports.append(dict(courseId=course['course_id'],courseTitle=course['name'],threshold=self.threshold,
                points=points,unmappedQuizzes=unmapped,
                tests=[dict(resultId=r['result_id'],title=r['title'],attempt=r['attempt'],
                    attemptId=r.get('attemptId'),unmappedQuestionCount=r.get('unmapped'),
                    score=r['score'],maxScore=r['max_score'],source=r['source'],submittedAt=r['submitted_at']) for r in selected]))
        return dict(assessments=None,courseAssessments={r['courseId']:{p['pointId']:p['status'] for p in r['points']} for r in reports},
                    successors=None,revision=None,assessmentSummary=reports)
