# 学生端接口契约（v0.2，1030 修订）

> **2026-11-01 实现补充（视频闭环 v0.3）：**已实现接口的实际字段、学习会话和证据请求以 [A 学习留痕与画像交接](../zrj/A学习留痕与画像交接_20261101.md) §4–6 为准。下文继续保留完整目标契约；通用 `type/payload` 上报、首页 mock 形状、测验和路径接口不能直接当作当前后端已实现协议。新增会话接口 `/api/student/learning-sessions`，画像返回各维 `ready/value/reason`；教师读取及 B 适配入口见补充文档。

> 与《学生端需求文档》和《第三周工作安排1030》配套。本契约是接入目标，不表示当前 mock 或框架已实现；旧 mock 字段需按本契约适配，不能仅切换开关完成接入。
> 统一约定：`Content-Type: application/json`；日期时间使用带时区的 ISO 8601；时间位置与时长使用整数毫秒；分页使用 `page/pageSize`；错误见 §6。
> 本周以视频闭环为主，测验契约保留供后续实现；预警、作业、干预、站内催办暂缓。原学生画像及课程画像指标保留，缺失输入按原需求返回缺失状态。

## 0. 字段命名

| 前端 | 后端 | 说明 |
|---|---|---|
| `mastery` | 同 | 0–1 小数，展示时 ×100 |
| `status` | 同 | 学习状态使用 `todo` / `learning` / `done`；路径节点状态按 §3 单独管理，不与学习状态混用 |
| `risk` | 同 | `high` / `medium` / `low` / `unknown` |
| `source` | 同 | `code` / `rule` / `agent`，标明这条数据由谁产生 |

`source` 不是装饰：演示和验收时要能一眼看出"这个结论是算出来的还是模型写的"。

- 存储及内部接口统一使用整数毫秒字段：`start_ms`、`end_ms`、`duration_ms`、`position_ms`；浏览器 REST JSON 使用对应驼峰 `startMs`、`endMs`、`durationMs`、`positionMs`。耗时、预计时长等也须带单位，如 `elapsedMs`、`estimatedDurationMs`，不用裸写的 `duration`、`position` 表示时间数值。
- 播放器边界统一转换：读取 `currentTime`、`duration` 等播放器秒值时转为整数毫秒；设置播放位置时将毫秒除以 1000 转为秒。转换只在播放器适配层执行。
- 界面将毫秒格式化为 `03:06` 等分钟、秒文本；学习总时长可格式化为小时，接口不传这类展示文本替代机器数值。
- 日期时间与视频时间位置区分：`occurredAt`、`updatedAt` 等为带时区 ISO 8601，不使用“昨天”“2 小时前”作为接口值。
- 列表统一请求 `page`（从 1 开始）、`pageSize`，响应 `{ page, pageSize, total, items }`；不混用 `cursor/limit`。C 的增量同步游标是独立内部协议，不属于此处列表分页。
- `segmentId` 全局唯一标识片段，`videoId` 全局唯一标识完整视频。C 的片段数据含 `videoId`；D 返回片段引用至少含 `segmentId`。资源的 `courseId` 可空且不表示绑定位置，课程—周—小节位置由 B 维护。

## 1. 今日学习

```http
GET /api/student/home
```

```json
{
  "stats": { "completion": 0.62, "mastery": 0.71, "studyDurationMs": 45000000, "deltaMastery": -0.02 },
  "learningPosition": {
    "courseId": "cs-ml-01", "weekId": "week_02", "weekTitle": "第 2 周",
    "sectionId": "section_023", "sectionTitle": "梯度下降", "videoId": "v-p2-3",
    "pointId": "p2-3", "positionMs": 412000, "updatedAt": "2026-10-29T21:40:00+08:00"
  },
  "tasks": [
    { "id": "t1", "type": "path", "title": "继续学习：梯度下降 · 学习率的影响",
      "meta": "个性化路径 · 第 1 个节点", "estimatedDurationMs": 1320000, "done": false }
  ],
  "profileSummary": {
    "risk": "medium",
    "summary": "……",
    "source": "agent",
    "strengths": [{ "name": "什么是机器学习", "mastery": 0.82 }],
    "weaknesses": [{ "name": "梯度下降", "mastery": 0.41 }],
    "trend": [0.58, 0.6, 0.59, 0.63]
  }
}
```

