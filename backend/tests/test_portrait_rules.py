import copy
import unittest
from datetime import datetime, timedelta
from backend.app.modules.student.portrait_rules import behavior_scores, DAY_MS, TZ


class PortraitRuleTests(unittest.TestCase):
    def setUp(self):
        self.today = datetime(2026, 11, 9, tzinfo=TZ)
        self.now = int((self.today + timedelta(hours=12)).timestamp() * 1000)
        self.start = self.today - timedelta(days=7)
        self.plan = dict(scope='student', revision='plan-1', startsOn=self.start.date().isoformat(), days=[
            dict(date=(self.start + timedelta(days=i)).date().isoformat(), targetMinutes=30,
                 revision='target-1', coverageKnown=True) for i in range(7)])

    def ranges(self, minutes):
        return [(int((self.start + timedelta(days=i)).timestamp() * 1000),
                 int((self.start + timedelta(days=i)).timestamp() * 1000) + m * 60000)
                for i, m in enumerate(minutes)]

    def test_total_and_distribution_are_different(self):
        concentrated = behavior_scores(self.ranges([210]), self.plan, self.now)
        regular = behavior_scores(self.ranges([30] * 7), self.plan, self.now)
        self.assertEqual(concentrated['engagement']['value'], 100)
        self.assertEqual(regular['engagement']['value'], 100)
        self.assertEqual(concentrated['stability']['value'], 14.3)
        self.assertEqual(regular['stability']['value'], 100)

    def test_zero_is_distinct_from_missing_plan(self):
        self.assertEqual(behavior_scores([], self.plan, self.now)['engagement']['value'], 0)
        self.assertIsNone(behavior_scores([], None, self.now)['engagement']['value'])
        self.plan['days'][2]['coverageKnown'] = False
        values = behavior_scores([], self.plan, self.now)
        for item in values.values():
            self.assertEqual(item['value'], 0)
            self.assertEqual(item['incompleteCoverageDays'], 1)
            self.assertIn('分数可能偏低', item['reason'])

    def test_partial_coverage_keeps_recorded_activity_and_full_denominators(self):
        self.plan['days'][0]['coverageKnown'] = False
        self.plan['days'][1]['coverageKnown'] = False
        values = behavior_scores(self.ranges([30, 0, 15]), self.plan, self.now)
        self.assertEqual(values['engagement']['value'], 21.4)
        self.assertEqual(values['stability']['value'], 28.6)
        for item in values.values():
            self.assertTrue(item['ready'])
            self.assertEqual(item['incompleteCoverageDays'], 2)

    def test_coverage_warning_is_scoped_to_each_window(self):
        self.start = self.today - timedelta(days=15)
        self.plan['startsOn'] = self.start.date().isoformat()
        self.plan['days'] = [
            dict(date=(self.start + timedelta(days=i)).date().isoformat(), targetMinutes=30,
                 revision='target-1', coverageKnown=i > 0) for i in range(15)]
        values = behavior_scores(self.ranges([30] * 15), self.plan, self.now)
        self.assertEqual(values['engagement']['incompleteCoverageDays'], 1)
        self.assertEqual(values['stability']['incompleteCoverageDays'], 0)
        self.assertNotIn('偏低', values['stability']['reason'])

    def test_rest_days_and_short_daily_goals(self):
        self.plan['days'][0]['targetMinutes'] = 0
        self.plan['days'][1]['targetMinutes'] = 4
        scores = behavior_scores(self.ranges([100, 2, 10, 9.99, 0, 0, 0]), self.plan, self.now)
        self.assertEqual(scores['stability']['plannedDays'], 6)
        self.assertEqual(scores['stability']['activeDays'], 2)
        self.assertEqual(scores['stability']['value'], 33.3)
        self.assertEqual(scores['engagement']['targetMs'], 154 * 60000)
        self.plan['days'][0]['coverageKnown'] = False
        values = behavior_scores(self.ranges([100, 2, 10, 9.99, 0, 0, 0]), self.plan, self.now)
        self.assertEqual(values['stability']['value'], 33.3)  # rest day is outside regularity's denominator
        self.assertEqual(values['engagement']['value'], scores['engagement']['value'])
        self.assertEqual(values['engagement']['incompleteCoverageDays'], 1)
        self.assertEqual(values['stability']['incompleteCoverageDays'], 0)

    def test_parallel_ranges_and_today_not_counted(self):
        ranges = self.ranges([30])
        a = int(self.today.timestamp() * 1000)
        values = behavior_scores(ranges + ranges + [(a, a + 600000)], self.plan, self.now)
        self.assertEqual(values['engagement']['numeratorMs'], 30 * 60000)

    def test_midnight_split(self):
        boundary = int((self.start + timedelta(days=1)).timestamp() * 1000)
        values = behavior_scores([(boundary - 600000, boundary + 600000)], self.plan, self.now)
        self.assertEqual(values['stability']['activeDays'], 2)

    def test_insufficient_days_zero_denominator_and_invalid_plan(self):
        short = copy.deepcopy(self.plan); short['startsOn'] = '2026-11-06'
        self.assertIsNone(behavior_scores([], short, self.now)['stability']['value'])
        for row in self.plan['days']: row['targetMinutes'] = 0
        self.assertIsNone(behavior_scores([], self.plan, self.now)['engagement']['value'])
        self.plan['days'][0]['targetMinutes'] = float('nan')
        self.assertIsNone(behavior_scores([], self.plan, self.now)['engagement']['value'])

    def test_daily_historical_targets_and_plan_gap(self):
        self.plan['days'][0]['targetMinutes'] = 60
        values = behavior_scores(self.ranges([30] * 7), self.plan, self.now)
        self.assertEqual(values['engagement']['value'], 87.5)
        self.plan['days'].pop()
        self.assertIsNone(behavior_scores([], self.plan, self.now)['engagement']['value'])
        self.assertIsNone(behavior_scores([], self.plan, self.now)['stability']['value'])
