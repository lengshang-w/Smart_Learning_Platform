# B 教师端更新日志

## 2026-11-16 · 建课必选类别、教师归属校验、小节逐人明细与清理项

### 新增
- 建课类别必选：`POST /api/teacher/courses` 的 `categoryId` 改为必填，缺失返回 422；前端新建课程增加“先选择课程类别”下拉且必选；服务层校验类别存在。
- 教师归属校验：课程／章／小节编辑、视频绑定、必学设置、发布／下架、成员与申请管理统一核对登录用户与 `courses.teacher_id`。补齐成员名单读取、添加和移除、申请列表及通过／拒绝、旧名单和旧小节下架入口的校验。教师课程列表只显示本人课程，课程树、测验也按归属读取。其他教师或尚无归属的课程返回 403 `COURSE_FORBIDDEN`。
- 旧课教师归属工具：`backend/tools/assign_course_teacher.py`，把 `teacher_id` 为空的旧课归给指定教师。
- 本机已备份数据库，并将「线性代数与空间解析几何」单独归属给「演示教师」（`demo-teacher`）。其他环境的旧课程按实际归属处理。
- 小节新增视频默认必学。绑定接口省略 `requiredVideoIds` 时，仅将新加入的视频设为必学，已绑定视频保留原标记。教师在课程可编辑时可用视频旁的开关改为选学。显式提交 `requiredVideoIds` 的调用仍可指定完整必学列表。
- 课程画像小节逐人明细：`course_progress.sections[]` 增加 `students[]`（是否参与、有效时长、近 7 日、必学完成/总数、进度）与 `activity`（活跃天数、最近活跃、会话数）；课程画像页小节行新增“查看学生明细”。

### 清理
- 已绑定视频旁可点击「查看正式知识点」。教师端只读显示 C 当前正式发布结果中的整视频知识点，沿用发布文件的完整性校验。无正式结果、无可用知识点或文件不可用时返回空列表及原因。历史 `video_points` 保留为旧数据，正式读取直接使用发布结果，原人工写入接口已移除。
- 本机「线性代数与空间解析几何」的 3 个旧版发布文件已依据原分析任务的候选快照补导出整视频知识点名称和 ID，并同步更新文件校验值。结果 ID、发布时间、理解修订号和发布修订号沿用原记录。B 端已验证可读取 7 条视频知识点标注。其他缺少字段的旧文件仍会提示核对 C 端发布版本。
- 移除「知识点与必学项」独立标签。
- 移除新建课程时的「授课教师」输入（授课教师由登录身份确定）。
- 移除小节面板的发布/下架入口，统一使用课程级入口。

### 暂缓
- 学生按名称搜课。
- 课程画像的测验展示：接口保留（`quiz`/`quizLearning` 及各级 `quiz`，数据可为空），前端暂不展示。

### 验证
- 后端 `python -m unittest discover -s backend/tests`：231 项通过。
- 前端 `npm test`：67 项通过；`npm run build`：通过。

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
