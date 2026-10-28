# 学生端接口契约（v0.1）

> 与《学生端需求文档》配套。前端目前全走 mock（`web/src/api/index.js` 里 `USE_MOCK = true`），字段与本文一致，接后端时只改这一层。
> 统一约定：`Content-Type: application/json`；时间用 ISO 8601 或 `YYYY-MM-DD HH:mm`；分页用 `page/pageSize`；错误见 §6。

## 0. 字段命名

| 前端 | 后端 | 说明 |
|---|---|---|
| `mastery` | 同 | 0–1 小数，展示时 ×100 |
| `status` | 同 | `todo` / `learning` / `done` |
| `risk` | 同 | `high` / `medium` / `low` / `unknown` |
| `source` | 同 | `code` / `rule` / `agent`，标明这条数据由谁产生 |

`source` 不是装饰：演示和验收时要能一眼看出"这个结论是算出来的还是模型写的"。

## 1. 今日学习

```http
GET /api/student/home
```

```json
{
  "stats": { "completion": 0.62, "mastery": 0.71, "hours": 12.5, "deltaMastery": -0.02 },
  "position": {
    "chapter": "第 2 章", "section": "线性模型", "point": "梯度下降",
    "pointId": "p2-3", "sec": 412, "at": "昨天 21:40"
  },
  "tasks": [
    { "id": "t1", "type": "path", "title": "继续学习：梯度下降 · 学习率的影响",
      "meta": "个性化路径 · 第 1 个节点", "minutes": 22, "done": false }
  ],
  "profileSummary": {
    "risk": "medium",
    "summary": "……",
    "source": "agent",
    "strengths": [{ "name": "什么是机器学习", "mastery": 0.82 }],
    "weaknesses": [{ "name": "梯度下降", "mastery": 0.41 }],
    "trend": [0.58, 0.6, 0.59, 0.63]
  },
  "alerts": [
    { "level": "medium", "rule": "mastery_below_class_avg", "text": "……",
      "refs": [{ "label": "第 2 章小测（3/5）", "at": "10-24 20:12" }] }
  ],
  "notices": [{ "id": "n1", "title": "第 3 章课程视频已上传", "time": "2 小时前" }]
}
```

要点：`position` 无记录时返回 `null`；`trend` 是近 8 次快照（首页只画迷你线）；`alerts[].refs` 必须可点开定位，不允许空数组。

## 2. 课程内容

```http
GET /api/student/course-content?courseId=cs-ml-01
```

```json
{
  "id": "cs-ml-01", "name": "机器学习基础", "teacher": "王老师",
  "sections": [
    { "id": "s2", "title": "第 2 章 · 线性模型",
      "points": [
        { "id": "p2-3", "title": "梯度下降", "status": "learning", "mastery": 0.41, "evidence": 3, "quiz": true }
      ] }
  ],
  "videoTimeline": [
    { "pointId": "p2-3", "title": "梯度下降的直觉", "startSec": 0, "endSec": 186 }
  ]
}
```

`videoTimeline` 来自成员 1 的视频理解结果，按知识点切分，单位秒，允许重叠（如复习片段），前端按 `startSec` 排序。

## 3. 个性化路径

```http
GET  /api/learning-plan/current
POST /api/learning-plan/generate   { "goal": "两周内补上梯度下降" }
```

```json
{
  "version": "v4",
  "goal": "两周内补上梯度下降和反向传播，能自己推导一遍",
  "createdAt": "2026-10-26 00:12",
  "basis": "依据：第 2 章小测、作业 1 得分、画像薄弱点；2 个前置知识点未掌握",
  "totalMinutes": 260,
  "nodes": [
    { "id": "n1", "order": 1, "pointId": "p2-3", "title": "梯度下降",
      "mastery": 0.41, "minutes": 45, "source": "agent",
      "reason": "掌握度 0.41，是当前路径里最薄弱的一环，且是反向传播的前置。",
      "resources": [
        { "id": "r1", "title": "梯度下降直观理解", "type": "video",
          "duration": "12:22", "score": 0.94, "reason": "与你薄弱的「学习率与收敛」直接对应。" }
      ] }
  ],
  "trace": [
    { "key": "intent", "label": "解析学习目标", "source": "agent", "ms": 900, "detail": "……" }
  ]
}
```

约定：

- `trace` 必返回，前端用它演"协作过程"；`source` 只能是 `code` / `agent`。
- `nodes` 允许含 `deferred: true`（超预算延后），前端置灰但仍显示，保持依赖完整。
- 排序由后端算，`reason` 才允许来自模型；模型失败时 `source` 要变成 `rule`。

## 4. 学生画像

```http
GET /api/student/student-twin
```

