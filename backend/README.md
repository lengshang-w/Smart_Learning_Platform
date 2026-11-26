# 平台统一后端：Python + FastAPI

2026-11-24：新增正式 PDF 入库、小节绑定、学生下载及 D 的 OSS 原件同步工具。接口、配置与交接边界见 [文档上传与下载后端接入1124](../docs/文档上传与下载后端接入1124.md)。新增迁移 `0026_documents.sql`，没有新增知识库任务表。前端已接入上传文档页、小节文档管理、学生下载及正式资源库的 ID／上传者筛选。

更新按钮接口为 `POST /api/resources/documents/knowledge-update`，GET 同路径查询进度。`DOCUMENT_KNOWLEDGE_ASSISTANT_ENABLED=false` 默认只同步 PDF，设为 `true` 并重启后端后才执行助手知识库更新；不需要前端改变调用方式。

日常运行的统一入口为仓库根目录 `python main.py`，自动准备前端构建并启动本后端。完整 Conda 环境见根目录 `environment.yml`；以下 `python -m backend` 方式仍可用于独立启动后端和前端热更新开发。

2026-11-22：学生端新增跨周阶段学习目标，按课程章节、截止日期和实际完成记录规划多日学习；接口、完成口径及后续教师端对接见 [学生阶段学习目标](../docs/zrj/学生阶段学习目标1122.md)。

2026-11-09：A 已迁移至 `users`、`learning_sessions`、`learning_events`、`learning_intervals`、`video_progress`、`learning_completions`、`student_portrait_snapshots`。新迁移为 `0008_a_target_tables.sql`，当前代码直接读写新表；旧表名不提供兼容视图。升级、演练、备份、回滚见 [A 七表迁移说明](../docs/zrj/A七表迁移说明_20261109.md)。

2026-11-01 学生业务增量：新增学习会话、只追加证据、共享续播进度、按小节完成事实、画像历史快照与教师学情读取；启动自动应用 `0004_student_learning`。配置及 B 适配接口见 [A 学习留痕与画像交接](../docs/zrj/A学习留痕与画像交接_20261101.md)。

Python 3.10+、FastAPI、SQLite 3.37+（需要 STRICT 表及 JSON 函数）。业务后端位于 `backend/`，统一入口为 `backend.app.main:app`。2026-11-01 起同时承载统一登录、三端角色鉴权和 Vue 构建页面。已实现数据库基础、教师视频上传、后台分析任务、结果校验、草稿查看与教师确认发布。真实模型响应已恢复为 5 段待审核草稿；内容质量仍需教师核对，暂不支持草稿编辑。发布及故障恢复见[审核发布说明](../docs/wzq/教师视频核对与审核发布接入说明1031.md)。

## 首次安装与启动