要点：`learningPosition` 无记录时返回 `null`；`trend` 是近 8 次快照（首页只画迷你线）。`alerts`、作业 `homework`、干预 `intervention` 待办及站内催办暂缓，不作为当前首页必需字段或任务类型；当前待办类型仅 `path`、`quiz`，其中测验本周暂缓。风险等级仍可按原画像需求只读展示，不触发通知或任务。

示例是字段形状，不是本周预置成绩；无测验等输入时，画像和掌握度按原需求返回缺失状态，不填示例数值。

## 2. 课程内容

```http
GET /api/student/course-content?courseId=cs-ml-01
```

```json
{
  "id": "cs-ml-01", "name": "机器学习基础", "teacher": "王老师",
  "weeks": [
    { "id": "week_02", "title": "第 2 周", "sections": [
      { "id": "section_023", "title": "梯度下降", "videoIds": ["v-p2-3"], "quizId": null,
        "points": [{ "id": "p2-3", "title": "梯度下降", "status": "learning", "mastery": null, "evidence": 0 }] }
    ] }
  ],
  "videoTimeline": [
    { "segmentId": "seg_001_004", "videoId": "v-p2-3", "pointId": "p2-3", "title": "梯度下降的直觉", "startMs": 0, "endMs": 186000, "durationMs": 186000 }
  ]
}
```

课程—周—小节结构来自 B；`videoTimeline` 来自 C 的正式片段及可用知识点映射，知识点未知时 `pointId` 可空。时间为整数毫秒，按 `startMs` 排序，遵守 C 的正式分段校验规则，不由前端重新分段。

## 3. 个性化路径

```http
GET  /api/learning-plan/current?courseId=cs-ml-01
POST /api/learning-plan/replan   { "courseId": "cs-ml-01" }
```

```json
{
  "version": "v4",
  "courseId": "cs-ml-01",
  "createdAt": "2026-10-30T10:00:00+08:00",
  "stale": false,
  "basis": "依据教师设置的小节顺序、视频完成情况与最新一次已提交测验成绩",
  "nodes": [
    { "id": "n1", "order": 1, "sectionId": "section_023", "title": "梯度下降",
      "status": "待学习", "kind": "learn", "blockedReason": null,
      "source": "rule", "reason": "尚未完成本小节视频学习",
      "actions": [{ "type": "video", "label": "学习该节视频", "videoId": "v-p2-3" }] }
  ],
  "trace": [
    { "key": "classify", "label": "判定小节状态", "source": "code", "elapsedMs": 20, "detail": "按课程顺序读取进度和最新成绩" },
    { "key": "reason", "label": "生成节点理由", "source": "rule", "elapsedMs": 1, "detail": "使用规则模板" }
  ]
}
```

约定：

- 按教师设置的周、小节顺序，结合视频完成情况、最新一次已提交测验得分率及动作可用性生成路径；本版不依赖学习目标解析、前置知识点 DAG 或预算裁剪。
- 无测验记录不判薄弱：视频未完成为待学习，已完成为待评估；没有测验时不给作答按钮。达标阈值按原需求比较得分率，等于阈值即达标。
- 每个节点给出可执行动作或明确 `blockedReason`；已达标节点允许动作为空，不视为资源缺失。补充资源不冒充课程绑定。
- 新学情写入后标记 `stale: true`，学生主动点击重新规划才生成新版本，旧版本保留；重复点击不得生成重复版本。
- `trace` 必返回并反映真实执行顺序，`trace[].source` 允许 `code / agent / rule`。
- 节点 `source` 仅标记理由来源：模型生成用 `agent`，规则或模板兜底用 `rule`。
- 路径排序、状态、成绩和其他数值由代码计算，不因理由来自模型而标成模型计算。

## 4. 学生画像

```http
GET /api/student/student-twin
```

