import unittest
from datetime import datetime,timedelta
import test_path_execution as fixture
from backend.app.modules.student.portrait_rules import TZ,DAY_MS
from backend.app.modules.student.habit_budget import daily_budget


class HabitBudgetTests(unittest.TestCase):
    start=fixture.PathExecutionTests.start
    record=fixture.PathExecutionTests.record

    def setUp(self):
        fixture.PathExecutionTests.setUp(self)
        with self.db.transaction() as c:
            c.execute('DELETE FROM student_learning_targets')

    def learn(self,day,minutes=1,key='learn'):
        self.clock=datetime(2026,11,day,12,tzinfo=TZ)
        session=self.start(key+str(day))
        for i in range(minutes):
            self.clock+=timedelta(minutes=1)
            self.record(session,key+str(day)+'-'+str(i),offset=(i+1)*60000,position=60000,sequence=i+1,seconds=60)

    def budget(self,day=12,student='demo-student'):
        with self.db.connection() as c:
            return daily_budget(c,student,f'2026-11-{day:02d}')

    def test_actual_time_average_and_cold_start(self):
        self.assertEqual(self.budget()['budgetMinutes'],30)
        for day,minutes in [(9,1),(10,2),(11,3)]:self.learn(day,minutes)
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],2)
        self.assertEqual(result['budgetEvidence']['sampleDays'],3)
        self.assertEqual(result['budgetEvidence']['averageMinutes'],2)
        self.assertEqual(self.budget(student='demo-admin')['budgetMinutes'],30)
        self.clock=datetime(2026,11,12,12,tzinfo=TZ)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['budgetMinutes'],2)
        with self.db.connection() as c:
            import json
            stored=json.loads(c.execute('SELECT content_json FROM student_learning_paths').fetchone()[0])
        self.assertEqual(stored['budgetEvidence'],result['budgetEvidence'])

    def test_duplicate_windows_today_excluded_and_rolling_window(self):
        for day in [9,10,11]:
            self.learn(day,key='a')
            self.learn(day,key='b')  # Same time from a second session must not double count.
        before=self.budget()
        self.learn(12,3)
        self.assertEqual(self.budget(),before)
        self.assertEqual(before['budgetMinutes'],1)
        self.assertEqual(self.budget(20)['budgetMinutes'],30)

    def test_personal_target_caps_habit_and_future_target_not_used(self):
        for day in [9,10,11]:self.learn(day,2)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('cap','demo-student','2026-11-12',1,'now')")
            c.execute("INSERT INTO student_learning_targets VALUES ('future','demo-student','2026-11-13',10,'now')")
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],1)
        self.assertTrue(result['budgetEvidence']['cappedByTarget'])
        self.assertEqual(self.budget(13)['budgetMinutes'],2)

    def test_known_zero_days_count_unknown_days_do_not(self):
        self.learn(9,3)
        start=int(datetime(2026,11,10,tzinfo=TZ).timestamp()*1000)
        with self.db.transaction() as c:
            c.execute('INSERT INTO learning_collection_intervals VALUES (?,?)',(start,start+2*DAY_MS))
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],1)
        self.assertEqual(result['budgetEvidence']['sampleDays'],3)
        self.assertEqual(result['budgetEvidence']['partialDays'],1)
