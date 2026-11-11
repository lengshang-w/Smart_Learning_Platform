# B 教师端更新日志

## 2026-11-11 · 课程画像补全与加入申请审批接入（PR #8）

### 新增
- 课程画像新增「平均学习时长」：名单学生总有效学习时长 / 当前有效成员数；空名单、无必学项时返回不可计算原因。
- 课程画像新增章级、小节级聚合：每级输出参与率、平均时长、平均进度、必学项数，按真实学习事件计算，复用 A 的学习事实与 B 的名单/必学项。
- 课程组织页「班级与学生」接入加入申请审批：教师可通过 / 拒绝学生申请，审批后成员名单自动刷新。

### 接口
- `GET /api/teacher/course-progress` 响应新增 `averageDurationMs`、`chapters[]`、`sections[]`；原有字段不变。

### 验证
- 后端 `python -m unittest discover -s backend/tests`：152 项通过。
- 前端 `npm test`：53 项通过；`npm run build`：通过。

## 2026-11-11 · 课程组织表按统一数据模型重建（PR #7）

### 变更
- 迁移 `0014_b_unified_model.sql`：`courses` 增加 `teacher_id`、`published_arrangement_hash`、`published_at` 并移除旧 `teacher` 列；`sections` 的 `published_version` 改名为 `revision` 并移除独立 `status`；`course_memberships.updated_by` 改为 `operated_by`；`course_join_requests` 的 `created_at`/`reviewed_by`/`reviewed_at` 改为 `requested_at`/`handled_by`/`handled_at`。采用原地 ALTER，不删表重建，兼容旧库升级。
- 课程级发布按安排指纹控制版本：首次 V1；无改动重复发布不增加；安排实际变化才 +1。
- 发布后编辑锁定（409 `COURSE_PUBLISHED`），须先下架；小节状态由课程状态派生，`publish`/`unpublish` 保留为兼容别名。
- `migrate_a` 审计增加新字段名与结构差异的归一化。

### 验证
- 后端 151 项通过；前端 53 项通过；构建通过；空库与旧库带数据两条迁移路径均验证。

## 2026-11-11 · 课程画像严格按文本重做（测验表 + 三级 + 小节详情）

### 新增
- 迁移 0015：questions、question_knowledge_points、quizzes、quiz_items、quiz_attempts、quiz_answers。
- quiz 模块：题目库、每小节测验、作答/判分、逐题结果；每生每测验取最新有效提交。
- 课程画像：近 7 日平均时长、测验得分率、测验提交情况（有成绩/已发布）、知识点薄弱项；课程页看章概览，小节详情看参与/活跃/进度/测验得分与名单。

### 行为
- 课程组织页建课必须选择课程类别；POST 带 categoryId。
- 课程及以下内容仅创建教师可编辑/发布/下架/调名单（403 COURSE_FORBIDDEN）。

### 验证
- 后端 155 项通过；前端 53 项通过；构建通过。