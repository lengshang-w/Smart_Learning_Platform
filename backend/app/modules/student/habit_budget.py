"""Explainable daily budget from saved, globally deduplicated learning time."""
from datetime import datetime, timedelta
from math import floor
from .portrait_rules import TZ, DAY_MS, duration_union


def daily_budget(c, student, day):
    target = c.execute('''SELECT minutes FROM student_learning_targets WHERE student_id=?
        AND effective_date<=? ORDER BY effective_date DESC,rowid DESC LIMIT 1''', (student,day)).fetchone()
    target = target[0] if target else None
    end = datetime.fromisoformat(day).replace(tzinfo=TZ)
    start = end-timedelta(days=7)
    a,b = int(start.timestamp()*1000),int(end.timestamp()*1000)
    ranges = [(r[0],r[1]) for r in c.execute('''SELECT i.start_ms,i.end_ms FROM learning_intervals i
        JOIN learning_events e USING(event_id) JOIN learning_sessions s USING(session_id)
        WHERE s.student_id=? AND i.end_ms>? AND i.start_ms<?''',(student,a,b))]
    first = c.execute('SELECT min(opened_at) FROM learning_sessions WHERE student_id=?',(student,)).fetchone()[0]
    first_day = datetime.fromisoformat(first.replace('Z','+00:00')).astimezone(TZ).date().isoformat() if first else None
    coverage = [(r[0],r[1]) for r in c.execute('SELECT start_ms,end_ms FROM learning_collection_intervals WHERE end_ms>? AND start_ms<?',(a,b))]
    days=[]
    for i in range(7):
        date=(start+timedelta(days=i)).date().isoformat()
        left=a+i*DAY_MS
        ms=duration_union(ranges,left,left+DAY_MS)
        complete=duration_union(coverage,left,left+DAY_MS)==DAY_MS
        # No historical monitoring => unknown, not an invented zero-learning day.
        included=ms>0 or bool(complete and first_day and date>first_day)
        days.append(dict(date=date,effectiveMs=ms,coverageKnown=complete,included=included))
    used=[d for d in days if d['included']]
    average=sum(d['effectiveMs'] for d in used)/60000/len(used) if used else None
    ready=len(used)>=3
    minutes=max(1,floor(average+.5)) if ready else target if target is not None else 30
    capped=bool(ready and target is not None and minutes>target)
    if ready and target is not None: minutes=min(minutes,target)
    source=('近期学习习惯'+('（个人目标上限）' if capped else '')) if ready else ('个人每日目标（习惯样本不足）' if target is not None else '默认建议（习惯样本不足）')
    evidence=dict(ruleVersion='habit-budget-v1',windowStart=start.date().isoformat(),windowEnd=(end-timedelta(days=1)).date().isoformat(),
        sampleDays=len(used),minimumSampleDays=3,averageMinutes=round(average,2) if average is not None else None,
        ready=ready,manualTargetMinutes=target,cappedByTarget=capped,days=days,
        partialDays=sum(not d['coverageKnown'] for d in used))
    return dict(budgetMinutes=minutes,budgetSource=source,budgetEvidence=evidence)
