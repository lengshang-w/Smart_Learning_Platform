# 智学 · 智能学习平台

全组共用框架：**Vue 3 + Vite 前端、Python + FastAPI 后端、SQLite 数据库**。

当前交接入口：[工作交接文档（2026-11-01）](docs/_backup/工作交接文档_20261101.md) · [更新说明（2026-11-01）](docs/_backup/更新说明_20261101.md)。包含启动方式、已验证范围和下一步任务；当前 Git 状态以实际仓库为准。
2026-11-01 已将原 Node 登录、会话及生产页面服务迁移到 Python。Node 仅用于 Vue 开发、构建和前端测试；构建后只运行 Python 即可提供整个站点。

## 当前目录与范围

| 目录 | 用途 |
|---|---|
| `web1028/` | 当前三端 Vue 框架及 C 视频资源界面 |
| `backend/` | 唯一业务服务：登录、角色鉴权、数据库、视频上传/分析/审核/播放、静态页面 |
| `docs/` | 全组需求、第三周分工、接口与迁移说明 |
| `web/` | 早期学生端 mock 原型，保留参考，不是当前运行入口 |

C 的视频接口已在仓库实现；实际 OSS 和模型调用依赖本机配置。A 已接入视频留痕、续播、首页、画像和教师学情读取；B 课程组织、正式绑定与知识点映射、D 助手/RAG 仍待对接。

后续增量（2026-11-01）：A 的正式播放器已接入 SQLite 学习证据、历史位置恢复、主动完成、学生画像与证据详情。教师入口复用同一画像；未接入的数据按缺失状态展示。最新接口、B 适配点及验证边界见 [A 学习留痕与画像交接](docs/zrj/A学习留痕与画像交接_20261101.md)；原播放器基础见 [学生播放接入说明](docs/zrj/A学生正式视频播放接入_20261101.md)。

## 开发运行（Windows PowerShell，仓库根目录）

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m backend
```

另一个终端：

```powershell
cd web1028
pnpm install --frozen-lockfile
pnpm dev
```

访问 `http://127.0.0.1:5188/`；Vite 将 `/api/*` 转发到 Python 的 8000 端口。后端不启动时登录不可用。后端文档：`http://127.0.0.1:8000/docs`。

## 构建后仅用 Python 运行

```powershell
# 仓库根目录，首次先安装 web1028 的依赖
pnpm --dir web1028 build
backend/.venv/Scripts/python.exe -m backend --port 8000
```

访问 `http://127.0.0.1:8000/`。可用 `--port 5188` 保持旧访问地址，但需先停止占用该端口的旧服务/Vite。构建产物须在 Python 启动前生成。`npm start` / `pnpm preview` 的旧 Node 启动方式已删除。

演示账号：学生 `student / Student123!`、教师 `teacher / Teacher123!`、管理员 `admin / Admin123!`。角色必须与账号匹配。账号哈希存入 `.runtime/platform.sqlite3`；会话有效期 8 小时，重启后重新登录。仅供本地演示。

## 验证

```powershell
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v
pnpm --dir web1028 test
pnpm --dir web1028 build
```

启动、旧账号迁移、三端接口约定、AI 能力边界与验证记录见 [FastAPI 框架迁移说明](docs/FastAPI框架迁移说明_20261101.md)。[后端说明](backend/README.md)包含 OSS、模型与数据库配置。