```json
{
  "updatedAt": "2026-10-26T00:10:00+08:00",
  "radar": [
    { "key": "knowledge", "label": "知识掌握", "value": 68, "evidence": "12 条测验证据", "ready": true },
    { "key": "inquiry", "label": "探究深度", "value": null, "evidence": "证据不足", "reason": "缺少 5E 数据", "ready": false }
  ],
  "trend": [{ "date": "2026-10-26", "mastery": 0.61, "anomaly": true }],
  "strengths": [{ "point": "什么是机器学习", "mastery": 0.82, "evidence": 6 }],
  "weaknesses": [{ "point": "梯度下降", "mastery": 0.41, "evidence": 3 }],
  "risk": {
    "level": "medium",
    "reasons": [{ "rule": "mastery_drop", "text": "……", "triggered": true }],
    "suggestion": "……"
  },
  "diagnosis": { "source": "agent", "text": "……", "keyPoints": ["梯度下降 0.41"], "fallbackText": "……" },
  "evidences": [{ "id": "e1", "type": "quiz", "title": "小节测验", "point": "梯度下降", "detail": "……", "occurredAt": "2026-10-24T20:12:00+08:00" }]
}
```

`ready: false` 的维度必须返回，前端不画进雷达但要在列表里显示"证据不足"——不允许悄悄给 0 分。

原五维定义和证据查看需求保留。本周测验等输入缺失时相应指标返回 `ready: false`、`value: null` 及原因。教师侧提供目标学生画像和证据查看入口，可复用学生端组件；课程、班级、目标学生的数据范围权限校验暂缓实现，统一登录与学生本人身份获取继续保留。教师侧具体接口路径待接入时确定，不将其写成已验收权限。

## 5. 助教与证据写入

```http
POST /api/assistant/ask      { "question": "学习率怎么选", "pointId": "p2-3" }
→ { "answer": "……", "citations": [{ "segmentId": "seg_001_004", "title": "梯度下降 · 学习率的影响", "videoId": "v-p2-3", "startMs": 186000, "endMs": 372000, "durationMs": 186000 }], "source": "agent" }

POST /api/evidence
{
  "eventId": "uuid",          // 幂等键，重复提交只记一次
  "type": "resource_event",   // resource_event | quiz_attempt | interaction_event；测验本周暂缓
  "payload": { "kind": "heartbeat", "videoId": "v-p2-3", "sectionId": "section_023", "positionMs": 742000 },
  "occurredAt": "2026-10-26T00:20:00+08:00"
}
→ 202 { "accepted": true, "duplicate": false }
```

规则：学生身份由服务端认证上下文取得，知识点由服务端资源映射确定，不信任前端指定学生或猜测知识点。所有证据只追加不修改；`eventId` 重复直接返回 `duplicate: true`；有效学习时长还需按原需求执行业务去重。写入后 5 秒内异步更新相关派生数据；没有可计算输入时仍返回缺失状态，不保证每次事件都改变掌握度。

C 提供正式内容，D 负责检索与问答；助手推荐策略、排序和理由由 D 决定。D 返回的资源引用至少含 `segmentId`，其他片段展示字段可附带；课程、周、小节 ID 不强制提供，不要求章节路径，也不按章节路径过滤或展示推荐。助手入口的片段学习本周不计入课程完成情况及学生画像，独立留痕口径后续确定。

## 6. 错误

```json
{ "code": "AGENT_TIMEOUT", "message": "模型超时，已返回规则结果", "fallback": true, "traceId": "..." }
```

| code | 含义 | 前端行为 |
|---|---|---|
| `AGENT_TIMEOUT` | 超过配置的模型超时阈值（配置值使用整数毫秒） | 展示已有 fallback 结果 + 小字提示 |
| `AGENT_SCHEMA_INVALID` | 输出不合 schema | 同上 |
| `EVIDENCE_INSUFFICIENT` | 证据不足以下结论 | 显示"证据不足"，不显示 0 |
| `RESOURCE_UNAVAILABLE` | 视频/文档 404 | 显示重试 |

**已有可用规则结果的业务降级返回 200 + `fallback: true`**，避免前端把有结果的降级当成请求失败。无权限、请求无效或保存失败仍返回明确错误。D 的问答、推荐无命中及失败行为由 D 确定，不机械套用画像文案的规则兜底。

## 7. 小节测验内部调用契约

> 修改者wzq,时间10/27 20:52

