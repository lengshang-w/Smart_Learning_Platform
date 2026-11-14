# 智学平台前端框架

日常运行推荐在仓库根目录执行 `python main.py`，再双击根目录的 `index.html`；环境配置见根目录 README。下文的 `pnpm dev` 用于需要热更新的前端开发。

2026-11-01 业务增量：学生首页、正式播放器、学生画像与证据已使用真实 FastAPI 学情接口；教师学生列表及画像复用同一份数据。课程组织、资源中心和个性化路径仍待接入。接口与验证见 [A 学习留痕与画像交接](../docs/zrj/A学习留痕与画像交接_20261101.md)。

2026-10-28：在原有 Vue 3 + Vite 学生端项目上搭建全组共用框架，并增加可运行的本地统一登录。教学业务模块保持占位；身份在登录页选择并由服务端校验，工作区内不可直接切换。

## 启动与构建（2026-11-01 更新）

后端统一为 Python + FastAPI。在仓库根目录执行 `backend/.venv/Scripts/python.exe -m backend`；首次安装见 [根目录说明](../README.md)。然后在本目录执行：

```powershell
pnpm install --frozen-lockfile
pnpm dev    # 5188，/api 全部代理到 FastAPI 8000
pnpm test   # 仅前端路由、播放器及资源选择逻辑
pnpm build  # 输出 dist，供 Python 托管
```

生产预览只需在根目录运行 `backend/.venv/Scripts/python.exe -m backend`，访问 8000；构建必须先于服务启动。原 `pnpm start/preview` 和 `server/` Node 服务已移除。Vue 开发、构建仍使用 Node 工具链。

这是 HTTP 项目，请勿双击本目录的 Vue 源码入口 `index.html`；根目录同名文件是浏览器跳转入口，可直接打开。Python 不启动时登录和业务 API 均不可用。

## 当前内容

- 统一登录页选择学生、教师或管理员身份，输入匹配的账号密码后进入工作区；顶部只有当前用户与退出登录。
- 22 个工作区路由，加独立 `/login`：学生 10 个（含片段播放及 3 个后续入口）、教师 8 个（含不在侧栏显示的学生画像详情）、管理员 4 个。
- 未登录跳到登录页，跨角色地址回到本人工作区；刷新后通过服务端会话恢复，退出后会话失效。
- 统一侧栏、顶栏、面包屑、工作台、空状态、标签页、窄屏导航和 404。
- 学生六个首版页面位置保留；小节测验置于课程内容标签内并标为本周暂缓，片段播放从课程或资源页进入。
- B 的课程组织包含“课程资源绑定、班级与学生、知识点与必学项”。资源绑定区域预留完整课程—周—小节树和视频选择弹窗；班级维护与课程名单在同页接入。
- 教学查看预留学生列表和“查看画像”入口，详情路由为 `/teacher/students/:studentId/portrait`，不出现在侧栏，提供返回学生列表操作。列表未接入时可输入学生 ID 检查详情框架，不查询或创建学生。
- 课程画像默认展示原课程指标，班级画像暂缓；题库、题目资源及测验结果均标为本周暂缓。C 的视频审核仍保留原视频播放、片段时间、标注与审核确认区域。
- D 的智能助手已接入学生端，支持按账号隔离的浏览器对话历史、连续追问与推荐资源卡片，复用 `lxh_code/mycode` 原有逻辑；知识库维护暂放管理员端，仍为待确认的框架建议。教师可在课程资源绑定中进入小节测验并选择同类别题目、填写分值。接口及题库接入约定见[接入说明](../docs/智能助手与小节测验接入说明.md)。
- C 的“视频理解”已登记真实上传页面；其他尚未接入的发布、发送等按钮仍禁用，不展示虚构学习数据或成功结果。

## 后续在哪里写模块

