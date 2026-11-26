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
        self.budget_override.stop()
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

    def test_cold_start_uses_two_hour_floor(self):
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],120)
        self.assertEqual(result['budgetEvidence']['observedDays'],0)
        self.assertEqual(self.budget(student='demo-admin')['budgetMinutes'],120)
        for day,minutes in [(9,1),(10,2),(11,3)]:self.learn(day,minutes)
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],120)
        self.assertEqual(result['budgetEvidence']['sampleDays'],3)
        self.assertEqual(result['budgetEvidence']['averageMinutes'],2)
        self.clock=datetime(2026,11,12,12,tzinfo=TZ)
        plan=self.path.current('demo-student')
        self.assertEqual(plan['budgetMinutes'],120)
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
        self.assertEqual(before['budgetEvidence']['averageMinutes'],1)
        self.assertEqual(before['budgetMinutes'],120)
        self.assertEqual(self.budget(20)['budgetMinutes'],120)
        self.assertEqual(self.budget(20)['budgetEvidence']['averageMinutes'],0)

    def test_personal_target_does_not_change_budget(self):
        for day in [9,10,11]:self.learn(day,2)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('cap','demo-student','2026-11-12',1,'now')")
            c.execute("INSERT INTO student_learning_targets VALUES ('future','demo-student','2026-11-13',10,'now')")
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],120)
        self.assertEqual(result['budgetSource'],'每日120分钟保底')
        self.assertEqual(result['budgetEvidence']['manualTargetMinutes'],1)
        self.assertEqual(self.budget(13)['budgetMinutes'],120)
        with self.db.transaction() as c:
            c.execute("INSERT INTO student_learning_targets VALUES ('high','demo-student','2026-11-12',500,'now')")
        self.assertEqual(self.budget()['budgetMinutes'],120)
        self.assertFalse(self.budget()['budgetEvidence']['cappedByTarget'])

    def test_three_calendar_days_with_explicit_incomplete_coverage(self):
        self.learn(9,3)
        start=int(datetime(2026,11,10,tzinfo=TZ).timestamp()*1000)
        with self.db.transaction() as c:
            c.execute('INSERT INTO learning_collection_intervals VALUES (?,?)',(start,start+2*DAY_MS))
        result=self.budget()
        self.assertEqual(result['budgetMinutes'],120)
        self.assertEqual(result['budgetEvidence']['averageMinutes'],1)
        self.assertEqual(result['budgetEvidence']['sampleDays'],3)
        self.assertEqual(result['budgetEvidence']['partialDays'],1)

    def test_average_above_floor_and_exact_window(self):
        for day, minutes in [(8, 240), (9, 150), (10, 180), (11, 210)]:
            self.learn(day, minutes)
        result = self.budget()
        self.assertEqual(result['budgetMinutes'], 180)
        self.assertEqual(result['budgetEvidence']['averageMinutes'], 180)
        self.assertEqual([d['date'] for d in result['budgetEvidence']['days']],
                         ['2026-11-09', '2026-11-10', '2026-11-11'])