> 本节保留后续测验实现约定，本周视频闭环不要求实现测验。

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

前端通过统一后端入口调用资源接口。若 D 的检索推荐服务独立部署，由后端转发；实际端口由部署确定。

### 8.1 浏览与筛选

```http
GET /api/resources?pointId=p2-3&type=video&page=1&pageSize=20
```

```json
{
  "page": 1,
  "pageSize": 20,
  "total": 10,
  "items": [{
    "segmentId": "seg_001_004",
    "videoId": "v_p2_3",
    "title": "学习率过大时损失为什么会震荡",
    "videoTitle": "2.3 梯度下降",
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

**只返回 `reviewStatus = published` 的片段**；草稿供教师审核入口读取。C 提供 `segment_id`、`video_id`、视频名称、片段时间及内容标注，接口层转换为驼峰。`pointIds` 来自明确的课程知识点映射，不把 C 的知识点名称直接当成 ID；映射缺失时可返回空数组，并用 `pointNames` 展示已有名称。`courseId` 可省略或为空；不要求周、小节或章节路径。

### 8.2 推荐

```http
POST /api/recommend  { "query": "梯度下降为什么发散", "page": 1, "pageSize": 6 }
```

```json
{
  "page": 1,
  "pageSize": 6,
  "total": 1,
  "items": [{
    "segmentId": "seg_001_004",
    "reason": "与「梯度下降」直接相关，3 分钟，易错辨析。",
    "source": "rule"
  }],
  "trace": [{ "key": "retrieve", "label": "检索相关片段", "source": "code", "elapsedMs": 620, "detail": "从正式片段索引召回" }],
  "fallback": false
}
```

规则：

- C 负责正式内容及导出，D 负责检索、问答及助手推荐；推荐策略、排序、是否提供评分明细及无命中处理由 D 决定，本契约不预设固定加权公式或强制按学生薄弱点兜底。
- 每个结果至少包含全局唯一的 `segmentId`，建议附有依据的 `reason`；示例中的理由、`source`、`trace`、`fallback` 为返回形状示意，D 在接入时确认支持字段及语义，不以示例认定已完成。
- 推荐理由不得编造片段内容或课程归属；不要求返回课程、周、小节或章节路径，按这些位置过滤的能力暂缓。
- 若提供 `trace`，必须反映真实执行顺序，`source` 使用 `code / agent / rule`，不强制先模型后代码。
- 列表分页沿用 `page/pageSize`；`total` 表示本次查询可分页的推荐候选总数，不表示所有资源总量。

### 8.3 资源点击与助手学习留痕

```http
POST /api/evidence
{ "eventId": "open_seg_001_004_1759...", "type": "resource_event",
  "payload": { "segmentId": "seg_001_004", "kind": "open", "entrySource": "resource_center" },
  "occurredAt": "2026-10-30T10:00:00+08:00" }
```

以上为资源中心点击记录示例。助手入口点击、播放及独立学习时长的记录字段和统计口径后续确定，不直接照此示例纳入画像或课程进度；本周不以助手跳转播放及留痕作为验收前提。

## 9. 与另外三人的对接点

| 对接 | 提供方 | 需要的字段 |
|---|---|---|
| 正式视频、片段及播放定位 | C | `segmentId, videoId, videoTitle, startMs, endMs, durationMs` 及内容标注；课程背景可空 |
| 助教问答 | D | `POST /api/assistant/ask`；资源引用至少含 `segmentId`，可附标题、视频和毫秒时间 |
| 检索及助手推荐 | D | `POST /api/recommend`；策略由 D 决定，结果至少含 `segmentId`，建议附推荐理由 |
| 知识点表 / 课程树 / 资源绑定 | B | `Course/Week/Section/Point`、名单、必学项及已发布视频引用；位置不写入 D 的必需字段 |
| 学生画像及证据展示 | A 提供，B 教师侧读取 | 保留原画像与证据需求，教师侧复用展示组件；数据范围权限校验暂缓 |
| 视频预览、题目预览、批量校验 | B/C | B 资源选择配套三项接口暂缓实现；C 审核原视频与片段功能仍需完成 |
| 作业、预警、干预及站内催办 | A/B | 暂缓，不作为本周接口或首页待办要求 |
