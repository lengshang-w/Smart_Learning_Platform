"""Budgeted forecast through the latest goal deadline, in Beijing time."""
from collections import deque
from datetime import date, datetime, time, timedelta
import json
from math import ceil

from .portrait_rules import TZ

MINUTES_EPSILON = 0.00001
LOSSES_PER_BONUS = 5


def day_end(day):
    return datetime.combine(date.fromisoformat(day), time(23, 59, 59), TZ)


def teacher_deadline(item):
    value = item.get('dueAt')
    return datetime.fromisoformat(value.replace('Z', '+00:00')) if value else None


def deadline_at(item, day):
    end = day_end(day)
    due = teacher_deadline(item)
    if item.get('goalDueDate'):
        end = min(end, day_end(item['goalDueDate']))
    return min(end, due).astimezone(TZ).isoformat() if due else end.isoformat()


def is_overdue(item, at):
    due = teacher_deadline(item)
    if due is None and item.get('goalDueDate'):
        due = day_end(item['goalDueDate'])
    return due is not None and due <= at


def rank(item, at):
    due = teacher_deadline(item)
    priority = item['priority']
    if due:
        if due <= at:
            return -3, item['dueAt'], 100
        elif due <= at + timedelta(hours=48):
            return -2, item['dueAt'], 100
        else:
            priority = 1
    if item.get('quizId'):
        return -1, '', 100
    tier = priority if priority <= 0 else (1 if item.get('weeklyGoal') else priority + 1)
    weakness = min((p['percentage'] for p in item.get('assessmentEvidence', [])), default=100)
    return tier, item.get('dueAt') or '', weakness


def available_minutes(item, day, start, allocated, remaining):
    """Give a not-yet-overdue teacher task only the time still before its deadline."""
    due = teacher_deadline(item)
    if due and due > start:
        remaining = min(remaining, (due - start).total_seconds() / 60 - allocated)
    return max(0, min(remaining, (day_end(day) - start).total_seconds() / 60 - allocated))


def work_entry(item, execution, available=True):
    if item.get('videoId'):
        duration = item['durationMs']
        position = min(execution.positions.get(item['videoId'], 0), duration)
        position = position if position < duration else 0
        left = (duration - position) / 60000
    else:
        position = None
        left = item['durationMinutes']
    return {'item': item, 'left': left, 'position': position, 'available': available}


def video_key(item):
    # The daily taskKey changes at midnight. The same video in two sections competes separately.
    return json.dumps([item['courseId'], item.get('sectionId'), item['videoId']], ensure_ascii=False)


