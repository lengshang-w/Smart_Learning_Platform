# 平台业务后端：数据库基础

Python 3.10+、FastAPI、SQLite 3.37+（需要 STRICT 表及 JSON 函数）。业务后端位于 `backend/`，统一入口为 `backend.app.main:app`。已实现数据库基础、教师视频上传、后台分析任务、结果校验、草稿查看与教师确认发布。真实模型响应已恢复为 5 段待审核草稿；内容质量仍需教师核对，暂不支持草稿编辑。发布及故障恢复见[审核发布说明](../docs/wzq/教师视频核对与审核发布接入说明1031.md)。

## 首次安装与启动

以下命令从仓库根目录运行。使用真实 Python 解释器；如果 `python` 是 WindowsApps 占位程序，请替换为已安装解释器路径。

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

应用启动通过 FastAPI lifespan 自动创建目录、检查并执行迁移；显式 `init` 可提前完成同样操作。启动不会自动插入演示数据。后台分析执行器取得单实例锁后识别上次中断的运行记录；已明确创建并留在 queued 的任务会继续执行，失败或 interrupted 任务不自动重发。没有队列任务时，单纯启动不调用模型。

随后在 `web1028/` 按原方式运行 `npm.cmd run dev`。访问 `http://127.0.0.1:5188/api/health` 会转发到 Python；Python 直连健康检查为 `http://127.0.0.1:8000/api/health`，接口文档位于 `/docs`。现有生产页面服务 `npm.cmd start` 也支持相同健康检查转发。

公开健康检查只返回数据库连通状态及迁移版本，不返回本地路径、记录或密钥。页面服务还将 `/api/resources/*` 流式转发到 Python，Python 携带会话 Cookie 查询现有 Node 登录服务，取得真实教师身份。已有 Node 登录尚未迁移为 Python；其他业务 API 不会自动转发。页面服务和业务服务均默认只绑定本机。

## 路径配置

```powershell
$env:DATABASE_PATH = '.runtime/platform.sqlite3'
```

相对路径始终相对仓库根目录，绝对路径直接使用。未配置使用上述默认值。`.runtime/resources/raw/`、`published/`、`logs/` 始终相对仓库根目录，不跟随数据库覆盖位置移动。

FastAPI 启动时读取 `backend/.env`，不覆盖已经设置的进程环境变量。先复制 `backend/.env.example` 为 `backend/.env`，手动填写 OSS 密钥。CLI 数据库命令仍只读取启动环境，不自动加载 `.env`；覆盖 CLI 数据库位置时请设置 `DATABASE_PATH`。页面服务可使用 `BACKEND_URL` 覆盖转发地址，默认 `http://127.0.0.1:8000`。

## 教师视频上传

配置、页面操作和恢复规则见 [平台视频上传与 OSS 接入说明](../docs/wzq/平台视频上传与OSS接入说明1031.md)。正常启动两个服务后，在 `http://127.0.0.1:5188/` 使用教师账号登录，进入“视频理解”。选文件并上传不会调用模型。

原始媒体使用 PyAV 读取容器、时长、音轨及首个可解码音视频帧，不依赖单独安装 ffprobe，不做转码，也不声称完成全片内容质量校验。上传默认上限 100 MiB、60 分钟。重复文件按 SHA-256 提示并停止，不覆盖旧记录。OSS 成功后登记有限重试，失败在 `pending/` 保留独立恢复信息，恢复不重复 PUT；用户明确放弃且数据库确认未登记后才核对对象归属并尝试删除。

## 初始化、迁移与演示数据

```powershell
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m backend.app.db check
backend/.venv/Scripts/python.exe -m backend.app.db seed-demo
backend/.venv/Scripts/python.exe -m backend.app.db seed-candidates
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v
```

四张业务表为 `videos`、`analysis_tasks`、`model_calls`、`video_results`；另有内部迁移登记表 `schema_migrations`。`migrations/0001_resources.sql` 定义字段、外键、状态、条件唯一索引及正式资源冻结约束。

第四步增加 `0002_test_knowledge_candidates.sql` 和辅助表 `resource_knowledge_candidates`。`seed-candidates` 幂等导入 18 个逆矩阵测试候选，来源为 `test_fixture`，不会创建正式课程知识点或视频。页面需显式选择该池；默认无知识点候选。固定标签存 JSON、提示词单独保存；每个任务冻结完整候选、提示词与参数快照。详情见 [后台分析接入说明](../docs/wzq/后台分析任务与结果校验接入说明1031.md)。

迁移在短事务内串行执行，重复启动不清空数据；已执行迁移的内容有哈希检查。后续修改新增编号 SQL，不能修改已经应用到数据库的旧迁移。迁移文件只能包含 DDL/DML，不嵌套 BEGIN/COMMIT 或执行非事务 PRAGMA。失败整体回滚，不能留下“建了一半却未登记”的结构。

`seed-demo` 幂等插入一条明确标识为不可播放、未上传的演示视频，仅供数据库开发验证，不插入正式发布或模型成功记录，不调用 OSS，不创建真实媒体文件。重复运行不覆盖用户修改。不需要演示数据时只运行 `init`。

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
