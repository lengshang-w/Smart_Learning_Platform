# 终期汇报演示数据库 · 2026-12-04

本目录保存汇报电脑上 `.runtime/platform.sqlite3` 的完整副本。复制时分支为 `feature/complete-demo`，HEAD 为 `a7b59ef`。建议用《线性代数C》展示教师课程画像，用原课程展示学生画像和既有学习路径。

## 从副本启动

首次运行请按[项目启动说明](../../../README.md)安装依赖。在仓库根目录打开 PowerShell，先停止本机正在运行的平台，再执行：

```powershell
conda activate learning
$demoDir = '.runtime/final_demo_20261204'
New-Item -ItemType Directory -Force -Path $demoDir | Out-Null
$env:DATABASE_PATH = "$demoDir/platform.sqlite3"
if (!(Test-Path -LiteralPath $env:DATABASE_PATH)) {
    Copy-Item -LiteralPath 'backend/data/final_demo_20261204/platform.sqlite3' -Destination $env:DATABASE_PATH -ErrorAction Stop
}
python main.py
```

打开 <http://127.0.0.1:8000/>。后续启动会保留试用进度。结束时按 Ctrl+C 并关闭该终端。查看画像和测验记录可直接使用数据库；播放视频和下载文档还需要配置 OSS 读取权限。

## 演示账号与页面

| 登录账号 | 建议查看 |
|---|---|
| 教师 `teacher_c / Teacher123!` | 打开「课程画像」，选择《线性代数C》（发布版本 1）。该课程有 10 名有效成员、5 次有效测验提交，适合按课程、章和小节查看参与情况、测验统计与学生明细。 |
| 学生 `student_c1 / Student123!` | 从「我的课程」进入《线性代数C》，查看小节资源及该生的学习情况。 |
| 教师 `teacher / Teacher123!`、学生 `student / Student123!` | 查看原课程《线性代数与空间解析几何》（发布版本 12）。原课程有 1 名有效成员、1 次有效测验提交；学生端可查看既有画像与学习路径。 |

## 与 12 月 2 日快照的差异

| 全库记录 | 12 月 2 日 | 12 月 4 日 |
|---|---:|---:|
| 课程 | 3 | 4 |
| 用户 | 4 | 15 |
| 课程成员关系 | 1 | 11 |
| 学习会话 | 30 | 47 |
| 视频进度记录 | 4 | 21 |
| 学习完成记录 | 3 | 16 |
| 测验作答 | 1 | 6 |

## 文件核验与提交

复制时主库与副本的 SHA-256 相同，为 `C9B5D39778084F4544EB8541925AB7DDA38B0A7483DD93B37B00D753D629F115`。SQLite 完整性检查通过，外键检查返回零条异常。可使用 `Get-FileHash backend/data/final_demo_20261204/platform.sqlite3` 复核。

快照含组内演示账号哈希与学习记录。准备提交时，在仓库根目录执行：

```powershell
git add -- backend/data/final_demo_20261204/README.md
git add -f -- backend/data/final_demo_20261204/platform.sqlite3
```
