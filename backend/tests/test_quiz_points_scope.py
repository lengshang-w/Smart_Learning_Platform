import unittest

from backend.app.modules.student.quiz_analytics import points


def row(student, quiz, section, items, answers):
    return dict(attemptId=f'{student}-{quiz}', studentId=student, quizId=quiz, courseId='c',
                chapterId='ch', sectionId=section,
                paper={'items': items}, answers=answers)


def item(qid, max_score, *point_ids):
    return {'questionId': qid, 'stem': f'题目 {qid}', 'maxScore': max_score,
            'knowledgePoints': [{'pointId': p, 'name': p} for p in point_ids]}


class PointsTests(unittest.TestCase):
    def test_multi_point_gets_same_rate_and_counts(self):
        result = points([row('s1', 'q1', 'sec', [item('a', 10, 'p1', 'p2')], [{'question_id': 'a', 'score': 5}])])
        by_point = {p['pointId']: p for p in result}
        self.assertEqual(by_point['p1']['percentage'], 50.0)
        self.assertEqual(by_point['p2']['percentage'], 50.0)
        self.assertEqual(by_point['p1']['studentCount'], 1)
        self.assertEqual(by_point['p1']['answerCount'], 1)
        self.assertTrue(by_point['p1']['weak'])

    def test_threshold_is_strictly_below_sixty(self):
        weak = points([row('s1', 'q1', 'sec', [item('a', 100, 'p1')], [{'question_id': 'a', 'score': 59.99}])])
        ok = points([row('s1', 'q1', 'sec', [item('a', 100, 'p1')], [{'question_id': 'a', 'score': 60}])])
        self.assertTrue(weak[0]['weak'])
        self.assertFalse(ok[0]['weak'])

    def test_equal_weight_per_question_answer(self):
        # 1/2 and 8/10 -> (50% + 80%) / 2 = 65%
        result = points([
            row('s1', 'q1', 'sec', [item('a', 2, 'p1')], [{'question_id': 'a', 'score': 1}]),
            row('s2', 'q1', 'sec', [item('a', 10, 'p1')], [{'question_id': 'a', 'score': 8}]),
        ])
        self.assertEqual(result[0]['percentage'], 65.0)
        self.assertEqual(result[0]['answerCount'], 2)
        self.assertEqual(result[0]['studentCount'], 2)

    def test_scoped_rows_are_aggregated_independently(self):
        all_rows = [
            row('s1', 'q1', 'sec-a', [item('a', 10, 'p1')], [{'question_id': 'a', 'score': 10}]),
            row('s1', 'q2', 'sec-b', [item('b', 10, 'p1')], [{'question_id': 'b', 'score': 0}]),
        ]
        scoped = points([r for r in all_rows if r['sectionId'] == 'sec-b'])
        self.assertEqual(scoped[0]['percentage'], 0.0)
        self.assertTrue(scoped[0]['weak'])
