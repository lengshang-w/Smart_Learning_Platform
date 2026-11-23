"""Read-only directory successors; no fabricated knowledge dependency edges."""


def describe_sequence(c, courses, videos, quizzes, queues):
    result = []
    for course in courses:
        cid = course['courseId']
        sections = [dict(r) for r in c.execute('''SELECT s.section_id AS sectionId,
            s.title, ch.chapter_id AS chapterId, ch.title AS chapterTitle
            FROM sections s JOIN chapters ch USING(chapter_id)
            WHERE s.course_id=? ORDER BY ch.sort_order,ch.chapter_id,s.sort_order,s.section_id''', (cid,))]
        pending = queues.get(cid, [])
        for index, section in enumerate(sections):
            sid = section['sectionId']
            bound = [v for v in videos.values() if v['courseId']==cid and v['sectionId']==sid]
            tests = [q for q in quizzes if q['courseId']==cid and q['sectionId']==sid]
            remaining_tests = [q for q in tests if q['questionCount'] and not q['completed']]
            remaining_videos = [v for v in bound if not v['completed']]
            section.update(order=index+1,
                nextSectionId=sections[index+1]['sectionId'] if index+1<len(sections) else None,
                inPlan=any(i['sectionId']==sid for i in pending),
                state='pending_video' if remaining_videos else 'pending_quiz' if remaining_tests else
                      'completed' if bound or any(q['completed'] for q in tests) else 'empty',
                assessmentConfigured=any(q['questionCount'] or q['completed'] for q in tests),
                points=list({p['id']:p for v in bound for p in v.get('points', [])}.values()))
        result.append(dict(courseId=cid, courseTitle=course['courseTitle'], sections=sections,
                           currentSectionId=pending[0]['sectionId'] if pending else None))
    return dict(mode='course-directory-v1', label='课程顺序后继', courses=result,
                skippedQuizzes=[dict(courseId=q['courseId'], courseTitle=q['courseTitle'],
                    sectionId=q['sectionId'], sectionTitle=q['sectionTitle'], quizId=q['quizId'])
                    for q in quizzes if not q['questionCount'] and not q['completed']])
