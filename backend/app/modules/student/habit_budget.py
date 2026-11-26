"""Explainable daily budget from saved, globally deduplicated learning time."""
from datetime import datetime, timedelta
from math import floor
from .portrait_rules import TZ, DAY_MS, duration_union
from .quiz_time import intervals as quiz_intervals


def daily_budget(c, student, day):
    target = c.execute('''SELECT minutes FROM student_learning_targets WHERE student_id=?
        AND effective_date<=? ORDER BY effective_date DESC,rowid DESC LIMIT 1''', (student,day)).fetchone()
    target = target[0] if target else None
    end = datetime.fromisoformat(day).replace(tzinfo=TZ)
    start = end-timedelta(days=3)
    a,b = int(start.timestamp()*1000),int(end.timestamp()*1000)
    ranges = [(r[0],r[1]) for r in c.execute('''SELECT i.start_ms,i.end_ms FROM learning_intervals i
        JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
        WHERE s.student_id=? AND i.end_ms>? AND i.start_ms<?''',(student,a,b))]
    ranges += [(r['start_ms'], r['end_ms']) for r in quiz_intervals(c, student)]
    coverage = [(r[0],r[1]) for r in c.execute('SELECT start_ms,end_ms FROM learning_collection_intervals WHERE end_ms>? AND start_ms<?',(a,b))]
    days=[]
    for i in range(3):
        date=(start+timedelta(days=i)).date().isoformat()
        left=a+i*DAY_MS
        ms=duration_union(ranges,left,left+DAY_MS)
        complete=duration_union(coverage,left,left+DAY_MS)==DAY_MS
        days.append(dict(date=date,effectiveMs=ms,coverageKnown=complete,included=True))
    # Always divide saved time by three calendar days. Missing collection is explicit.
    average=sum(d['effectiveMs'] for d in days)/60000/3
    ready=all(d['coverageKnown'] for d in days)
    minutes=max(120,floor(average+.5))
    source='前三日平均有效时长' if average>120 else '每日120分钟保底'
    evidence=dict(ruleVersion='habit-budget-v5',windowStart=start.date().isoformat(),windowEnd=(end-timedelta(days=1)).date().isoformat(),
        timeSources=['video', 'quiz_activity'], sampleDays=3,minimumSampleDays=3,averageMinutes=round(average,2),
        ready=ready,manualTargetMinutes=target,cappedByTarget=False,days=days,
        floorMinutes=120,observedDays=sum(d['effectiveMs']>0 for d in days),
        partialDays=sum(not d['coverageKnown'] for d in days))
    return dict(budgetMinutes=minutes,budgetSource=source,budgetEvidence=evidence)
