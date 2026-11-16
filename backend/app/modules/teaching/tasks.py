"""Teacher-authored deadlines and explicit student self-reported handling."""
from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,Field,AwareDatetime,ConfigDict,field_validator
from ...core.database import utc_now

class TaskInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    taskId:str=Field(min_length=1,max_length=128)
    title:str=Field(min_length=1,max_length=150)
    instructions:str=Field(default='',max_length=5000)
    dueAt:AwareDatetime
    estimatedMinutes:int=Field(default=20,ge=1,le=1440,strict=True)
    status:Literal['active','cancelled']='active'
    revision:int=Field(default=0,ge=0,strict=True)
    @field_validator('title')
    @classmethod
    def title_not_blank(cls,v):
        if not v.strip():raise ValueError('任务标题不能为空')
        return v.strip()

def present(r):
    return dict(taskId=r['task_id'],courseId=r['course_id'],title=r['title'],instructions=r['instructions'],dueAt=r['due_at'],
        estimatedMinutes=r['estimated_minutes'],status=r['status'],revision=r['revision'])

def owner(c,course,teacher):
    row=c.execute('SELECT teacher_id FROM courses WHERE course_id=?',(course,)).fetchone()
    if not row:raise HTTPException(404,'课程不存在')
    if row[0]!=teacher:raise HTTPException(403,'只能布置自己课程的任务')

class TaskService:
    def __init__(self,db):self.db=db
    def list(self,course,teacher):
        with self.db.connection() as c:
            owner(c,course,teacher)
            return dict(items=[present(r) for r in c.execute('SELECT * FROM course_tasks WHERE course_id=? ORDER BY due_at,task_id',(course,))])
    def save(self,course,teacher,data):
        due=data.dueAt.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
        values=(data.title,data.instructions,due,data.estimatedMinutes,data.status)
        with self.db.transaction() as c:
            owner(c,course,teacher)
            old=c.execute('SELECT * FROM course_tasks WHERE task_id=?',(data.taskId,)).fetchone()
            if old:
                if old['course_id']!=course:raise HTTPException(409,'任务编号已使用')
                current=tuple(old[k] for k in ['title','instructions','due_at','estimated_minutes','status'])
                if current==values:return present(old) # Lost-response retry, no duplicate task.
                if old['revision']!=data.revision:raise HTTPException(409,'任务已更新，请刷新后修改')
                c.execute('UPDATE course_tasks SET title=?,instructions=?,due_at=?,estimated_minutes=?,status=?,revision=revision+1,updated_at=? WHERE task_id=?',(*values,utc_now(),data.taskId))
            else:
                if data.revision:raise HTTPException(404,'任务不存在')
                c.execute('INSERT INTO course_tasks VALUES (?,?,?,?,?,?,?,?,?,?,?)',(data.taskId,course,*values,1,teacher,utc_now(),utc_now()))
            return present(c.execute('SELECT * FROM course_tasks WHERE task_id=?',(data.taskId,)).fetchone())

def student_tasks(c,student,now):
    rows=c.execute('''SELECT t.*,co.name,coalesce(r.completed,0) AS completed FROM course_tasks t
        JOIN courses co USING(course_id) JOIN course_memberships m USING(course_id)
        LEFT JOIN student_task_receipts r ON r.task_id=t.task_id AND r.student_id=m.student_id
        WHERE m.student_id=? AND m.status='active' AND co.status='published' AND t.status='active'
        ORDER BY t.due_at,t.task_id''',(student,)).fetchall()
    result=[]
    for r in rows:
        due=datetime.fromisoformat(r['due_at'].replace('Z','+00:00'))
        urgency='overdue' if due<=now else 'soon' if due<=now+timedelta(hours=48) else 'upcoming'
        result.append({**present(r),'courseTitle':r['name'],'completed':bool(r['completed']),'urgency':urgency})
    return result
