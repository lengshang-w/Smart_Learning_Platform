# 平台业务后端：数据库基础

Python 3.10+、FastAPI、SQLite 3.37+（需要 STRICT 表及 JSON 函数）。业务后端位于 `backend/`，统一入口为 `backend.app.main:app`。本次实现数据库基础，不执行 OSS 上传、模型调用、任务调度、启动时中断恢复或正式 JSON 发布。

## 首次安装与启动

以下命令从仓库根目录运行。使用真实 Python 解释器；如果 `python` 是 WindowsApps 占位程序，请替换为已安装解释器路径。

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

应用启动通过 FastAPI lifespan 自动创建目录、检查并执行迁移；显式 `init` 可提前完成同样操作。单独启动业务后端不要求启动 Vue 页面。启动不会自动插入演示数据，不自动修改运行中任务状态，不调用付费服务。

随后在 `web1028/` 按原方式运行 `npm.cmd run dev`。访问 `http://127.0.0.1:5188/api/health` 会转发到 Python；Python 直连健康检查为 `http://127.0.0.1:8000/api/health`，接口文档位于 `/docs`。现有生产页面服务 `npm.cmd start` 也支持相同健康检查转发。

当前只接入公开的健康检查，返回数据库连通状态及迁移版本，不返回本地路径、记录或密钥。已有 Node 登录暂时保留，未在此步骤迁移为 Python；业务模块的用户身份接入仍待实现，不得认为未来所有 `/api/*` 已自动转发或完成认证。页面服务和业务服务均默认只绑定本机。

## 路径配置

```powershell
$env:DATABASE_PATH = '.runtime/platform.sqlite3'
```

相对路径始终相对仓库根目录，绝对路径直接使用。未配置使用上述默认值。`.runtime/resources/raw/`、`published/`、`logs/` 始终相对仓库根目录，不跟随数据库覆盖位置移动。

`backend/.env.example` 仅为配置示例，应用不自动读取 `.env`；通过启动环境传入配置。页面服务可使用 `BACKEND_URL` 覆盖转发地址，默认 `http://127.0.0.1:8000`。

## 初始化、迁移与演示数据

```powershell
backend/.venv/Scripts/python.exe -m backend.app.db init
backend/.venv/Scripts/python.exe -m backend.app.db check
backend/.venv/Scripts/python.exe -m backend.app.db seed-demo
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v
```

四张业务表为 `videos`、`analysis_tasks`、`model_calls`、`video_results`；另有内部迁移登记表 `schema_migrations`。`migrations/0001_resources.sql` 定义字段、外键、状态、条件唯一索引及正式资源冻结约束。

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

`utc_now()` 位于 `backend.app.core.database`，生成固定毫秒精度 UTC 时间。所有连接开启外键、忙等待和 FULL 同步，初始化启用 WAL。JSON 字段在库层检查为合法对象，整数列采用 STRICT 及 CHECK；片段字段、标签、时间范围及身份等语义校验由后续资源服务实现。

复合外键保证结果关联到同一视频、任务及来源调用。触发器防止跳过 publishing、覆盖冻结内容、无结果却标分析成功、在发布中或发布后重开分析任务。草稿 `revision` 只作当前修订计数，不实现历史版本；`previous_task_id` 默认 NULL，`published_revision` 发布完成时必须等于 `revision`。

后续服务仍需负责：任务状态转换、调用序号事务分配、JSON 业务校验、片段 ID 全局生成、文件写入与恢复、当前用户和权限，以及 SQL 未覆盖的不可变规则。不要把数据库约束测试视为视频流程已实现。

本阶段先使用单个 Uvicorn worker。开发热重载和服务多实例启动不能当成任务执行器；任务恢复将在调度模块中设计。