```text
src/
  App.vue                 # 全组共用布局
  styles.css              # 全局样式与响应式布局
  config/platform.js      # 唯一的导航、路由元信息、占位区域配置
  router.js               # 生成路由，优先使用已注册的业务组件
  auth/                   # 登录 API、会话与角色路由策略
  components/             # 图标与空状态组件
  views/framework/        # 登录、工作台、通用占位页、404
  modules/
    student/index.js      # A：学生端
    teaching/index.js     # B：教师与管理员
    resources/index.js    # C：视频理解、题库、资源入库
    assistant/index.js    # D：智能助手、知识库
```

每位成员先在自己模块目录下新增组件，再在对应 `index.js` 中登记路由。例如：

```js
export const studentViews = {
  '/student/home': () => import('./views/HomeView.vue'),
}
```

未登记的页面继续显示框架；已登记的页面自动替换占位内容，共用侧栏和顶栏。路由键必须已经存在于 `config/platform.js`。新增页面先在配置中登记。业务组件使用 scoped 样式，避免影响其他模块。

B 的学生画像详情按路由模板登记，无需修改路由生成逻辑：

```js
export const teachingViews = {
  '/teacher/students/:studentId/portrait': () => import('./views/StudentPortraitView.vue'),
}
```

详情组件通过 `useRoute().params.studentId` 读取目标学生，复用 A 的画像和证据组件。目标学生的数据范围权限本周暂缓，现有登录与角色路由限制保留。本次仅调整接入位置，未实现学生查询、画像计算、班级维护或视频绑定业务。

原 `src/views` 下的学生页面、`src/api` 和 `src/mock` 未删除，当前路由不加载它们。恢复旧页面时需要一起审查旧样式、Element Plus 注册和 mock 行为；不要直接将旧演示当作真实后端能力。

## 登录与演示账号

登录页可展开“本地演示账号”。学生：`student / Student123!`；教师：`teacher / Teacher123!`；管理员：`admin / Admin123!`。选择身份并不能给账号增加权限，账号密码和身份必须同时匹配。

账号、会话、限流和身份检查统一位于 `backend/app/core/auth.py`，接口位于 `backend/app/auth_routes.py`；Vue 的 `src/auth/` 接口路径不变。账号哈希存 SQLite `auth_users`，会话在 Python 内存中保留 8 小时，重启后失效。

首次启动空账号表时优先导入本仓库 `web1028/.runtime/auth/users.json` 或 `.runtime/auth/users.json` 的旧哈希；没有旧文件时创建原三类演示账号。不会自动读取旧仓库或兄弟文件夹，详见 [迁移说明](../docs/FastAPI框架迁移说明_20261101.md)。

## Python 业务后端与 AI 接入

2026-11-01：A 已注册 `/student/player`，支持按正式视频或全局片段 ID 播放、片段定位、刷新地址保留位置及错误重试。实际组件在 `src/modules/student/`，绕过旧 mock。学习留痕、课程树与历史进度仍预留，详见 [学生正式视频播放接入](../docs/zrj/A学生正式视频播放接入_20261101.md)。

所有 `/api/*` 由 FastAPI 注册和鉴权，Vite 只提供开发转发。构建后由 Python 直接托管 `dist/` 和 API，不需要 Node 服务，也不再反向请求 Node 会话接口。

C 的上传、OSS、模型分析、审核发布与正式播放接口保留；见 [后端说明](../backend/README.md)。业务资源与模型配置仍在 `backend/.env`，登录和空框架启动不需要模型密钥。A/B/D 未接入的功能继续显示占位，旧 `src/api` 的 mock 不是统一框架的真实接口。

## 备份

`_backup/20261028_框架调整前/原学生端源码.zip` 包含改动前的 src、public、入口文件、package.json、Vite 配置和 README。旧 quiz-selftest.html 已移入同目录，不在当前公开静态资源中。

## 验证与限制

本次验证记录统一见 [框架迁移说明](../docs/FastAPI框架迁移说明_20261101.md)。后端测试覆盖登录、会话与真实角色限制；前端测试覆盖路由策略和已有视频组件逻辑。业务模型和 OSS 测试使用替身，不能当作真实外部调用成功的证据。

克隆的是全组仓库，Vue 命令须在 `web1028/` 执行；根目录不是前端目录。GitHub Pages 不能提供 Python 登录与业务服务。
