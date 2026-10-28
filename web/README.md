# web · 学生端前端

Vue 3 + Vite + Element Plus + ECharts，4 个核心页面，数据全走本地 mock。

## 命令

```bash
pnpm install
pnpm dev        # http://127.0.0.1:5188
pnpm build      # 产物在 dist/
```

Node 18+。`pnpm-workspace.yaml` 里 `nodeLinker: hoisted` 是为了绕开 Windows 下 pnpm 软链在 Node ESM 里的解析问题；`allowBuilds: esbuild` 允许 esbuild 的安装脚本。

## 结构

```
src/
  api/index.js       # 唯一的接口层：USE_MOCK 开关，接后端只改这里
  mock/data.js       # 演示数据，字段与 docs/学生端接口契约.md 一致
  router.js          # 4 个页面 + 占位页
  App.vue            # 侧边栏 + 顶栏布局
  views/
    HomeView.vue     # 今日学习
    PathView.vue     # 个性化路径（含智能体协作过程）
    CourseView.vue   # 课程内容（播放打点 / 笔记 / 测验 / 助教）
    TwinView.vue     # 学生画像（雷达 / 趋势 / 证据链）
```

## 改数据的入口

- 换学生、换课程：`src/mock/data.js` 顶部的 `student` / `course`
- 换路径：`learningPath.nodes`，`trace` 决定右侧协作过程的动画节奏
- 换画像：`twin.radar` / `twin.trend` / `twin.evidences`

## 接后端

1. `src/api/index.js` 里把 `USE_MOCK` 改成 `false`；
2. 设 `VITE_API_BASE`（默认 `http://127.0.0.1:8000`）；
3. 每个方法上方已标注对应的 `GET/POST` 路径，字段见 `docs/学生端接口契约.md`。