以下命令从仓库根目录运行。使用真实 Python 解释器；如果 `python` 是 WindowsApps 占位程序，请替换为已安装解释器路径。

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m backend
```

应用启动通过 FastAPI lifespan 自动创建目录、检查并执行迁移；显式 `init` 可提前完成同样操作。启动不会自动插入演示视频；账号表为空时导入本仓库旧账号，若无旧账号则创建三类本地演示账号。后台分析执行器取得单实例锁后识别上次中断的运行记录；已明确创建并留在 queued 的任务会继续执行，失败或 interrupted 任务不自动重发。没有队列任务时，单纯启动不调用模型。

开发时在 `web1028/` 执行 `pnpm dev`，5188 的 `/api/*` 转发到 Python。构建后访问 8000，由 Python 直接托管 `web1028/dist/`，无需 Node 页面服务。健康检查为 `/api/health`，接口文档为 `/docs`。未构建时根页面返回 503 提示，不影响 API 启动。

公开健康检查仅返回数据库连通状态及迁移版本。登录、会话、角色和来源校验均由 Python 执行，取消 `AUTH_SESSION_URL` 及 Node 回调。`FRONTEND_ORIGIN` 可设置逗号分隔的开发页面来源；同源写请求也可用。所有 API 禁止缓存，跨站写请求返回 403。

## 统一登录与模块鉴权

`POST /api/auth/login`、`GET /api/auth/session`、`POST /api/auth/logout` 保持前端原契约。`core/auth.py` 提供 `session_user` 和 `require_roles(*roles)` 供各模块通过 `Depends` 使用，身份从 Cookie 取得，不接受前端指定身份。

账号表最初由 `0003_auth_users.sql` 新增，现由 `0008_a_target_tables.sql` 迁移到 `users`，只保存 scrypt 盐和哈希，不存明文。旧 Node 的 scrypt 参数兼容，导入保留用户 ID；`disabled` 账号不能登录，已有会话也会失效。原演示账号密码不变。已有账号不会在重启时重置。会话和 IP 限流为单进程内存，服务重启需重新登录；目前只能启动一个 worker。

详细导入路径、异常处理和角色边界见 [框架迁移说明](../docs/FastAPI框架迁移说明_20261101.md)。原有课程和班级数据权限暂缓规则保持不变。

## 路径配置

```powershell
$env:DATABASE_PATH = '.runtime/platform.sqlite3'
```

相对路径始终相对仓库根目录，绝对路径直接使用。未配置使用上述默认值。`.runtime/resources/raw/`、`published/`、`logs/` 始终相对仓库根目录，不跟随数据库覆盖位置移动。

FastAPI 启动时读取 `backend/.env`，不覆盖已经设置的进程环境变量。先复制 `backend/.env.example` 为 `backend/.env`，手动填写 OSS 密钥。CLI 数据库命令仍只读取启动环境，不自动加载 `.env`；覆盖 CLI 数据库位置时请设置 `DATABASE_PATH`。Vite 可使用进程环境变量 `BACKEND_URL` 覆盖开发转发地址，默认 `http://127.0.0.1:8000`；Python 直接托管时无需此变量。

## 教师视频上传

配置、页面操作和恢复规则见 [平台视频上传与 OSS 接入说明](../docs/wzq/平台视频上传与OSS接入说明1031.md)。开发时启动 Python 和 Vite 后，在 `http://127.0.0.1:5188/` 使用教师账号登录，进入“视频理解”。选文件并上传不会调用模型。

原始媒体使用 PyAV 读取容器、时长、音轨及首个可解码音视频帧，不依赖单独安装 ffprobe，不做转码，也不声称完成全片内容质量校验。上传默认上限 500 MiB、60 分钟。重复文件按 SHA-256 提示并停止，不覆盖旧记录。OSS 成功后登记有限重试，失败在 `pending/` 保留独立恢复信息，恢复不重复 PUT；用户明确放弃且数据库确认未登记后才核对对象归属并尝试删除。

## 初始化、迁移与演示数据

```powershell
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m backend.app.db check
backend/.venv/Scripts/python.exe -m backend.app.db seed-demo
backend/.venv/Scripts/python.exe -m backend.app.db seed-candidates
backend/.venv/Scripts/python.exe -m backend.app.db seed-questions
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v
```

资源模块的四张业务表为 `videos`、`analysis_tasks`、`model_calls`、`video_results`；另有内部迁移登记表 `schema_migrations`。`migrations/0001_resources.sql` 定义字段、外键、状态、条件唯一索引及正式资源冻结约束。

第四步增加 `0002_test_knowledge_candidates.sql` 和辅助表 `resource_knowledge_candidates`。`seed-candidates` 幂等导入 18 个逆矩阵测试候选，来源为 `test_fixture`，不会创建正式课程知识点或视频。页面需显式选择该池；默认无知识点候选。固定标签存 JSON、提示词单独保存；每个任务冻结完整候选、提示词与参数快照。详情见 [后台分析接入说明](../docs/wzq/后台分析任务与结果校验接入说明1031.md)。

迁移在短事务内串行执行，重复启动不清空数据；已执行迁移的内容有哈希检查。后续修改新增编号 SQL，不能修改已经应用到数据库的旧迁移。迁移文件只能包含 DDL/DML，不嵌套 BEGIN/COMMIT 或执行非事务 PRAGMA。失败整体回滚，不能留下“建了一半却未登记”的结构。

已有数据库存在待执行迁移时，先用 SQLite backup API 在数据库旁的 `backups/` 保存副本（包含已提交 WAL），再在持有写锁的事务内升级；备份失败会阻止迁移。A 的专用演练工具为 `python -m backend.tools.migrate_a`，默认只升级副本，`--apply` 才升级原库。该专用工具会读取 `backend/.env`，也可通过 `--database` 指定数据库。代码与数据库需同时升级；不要让旧服务继续连接新表。

`seed-demo` 幂等插入一条明确标识为不可播放、未上传的演示视频，仅供数据库开发验证，不插入正式发布或模型成功记录，不调用 OSS，不创建真实媒体文件。重复运行不覆盖用户修改。不需要演示数据时只运行 `init`。

`seed-questions` 幂等写入线性代数类别下两道空间直角坐标系示例题，上传者及确认者为 `teacher` 账号。此命令会先确保本地演示账号已初始化；普通 `init` 和应用启动不会自动插入示例题。

教师题库接口位于 `GET/POST /api/resources/questions`、`GET /api/resources/questions/{question_id}`。列表按类别读取，支持题型、知识点、题目 ID 和上传者筛选；详情仅向教师返回标准答案。创建请求由登录身份确定上传者，服务端重新校验题目及同类别知识点，确认后在一个事务中写入正式题目与知识点关联。正式题目不可编辑；小节测验组卷与判分仍由 B/A 承接。

数据库、本地响应、日志、虚拟环境及 WAL/SHM 文件均不提交。不要把数据库放到多人共享盘直接读写，也不要将 `.runtime/` 暴露为静态资源目录。

## 模块如何使用数据库

路由通过 `Depends(get_database)` 获取 `Database`，其中 `get_database` 从 `backend.app.main` 导入。每个操作打开独立连接，不跨线程共享 SQLite 连接：

```python
with database.connection() as connection:
    rows = connection.execute("SELECT video_id, title FROM videos WHERE video_id = ?", (video_id,)).fetchall()

with database.transaction() as connection:
    # 参数化查询；写入异常会回滚，成功提交，退出关闭连接。
    connection.execute("UPDATE videos SET title = ?, updated_at = ? WHERE video_id = ?", (title, utc_now(), video_id))
```

`utc_now()` 位于 `backend.app.core.database`，生成固定毫秒精度 UTC 时间。所有连接开启外键、忙等待和 FULL 同步，初始化启用 WAL。JSON 字段在库层检查为合法对象，整数列采用 STRICT 及 CHECK；片段字段、标签、时间范围及视频归属等语义校验由已接入的分析与发布服务执行。

复合外键保证结果关联到同一视频、任务及来源调用。触发器防止跳过 publishing、覆盖冻结内容、无结果却标分析成功、在发布中或发布后重开分析任务。草稿 `revision` 只作当前修订计数，不实现历史版本；`previous_task_id` 默认 NULL，`published_revision` 发布完成时必须等于 `revision`。

第四步已接入任务状态转换、调用序号事务分配、模型流式调用、JSON 校验、原始响应保存、草稿落库和重新解析。后续步骤已接入教师播放核对、审核确认、正式片段 ID 生成、正式文件发布与失败恢复，以及正式视频检索和 JSON 读取。草稿编辑与课程数据范围权限仍暂缓；内容质量需要教师人工核对，只有数据库登记为 published 的结果才是正式资源。

使用单个 Uvicorn worker。执行器以进程锁串行处理任务，额外进程不重复领取；开发热重载会中断请求，测试长任务时不要启用 reload。任务数据和调用记录持久化；超时或断流可能已经计费，需要人工检查后决定重试。

正式资源交付给 D 的字段、JSON 样例及只读清单读取方式见[正式视频 JSON 交付说明](../docs/wzq/正式视频JSON交付说明1031.md)。无需增加独立交付服务。

学生与教师可按视频 ID 或全局片段 ID 获取正式资源播放信息，教师草稿播放入口保持隔离。接口和会话方式见[学生播放接入说明](../docs/wzq/学生正式视频播放接口接入说明1031.md)。