```json
{
  "updatedAt": "2026-10-26 00:10",
  "radar": [
    { "key": "knowledge", "label": "知识掌握", "value": 68, "evidence": "12 条测验证据", "ready": true },
    { "key": "inquiry", "label": "探究深度", "value": 0, "evidence": "证据不足：仅 1 次主动提问", "ready": false }
  ],
  "trend": [{ "date": "10-26", "mastery": 0.61, "anomaly": true }],
  "strengths": [{ "point": "什么是机器学习", "mastery": 0.82, "evidence": 6 }],
  "weaknesses": [{ "point": "梯度下降", "mastery": 0.41, "evidence": 3 }],
  "risk": {
    "level": "medium",
    "reasons": [{ "rule": "mastery_drop", "text": "……", "triggered": true }],
    "suggestion": "……"
  },
  "diagnosis": { "source": "agent", "text": "……", "keyPoints": ["梯度下降 0.41"], "fallbackText": "……" },
  "evidences": [{ "id": "e1", "type": "quiz", "title": "第 2 章即时测验", "point": "梯度下降", "detail": "……", "at": "2026-10-24 20:12" }]
}
```

`ready: false` 的维度必须返回，前端不画进雷达但要在列表里显示"证据不足"——不允许悄悄给 0 分。

## 5. 助教与证据写入

```http
POST /api/assistant/ask      { "question": "学习率怎么选", "pointId": "p2-3" }
→ { "answer": "……", "citations": [{ "title": "梯度下降 · 学习率的影响", "atSec": 186, "videoId": "v-p2-3" }], "source": "agent" }

POST /api/evidence
{
  "eventId": "uuid",          // 幂等键，重复提交只记一次
  "type": "resource_event",   // resource_event | quiz_attempt | homework_submission | interaction_event
  "studentId": "2023110234",
  "pointId": "p2-3",
  "payload": { "kind": "complete", "positionSec": 742 },
  "occurredAt": "2026-10-26T00:20:00+08:00"
}
→ 202 { "accepted": true, "duplicate": false }
```

规则：所有证据只追加不修改；`eventId` 重复直接返回 `duplicate: true`；写入后 5 秒内需完成掌握度重算（异步可，前端轮询一次 `GET /api/student/student-twin` 即可看到变化）。

## 6. 错误

```json
{ "code": "AGENT_TIMEOUT", "message": "模型超时，已返回规则结果", "fallback": true, "traceId": "..." }
```

| code | 含义 | 前端行为 |
|---|---|---|
| `AGENT_TIMEOUT` | 模型 > 8s | 展示 fallback 结果 + 小字提示 |
| `AGENT_SCHEMA_INVALID` | 输出不合 schema | 同上 |
| `EVIDENCE_INSUFFICIENT` | 证据不足以下结论 | 显示"证据不足"，不显示 0 |
| `RESOURCE_UNAVAILABLE` | 视频/文档 404 | 显示重试 |

**HTTP 状态码不表达业务降级**：降级一律 200 + `fallback: true`，避免前端把"有结果但用了规则"当成错误。

## 7. 小节测验内部调用契约

> 修改者wzq,时间10/27 20:52

A、B、C 共用后端时直接调用内部函数；以下函数不注册为学生可访问的 HTTP 接口。内部字段使用下划线命名，由 A 的接口层转换为前端字段。

### 7.1 B 提供测验定义

```python
get_quiz_definition(quiz_id: str) -> dict
```

```json
{
  "quiz_id": "quiz_001",
  "section_id": "section_001",
  "course_id": "course_001",
  "title": "逆矩阵小节测验",
  "allow_retry": true,
  "questions": [
    { "question_id": "question_101", "order": 1, "points": 2 },
    { "question_id": "question_205", "order": 2, "points": 3 }
  ]
}
```

仅已发布测验允许作答；题目不重复、顺序明确、每题分值大于 0。分值缺失时返回错误，A 不估算。无题小节不创建作答，显示“暂无测验”。

### 7.2 C 提供正式题目与判分资料

```python
get_questions_for_assessment(question_ids: list[str]) -> list[dict]
```

```json
[
  {
    "question_id": "question_101",
    "content_version": 1,
    "question_type": "single_choice",
    "stem": "下列说法正确的是？",
    "options": [
      { "option_id": "A", "text": "选项一" },
      { "option_id": "B", "text": "选项二" }
    ],
    "correct_option_ids": ["B"],
    "explanation": "本题解析。",
    "knowledge_point_ids": ["point_001"]
  }
]
```

| `question_type` | 答案约定 |
|---|---|
| `single_choice` | 恰好一个正确选项 ID |
| `true_false` | 选项 ID 固定为 `true`、`false`，恰好一个正确答案 |
| `multiple_choice` | 多个正确选项 ID |

只返回审核通过的正式题目，顺序与输入一致。任一题目缺失、未发布或答案引用不存在的选项时，整次调用报错。C 保存题目内容及版本，不保存测验分值、不执行判分。该函数返回的标准答案和解析仅供受信任的后端逻辑使用。

### 7.3 A 创建作答、提交与返回

