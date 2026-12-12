"""Versioned, deterministic behavior scores. Plans must come from a trusted adapter."""
import math
from datetime import datetime, timedelta, timezone

RULE_VERSION = 'learning-portrait-v2.6'
TZ = timezone(timedelta(hours=8))
DAY_MS = 86400000
ACTIVE_DAY_MS = 10 * 60000


class PortraitGateway:
    def get_plan(self, student_id, as_of_ms):
        """Return None until a versioned student-wide plan exists.

        Contract: {scope:'student', revision:str, startsOn:'YYYY-MM-DD', days:[
          {date:'YYYY-MM-DD', targetMinutes:0..1440, revision:str, coverageKnown:bool}
        ]}. startsOn is the first complete observation day. Include rest days (0).
        Each day's target is its historically effective target, not today's setting.
        Partial collection affects confidence, not the observation window or targets.
        """
        return None


def duration_union(ranges, start, end):
    right, total = start, 0
    for a, b in sorted(ranges):
        a, b = max(a, start), min(b, end)
        if b > a:
            total += max(0, b - max(a, right))
            right = max(right, b)
    return total


def behavior_scores(ranges, plan, now):
    today = datetime.fromtimestamp(now / 1000, TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    def blank(days):
        return dict(ready=False, value=None, status='unavailable', reason='尚未接入有版本的学习计划与观察范围',
                    windowDays=days, windowStart=(today - timedelta(days=days)).isoformat(),
                    windowEnd=today.isoformat(), unit='score', planRevision=None, numeratorMs=None)
    results = {'engagement': blank(30), 'stability': blank(14)}
    if plan is None:
        return results
    try:
        if plan['scope'] != 'student' or not isinstance(plan['revision'], str) or not plan['revision'].strip():
            raise ValueError()
        start_day = datetime.strptime(plan['startsOn'], '%Y-%m-%d').replace(tzinfo=TZ)
        daily = {}
        for row in plan['days']:
            date = datetime.strptime(row['date'], '%Y-%m-%d').date().isoformat()
            target = row['targetMinutes']
            if (date in daily or isinstance(target, bool) or not isinstance(target, (int, float)) or
                not math.isfinite(target) or not 0 <= target <= 1440 or
                not isinstance(row['revision'], str) or not row['revision'].strip() or
                not isinstance(row['coverageKnown'], bool)):
                raise ValueError()
            daily[date] = row
    except (KeyError, ValueError, TypeError):
        for item in results.values():
            item['reason'] = '学习计划契约不完整或无效，未生成分数'
        return results
    for key, item in results.items():
        start = max(start_day, today - timedelta(days=item['windowDays']))
        item.update(windowStart=min(start, today).isoformat(), planRevision=plan['revision'])
        dates = [(start + timedelta(days=i)).date().isoformat() for i in range(max(0, (today - start).days))]
        if not dates:
            item.update(status='insufficient', reason='尚无已结束的完整观察日')
            continue
        if any(date not in daily for date in dates):
            item['reason'] = '统计窗口内缺少每日学习计划'
            continue
        # Rest-day activity contributes to total time, but not to regularity.
        incomplete = sum(not daily[date]['coverageKnown'] for date in dates
                         if key == 'engagement' or daily[date]['targetMinutes'] > 0)
        targets = [daily[date]['targetMinutes'] for date in dates]
        item['targetRevisions'] = sorted({daily[date]['revision'] for date in dates})
        observed = [duration_union(ranges, int((start + timedelta(days=i)).timestamp() * 1000),
                                  int((start + timedelta(days=i + 1)).timestamp() * 1000)) for i in range(len(dates))]
        if key == 'engagement':
            target_ms = sum(targets) * 60000
            item.update(numeratorMs=sum(observed), targetMs=target_ms, observationDays=len(dates))
            if target_ms <= 0:
                item['reason'] = '窗口内没有正数计划学习时长'
                continue
            value = min(sum(observed) / target_ms, 1) * 100
        else:
            planned = [(t, d) for t, d in zip(targets, observed) if t > 0]
            active = sum(d >= min(ACTIVE_DAY_MS, t * 60000 * .5) for t, d in planned)
            item.update(activeDays=active, plannedDays=len(planned))
            if len(planned) < 5:
                item.update(status='insufficient', reason='已结束的计划学习日不足 5 天')
                continue
            value = active / len(planned) * 100
        reason = '按历史有效计划及去重视频、测验活动区间计算。'
        if incomplete:
            reason += f'统计期内有 {incomplete} 天采集不完整，按已记录的学习活动计算，分数可能偏低。'
        item.update(value=round(value, 1), ready=True, status='ready',
                    incompleteCoverageDays=incomplete, reason=reason)
    return results