def plan_day(start, budget, saved, independent, queues, assigned, today_slot, handled):
    day = start.date().isoformat()
    first = {queue[0]['item'].get('taskKey') for queue in queues.values() if queue}
    skipped = set(handled)
    items = list(saved)
    remaining = max(0, budget - sum(item['plannedMinutes'] for item in saved))
    allocated = 0
    while remaining > MINUTES_EPSILON:
        options = independent + [queue[0] for queue in queues.values() if queue]
        eligible = [entry for entry in options
                    if entry['available'] and entry['item']['taskKey'] not in skipped]
        if not eligible:
            break

        def order(entry):
            item = entry['item']
            course = item['courseId']
            slack = 0
            if item.get('goalDueDate'):
                goal_left = sum(work['left'] for queue in queues.values() for work in queue
                    if work['item'].get('goalId') == item.get('goalId')
                    and work['item']['courseId'] == course)
                days_left = (date.fromisoformat(item['goalDueDate']) - start.date()).days + 1
                slack = days_left * budget - goal_left
            tier, due, weakness = rank(item, start)
            bonus = entry.get('losses', 0) // LOSSES_PER_BONUS
            # Protected tasks keep their own band even when video credit grows unbounded.
            return (tier >= 0, tier - bonus if tier >= 0 else tier, due, weakness,
                    item.get('goalDueDate') or '9999-12-31',
                    round(assigned.get(course, 0), 6) if item.get('courseSequence', item.get('weeklyGoal')) else 0,
                    slack,
                    course if item.get('courseSequence', item.get('weeklyGoal')) else '')

        entry = min(eligible, key=order)
        item = entry['item']
        key = item['taskKey']
        goal = item.get('courseSequence', item.get('weeklyGoal'))
        preview = today_slot is not None and goal and key not in first
        room = available_minutes(item, day, start, allocated, remaining)
        if today_slot is not None and not preview:
            slot = today_slot(item, room, entry['left'])
        else:
            minutes = min(entry['left'], room)
            if minutes <= MINUTES_EPSILON or (item.get('quizId') and minutes < entry['left']):
                slot = None
            else:
                position = entry['position']
                stop = min(item['durationMs'], position + round(minutes * 60000)) if position is not None else None
                slot = dict(scheduleDay=day, plannedMinutes=minutes, plannedStartMs=position, plannedEndMs=stop)
        skipped.add(key)
        if slot is None:
            continue

        minutes = slot['plannedMinutes']
        stop = slot['plannedEndMs']
        credit = {}
        waiters = []
        for contender in eligible:
            if not contender['item'].get('videoId'):
                continue
            losses = contender.get('losses', 0)
            if contender is entry:
                credit = {'competitionLosses': losses, 'competitionBonus': losses // LOSSES_PER_BONUS}
                contender['losses'] = 0
            else:
                contender['losses'] = losses + 1
                if today_slot is not None:
                    waiters.append(video_key(contender['item']))
        if waiters:
            credit['competitionWaiters'] = waiters
        items.append({**item, **slot, **credit, 'deadlineAt': deadline_at(item, day),
                      'overdue': is_overdue(item, start), 'checked': False, 'previewOnly': bool(preview)})
        if stop is None:
            entry['left'] -= minutes
        else:
            entry['position'] = stop
            entry['left'] = (item['durationMs'] - stop) / 60000
        if goal:
            course = item['courseId']
            assigned[course] = assigned.get(course, 0) + minutes
            if entry['left'] <= MINUTES_EPSILON:
                queues[course].popleft()
        elif entry['left'] <= MINUTES_EPSILON:
            independent.remove(entry)
        remaining -= minutes
        allocated += minutes
    return {'dayKey': day, 'budgetMinutes': budget, 'items': items}


def forecast_week(now, week_end, budget, checked_tasks, candidates, course_work, execution, today_slot, assigned,
                  competition_start=None):
    today = now.date()
    saved = [item for item in checked_tasks if item['scheduleDay'] == today.isoformat()]
    for item in saved:
        if item.get('courseSequence', item.get('weeklyGoal')):
            course = item['courseId']
            assigned[course] = assigned.get(course, 0) + item['plannedMinutes']
    handled = {item['taskKey'] for item in checked_tasks}
    candidate_map = {item['taskKey']: item for item in candidates}
    independent = [work_entry(item, execution) for item in candidates
                   if not item.get('courseSequence', item.get('weeklyGoal')) and (item.get('videoId') or item['taskKey'] not in handled)]
    queues = {}
    for course, pending in course_work.items():
        queues[course] = deque()
        for item in pending:
            candidate = candidate_map.get(item.get('taskKey'))
            queues[course].append(work_entry(candidate or {**item, 'courseSequence': True}, execution,
                                             available=candidate is not None))

    videos = {video_key(entry['item']): entry for entry in independent + [
        work for queue in queues.values() for work in queue]
        if entry['available'] and entry['item'].get('videoId')}
    opening = {key: count for key, count in (competition_start or {}).items() if key in videos}
    for key, count in opening.items():
        videos[key]['losses'] = count
    # Checked allocations still consume today's budget. Restore their recorded contests
    # once when rebuilding the day, even though these winners won't enter the loop again.
    for item in saved:
        for key in item.get('competitionWaiters', ()):
            if key in videos:
                videos[key]['losses'] = videos[key].get('losses', 0) + 1
    for item in saved:
        if item.get('videoId') and video_key(item) in videos:
            videos[video_key(item)]['losses'] = 0
    days = [plan_day(now, budget, saved, independent, queues, assigned, today_slot, handled)]
    closing = {key: entry['losses'] for key, entry in videos.items() if entry.get('losses')}
    current = today + timedelta(days=1)
    end = date.fromisoformat(week_end)
    while current <= end:
        start = datetime.combine(current, time.min, TZ)
        days.append(plan_day(start, budget, [], independent, queues, assigned, None, ()))
        current += timedelta(days=1)
    work = [(entry, '') for entry in independent]
    for queue in queues.values():
        for index, entry in enumerate(queue):
            reason = '等待前序内容完成' if index else ''
            if not entry['available']:
                reason = '测验尚未配置题目' if entry['item'].get('quizId') else '视频暂不可用或前置条件未满足'
            work.append((entry, reason))
    return {'days': days, 'competitionStart': opening, 'competitionEnd': closing, 'unscheduled': [
        {'title': entry['item']['title'], 'courseTitle': entry['item']['courseTitle'],
         'courseId': entry['item']['courseId'], 'goalId': entry['item'].get('goalId'),
         'goalRefs': entry['item'].get('goalRefs', []),
         'remainingMinutes': ceil(entry['left'] * 10) / 10,
         'deadlineAt': deadline_at(entry['item'], week_end),
         'weeklyGoal': bool(entry['item'].get('weeklyGoal')), 'reason': reason}
        for entry, reason in work
    ]}