- **开始作答**：校验学生权限及重做规则 → 调 B 取得测验定义 → 调 C 取得题目 → 保存快照并生成 `attempt_id`。快照包含学生、课程、小节、测验关联，以及题目内容、版本、顺序、标准答案、解析、知识点、分值和判分规则。教师后续修改不影响本次作答。
- **学生取题响应**：返回 `attempt_id`、标题及题目的 ID、题型、题干、选项、顺序和分值；提交前不得返回标准答案与解析，不得直接透传 C 的完整结果。
- **提交输入**：`attempt_id` 与 `answers[{question_id, selected_option_ids}]`。A 校验作答归属，题目与选项必须属于本次快照。
- **判分**：使用开始时的快照；单选、判断答案一致得满分，多选选项集合完全一致得满分，否则及未作答均为 0 分。
- **提交输出**：总分、满分、逐题得分、学生答案、标准答案、解析及提交时间。A 保存完整记录并回流学习证据，供 B 查询最新成绩及历史。
- **重复提交**：已成功提交的 `attempt_id` 不可改答，重复请求返回原结果；主动重做生成新记录。

### 7.4 异常约定

测验不存在或未发布、题目缺失或不合法、无权限、禁止重做时返回明确异常。快照保存失败不返回可作答题目，结果保存失败不返回提交成功。内部异常由 A 的 HTTP 接口转换为明确错误；不使用模型降级结果替代测验结果。

## 8. 资源中心与推荐（新增，2026-10-26）

前端只连一个端口（`8000`）。若推荐服务独立部署（如 `8001`），由后端转发，前端不感知。

### 8.1 浏览与筛选

```http
GET /api/resources?pointId=p2-3&type=video&cursor=&limit=20
```

```json
{
  "total": 10,
  "items": [{
    "segmentId": "seg_001_004",
    "videoId": "v_p2_3",
    "courseId": "cs-ml-01",
    "title": "学习率过大时损失为什么会震荡",
    "videoTitle": "2.3 梯度下降",
    "chapterPath": ["第 2 章 线性模型", "2.3 梯度下降"],
    "type": "video",
    "startMs": 186000,
    "endMs": 372000,
    "durationMs": 186000,
    "pointIds": ["p2-3"],
    "teachingRoles": ["易错辨析"],
    "provider": "教师资源",
    "reviewStatus": "published",
    "summary": "……"
  }]
}
```

**只返回 `reviewStatus = published` 的片段**；`pending` 只有教师端可见。字段命名与成员 2《二.md》的资源库单元一致，仅把 `knowledge_points`（字符串）改为 `pointIds`（稳定 ID）并补 `pointNames` 供展示。

### 8.2 推荐

```http
POST /api/recommend  { "query": "梯度下降为什么发散", "pointIds": [], "limit": 6 }
```

```json
{
  "items": [{
    "segmentId": "seg_001_004",
    "score": 0.91,
    "breakdown": { "point": 1.0, "duration": 1.0, "role": 0.9, "quality": 0.95 },
    "reason": "与「梯度下降」直接相关，3 分钟，易错辨析。",
    "source": "agent"
  }],
  "trace": [{ "key": "parse", "label": "理解检索意图", "source": "agent", "ms": 620, "detail": "……" }],
  "fallback": false
}
```

规则：

- **检索与排序由代码完成**，模型只写 `reason`；`score` 必须能由 `breakdown` 复算（`0.4×point + 0.25×duration + 0.2×role + 0.15×quality`）。
- `reason` 中引用的 `segmentId` 必须在本次 `items` 内，否则丢弃该理由，前端只显示知识点标签。
- 检索不到时 `fallback: true`，按学生薄弱点推荐，并在 `reason` 中说明。
- `trace` 必返回，先 `agent` 后 `code` 的顺序要真实反映执行顺序。

### 8.3 资源点击（写证据）

```http
POST /api/evidence
{ "eventId": "open_seg_001_004_1759...", "type": "resource_event",
  "payload": { "segmentId": "seg_001_004", "kind": "open" } }
```

## 9. 与另外三人的对接点

| 对接 | 提供方 | 需要的字段 |
|---|---|---|
| 视频知识点时间轴 | 成员 1 | `videoTimeline[{pointId, title, startMs, endMs}]` |
| 资源入库结果 | 成员 1 | `segmentId, videoId, courseId, startMs, endMs, pointIds, teachingRoles, reviewStatus` |
| 助教问答 | 成员 2 | `POST /api/assistant/ask`，带 `citations[{title, atMs, videoId}]` |
| 资源检索与推荐打分 | 成员 2 | `POST /api/recommend`，`items[].score / breakdown / reason` |
| 知识点表 / 章节树 | 成员 4（课程画像） | `Course/Section/Point` 唯一来源 |
| 作业与任务包 | 成员 4 | 今日任务的 `homework` / `intervention` 两类待办 |
