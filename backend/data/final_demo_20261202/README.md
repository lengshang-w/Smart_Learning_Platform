# 终期汇报演示数据库 · 2026-12-02

本目录的 `platform.sqlite3` 是汇报电脑上运行库的完整副本，供组员检查学生端和教师课程画像能否支撑现场演示。复制时仓库 HEAD 为 `741e004`，已发布课程为《线性代数与空间解析几何》（版本 12）。该副本可直接启动，无需先导入旧版线性代数演示包。

## 从副本启动

在仓库根目录打开 PowerShell。首次安装按[项目启动说明](../../../README.md)配置环境。若本机平台正在运行，先按 Ctrl+C 停止。

```powershell
conda activate learning
$demoDir = '.runtime/final_demo_20261202'
New-Item -ItemType Directory -Force -Path $demoDir | Out-Null
$env:DATABASE_PATH = "$demoDir/platform.sqlite3"
if (!(Test-Path -LiteralPath $env:DATABASE_PATH)) {
    Copy-Item -LiteralPath 'backend/data/final_demo_20261202/platform.sqlite3' -Destination $env:DATABASE_PATH -ErrorAction Stop
}
python main.py
```

打开 <http://127.0.0.1:8000/>。首次运行会创建独立练习库，后续启动沿用上次的试用进度。试用结束按 Ctrl+C，关闭该终端即可恢复原有环境设置。

## 建议检查的页面

| 登录角色与演示账号 | 页面与核对重点 |
|---|---|
| 学生 · `student / Student123!` | 在「我的课程」进入《线性代数与空间解析几何》，查看小节资源、观看进度和测验记录。再查看学生画像和个性化学习路径，判断哪些指标有依据、哪项任务适合现场展示。 |
| 教师 · `teacher / Teacher123!` | 打开「课程画像」，选择同一门课程，依次查看课程、章、小节的参与情况、学习进度与学生明细。当前课程仅有一名有效成员，适合展示逐层查看过程。若要讲学生之间的差异，需要补充第二名有不同学习记录的成员。 |

查看上述数据库记录无需调用模型。实际播放视频或下载 PDF 还需要原文件在 OSS 中可用，并在本机配置有读取权限的 OSS 凭据。此目录仅提供数据库和说明；检查盘上的正式视频 JSON 或运行智能助手时，还需准备相应资源和环境。

## 快照核验与提交

快照与原库复制时的 SHA-256 相同，值为 `E2ED3551B462370E83C31A101CAD5A4463EB35FCE1B2C84B3A4F218441BE1ADF`。SQLite 完整性检查通过，外键检查返回零条异常。

仓库默认忽略 `*.sqlite3`。在目标分支准备提交时，从仓库根目录执行以下两行，只暂存这个快照及其说明。数据库含本地账号哈希与学习记录，供组内使用。

```powershell
git add -- backend/data/final_demo_20261202/README.md
git add -f -- backend/data/final_demo_20261202/platform.sqlite3
```
