# 智学 · 智能学习平台

2026-11-24：教师“更新知识库”已接入完整增量更新，PDF 默认本地保存，知识库与助手统一使用正式知识点，回答展示 PDF/章节参考资料。见[知识库更新与知识点约束](docs/lxh/知识库更新与知识点约束1124.md)。

2026-11-16 学生端更新：正式测验、真实薄弱点、习惯预算、今日安排、截止提醒、测验画像和教师课程学情接口已接入。启动与新增迁移、接口分工、验证及限制见 [第五周更新总览与组员接入](docs/zrj/第五周更新总览与组员接入_20261116.md)。

全组共用框架：**Vue 3 + Vite 前端、Python + FastAPI 后端、SQLite 数据库**。

第四周 A 端材料（截至 2026-11-10）：[工作总结](docs/zrj/第四周A端工作总结_20261110.md) · [文档索引与交接](docs/zrj/第四周A端文档索引与交接_20261110.md)。汇总当前章目录、成员生命周期、画像及完成率实现，区分早期阶段记录和后续待办。

2026-11-09：A 的 7 张目标表已接入 `0008_a_target_tables`，账号、学习事实、续播、画像和两端课程进度已适配。已有数据库升级前先停止旧服务、演练迁移；操作、历史数据兼容规则及回滚说明见 [A 七表迁移说明](docs/zrj/A七表迁移说明_20261109.md)。B/C 的统一目标表迁移仍需单独协作。

当前交接入口：[工作交接文档（2026-11-01）](docs/_backup/工作交接文档_20261101.md) · [更新说明（2026-11-01）](docs/_backup/更新说明_20261101.md)。包含启动方式、已验证范围和下一步任务；当前 Git 状态以实际仓库为准。
2026-11-01 已将原 Node 登录、会话及生产页面服务迁移到 Python。Node 仅用于 Vue 开发、构建和前端测试；构建后只运行 Python 即可提供整个站点。

## 当前目录与范围

| 目录 | 用途 |
|---|---|
| `main.py` / `index.html` | 根目录统一启动入口 / 浏览器快捷入口 |
| `environment.yml` | 平台前后端、智能助手和知识库构建的完整 Conda 环境 |
| `web1028/` | 当前三端 Vue 框架及 C 视频资源界面 |
| `backend/` | 唯一业务服务：登录、角色鉴权、数据库、视频上传/分析/审核/播放、静态页面 |
| `docs/` | 全组需求、第三周分工、接口与迁移说明 |
| `web/` | 早期学生端 mock 原型，保留参考，不是当前运行入口 |

C 的视频接口已在仓库实现；实际 OSS 和模型调用依赖本机配置。A 已接入视频留痕、续播、首页、画像和教师学情读取；B 已提供课程组织、正式绑定与知识点映射。学生智能助手已复用 `lxh_code/mycode` 的双库 RAG，教师小节测验已接入 C 的正式题库，支持查看、同类别选题与分值配置，见[智能助手与小节测验接入说明](docs/智能助手与小节测验接入说明.md)。教师在「新建题目」确认入库后，题目即可用于同类别的小节测验。

后续增量（2026-11-01）：A 的正式播放器已接入 SQLite 学习证据、历史位置恢复、主动完成、学生画像与证据详情。教师入口复用同一画像；未接入的数据按缺失状态展示。最新接口、B 适配点及验证边界见 [A 学习留痕与画像交接](docs/zrj/A学习留痕与画像交接_20261101.md)；原播放器基础见 [学生播放接入说明](docs/zrj/A学生正式视频播放接入_20261101.md)。

## 统一入口（推荐，仓库根目录）

首次配置完整环境（保留原助手环境名称 `learning`，需先安装 Conda）：

```powershell
conda env create -f environment.yml
conda activate learning
python main.py
```

如果已经按 `lxh_code/mycode/environment.yml` 创建了 `learning` 环境，第一条改为
`conda env update -n learning -f environment.yml`，然后激活并启动。请在仓库根目录执行环境命令，以便解析 requirements 的相对路径。

保持终端开启，双击根目录 `index.html`，或访问 `http://127.0.0.1:8000/`。
`main.py` 在首次运行或前端源码、配置更新后自动安装锁定的前端依赖并构建，随后启动原 FastAPI 应用；页面和 API 共用 8000 端口。首次构建需要网络，之后构建产物未过期时不运行 Node 工具。
根目录 `index.html` 是跳转入口，每次打开会使用新的启动地址，避免恢复上一次的旧页面；实际 Vue 应用仍在 `web1028/`，由 Python 服务提供页面。
启动时按源码与构建文件的内容指纹检查更新，缺少页面文件或内容不一致时自动重新构建，不依赖文件修改时间。HTML 入口始终返回当前内容，不使用旧的条件缓存响应。

可选参数：`python main.py --build` 强制构建；`--skip-build` 使用已有构建或只运行 API；`--port 8001` 更换端口（此时直接访问对应 URL，根目录 HTML 固定跳转到 8000）。
按 `Ctrl+C` 停止服务。构建完成的部署环境可用 `--skip-build` 省去 Node 工具链；没有构建产物时，API 可用，根页面提示尚未构建。

`environment.yml` 引用现有 requirements，覆盖后端、助手和 MinerU 教材解析依赖；前端业务依赖由 pnpm 锁文件管理。完整环境含 PyTorch 和解析工具，安装量较大；CUDA 版本未强制绑定，已有 GPU 环境更新前请核对自己的 PyTorch 安装需求。环境文件不包含云服务密钥或模型权重；智能助手已接入统一 Python 服务，首次提问时加载，无需另开助手服务。

数据库首次启动自动创建 `.runtime/platform.sqlite3` 并执行迁移，无需手动安装 SQLite 服务。真实上传、视频分析需另行将 `backend/.env.example` 复制为 `backend/.env` 并填写 OSS、模型配置；已有配置无需覆盖。

## 前端热更新开发（Windows PowerShell，仓库根目录）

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

2026-11-10 更新：[课程成员生命周期](docs/zrj/课程成员生命周期_20261110.md)：撤回申请、退出、移除与重新加入，含 0010 成员表迁移和学习会话隔离说明。

2026-11-10 更新：[章目录、section_videos、完成率与 C 正式知识点对接](docs/zrj/A章目录与正式知识点对接_20261110.md)，含迁移方式、兼容字段及待 B/C 完成的范围。

```powershell
backend/.venv/Scripts/python.exe -m unittest discover -s backend/tests -v
pnpm --dir web1028 test
pnpm --dir web1028 build
```

启动、旧账号迁移、三端接口约定、AI 能力边界与验证记录见 [FastAPI 框架迁移说明](docs/FastAPI框架迁移说明_20261101.md)。[后端说明](backend/README.md)包含 OSS、模型与数据库配置。
