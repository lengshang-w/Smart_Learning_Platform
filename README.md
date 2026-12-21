# 智学 · 智能学习平台

智学将教学长视频整理为可定位的片段，支持教师审核、课程组织与发布，以及学生学习、测验、画像和学习路径。智能助手结合教材知识库与正式视频片段回答学生提问。平台使用 Vue 3、FastAPI 和 SQLite。

## 在新电脑上运行演示

以下步骤以 Windows PowerShell 为例。先安装 Conda（如 Miniforge 或 Miniconda），在能运行 `conda` 的终端中操作。首次安装依赖、构建前端和下载模型需要联网。SQLite 随 Python 提供。

### 1. 获取源码并安装环境

**方式一：从 U 盘解压。** 将压缩包完整解压到本地可写目录，找到同时包含 `main.py`、`environment.yml`、`backend` 和 `web1028` 的文件夹，在该文件夹打开 PowerShell。此方式无需安装 Git。

**方式二：通过 Git 克隆。** 安装 Git 后，在提交分支已推送到远程仓库的情况下执行以下命令。

```powershell
git clone --branch feature/final-submission --single-branch https://github.com/lengshang-w/Smart_Learning_Platform.git
Set-Location Smart_Learning_Platform
```

**两种方式均从此处继续。** 在源码根目录创建并激活环境。

```powershell
conda env create -f environment.yml
conda activate learning
```

请在仓库根目录执行后续命令。如果已有名为 `learning` 的环境，可运行 `conda env update -n learning -f environment.yml` 再激活。环境包含 Python 3.12、Node.js、pnpm、后端、智能助手和 MinerU。首次启动由 `main.py` 按 pnpm 锁文件安装并构建前端。

### 2. 恢复演示数据和知识库

在新解压或克隆的源码根目录执行一次。

```powershell
$demo = 'backend/data/final_demo_20261207'
Expand-Archive -LiteralPath "$demo/platform_snapshot.zip" -DestinationPath .
Expand-Archive -LiteralPath "$demo/knowledge_snapshot.zip" -DestinationPath .
```

| 文件 | 恢复内容 |
| --- | --- |
| [平台数据快照](backend/data/final_demo_20261207/platform_snapshot.zip) | 演示 SQLite 数据库、6 份正式视频发布 JSON 和 3 份可在平台下载的本地 PDF |
| [知识库快照](backend/data/final_demo_20261207/knowledge_snapshot.zip) | 606 个知识段、64 个正式知识点、教材来源和页码、7 份 PDF 缓存及增量更新状态 |
| [助手视频资源](backend/data/final_demo_20261207/published-videos.json) | 6 个视频的 29 个正式片段。助手配置模板直接读取此文件 |

两个压缩包都附有文件哈希清单。平台数据库解压至 `.runtime/final_demo_20261207/platform.sqlite3`，试用期间的操作写入这个文件。再次启动时沿用已恢复的数据即可。两份快照配套使用。已有本地数据时，请在另一份新解压或克隆的源码中恢复，避免覆盖现有记录。

### 3. 配置自己的百炼 API Key

```powershell
if (!(Test-Path -LiteralPath 'backend/.env')) {
    Copy-Item -LiteralPath 'backend/.env.example' -Destination 'backend/.env'
}
if (!(Test-Path -LiteralPath 'lxh_code/mycode/config.py')) {
    Copy-Item -LiteralPath 'lxh_code/mycode/config.example.py' -Destination 'lxh_code/mycode/config.py'
}
```

编辑 `backend/.env` 中的以下字段。

```dotenv
DATABASE_PATH=.runtime/final_demo_20261207/platform.sqlite3
DOCUMENT_STORAGE=local
OSS_ACCESS_KEY_ID=
OSS_ACCESS_KEY_SECRET=
DASHSCOPE_API_KEY=
DASHSCOPE_BASE_URL=
```

| 配置 | 用途 |
| --- | --- |
| `DATABASE_PATH` | 指向解压后的演示 SQLite 数据库。 |
| `DOCUMENT_STORAGE=local` | 将新上传的 PDF 保存在本机；设为 `oss` 时使用对象存储。 |
| `OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET` | 阿里云 OSS 的访问标识和密钥，用于播放 OSS 视频、上传视频和下载历史 OSS 文档。按本指南验收时留空。 |
| `DASHSCOPE_API_KEY` | 你自己的百炼 API Key，用于调用助手的聊天模型。助手默认使用 `qwen3.8-flash`。 |
| `DASHSCOPE_BASE_URL` | 百炼控制台提供的 OpenAI 兼容地址，以 `/compatible-mode/v1` 结尾。使用与 API Key 对应的地域和业务空间地址。 |

平台启动时加载 `backend/.env`。若终端已设置同名环境变量，以终端的值为准。课程、测验和画像页面可以先在百炼配置留空的情况下验收。[百炼 OpenAI 兼容接口说明](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)

### 4. 下载模型并启动

助手问答依赖两个模型。本地 **嵌入模型（Embedding）** 将知识点名称、视频片段描述和从学生问题提取的查询转换为向量，用来检索相关教材段落和视频片段。百炼聊天模型根据检索结果生成回答。恢复知识库快照后可以复用教材正文，问答时仍需要能加载本地嵌入模型。

```powershell
python lxh_code/mycode/main.py --download-only
python main.py
```

下载命令会将 `Qwen/Qwen3-Embedding-0.6B` 保存到 `lxh_code/mycode/models/`，权重约 1.2 GB，CPU 也可运行。跳过预下载时，首次提问会自动下载模型并生成检索向量，完成后才能回答。连接 Hugging Face 失败时，检查网络，或在 `lxh_code/mycode/config.py` 中设置可访问的兼容 `hf_endpoint`。首次解析新增 PDF 时，MinerU 还会准备本地解析模型。[Embedding 模型页](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)

保持终端运行，浏览器打开 <http://127.0.0.1:8000/>，或双击仓库根目录的 `index.html`。可通过 <http://127.0.0.1:8000/api/health> 检查后端。若端口被占用，可用 `python main.py --port 8001` 并在浏览器直接访问相应端口。按 Ctrl+C 停止。

## 验收示例

| 登录角色 | 演示账号 | 建议页面和操作 |
| --- | --- | --- |
| 学生 | `student / Student123!` | 从「我的课程」进入《线性代数与空间解析几何》，查看已有学习记录、学生画像和学习路径。 |
| 学生 | `student_c11 / Student123!` | 以林知远的身份进入《线性代数C》，查看学习画像、探究记录和个性化学习路径。 |
| 教师 | `teacher_c / Teacher123!` | 打开「课程画像」，选择《线性代数C》，核对 11 名在课学生及各小节的测验情况。 |
| 教师 | `teacher / Teacher123!` | 在正式资源库选择线性代数类，浏览正式视频片段，检验《线性代数1》《线性代数2》《线性代数8》的本地 PDF 下载，或上传新的本地 PDF。 |

### 《线性代数C》验收步骤

1. **学生画像与测验**　以 `student_c11` 登录，在「我的学习画像」中查看雷达图和测验依据。对照三个小节的成绩，1.6「矩阵的转置」为 18/24，1.7「对称矩阵与反对称矩阵」为 9/18，2.8「用初等变换求逆矩阵」为 18/21。
2. **探究能力**　在当前画像中选择「探究深度」，点击「填写探究记录」，在「我的探究记录」中查看「从增广矩阵理解求逆过程」和「行变换为什么不改变方程组的解集」。展开「历史画像」，选择第 7 版，查看「探究深度」的评分依据。该版保存了两项探究任务的评分，便于在当前画像统计周期变化后复核。
3. **个性化学习路径**　进入学习路径，展开「查看历史排期」，比较 2026 年 12 月 10 日至 12 日的四版任务安排。原阶段目标的截止日期为 12 月 17 日，当前排期会随登录日期和学习进度变化。
4. **课程画像**　切换至 `teacher_c`，在《线性代数C》的课程画像中查看 2.8 小节。该小节有 6 名学生提交了有效测验，其中林知远的成绩为 18/21，可与学生端记录核对。

### 智能助手验收

使用任一演示学生账号打开智能助手，可以提问「为什么对增广矩阵做初等行变换能求出逆矩阵？能推荐一个讲解片段吗？」查看回答中的教材引用和片段推荐。两者应分别指向实际的教材章节和已发布视频片段。

**无 OSS 凭据时的验收范围**。课程和片段信息、既有学习与测验记录、本地 PDF 上传与下载均可验收。配置百炼并下载嵌入模型后，也可验收助手问答。播放视频或推荐片段、上传或重新理解 OSS 视频、下载 4 份历史 OSS PDF，需要对应的 OSS 访问权限。验收包里的 7 份 PDF 缓存可供更新知识库时核对原件。若追加新 PDF，可在教师端上传后点击「更新知识库」，新增内容会用使用者自己的百炼配置生成。

## 教材更新与片段检索

教师在对应课程类别上传并确认登记 PDF 后，点击「更新知识库」。平台依据 `documents` 登记清单同步原件并校验哈希，再由 MinerU 解析教材、提炼知识段并关联正式知识点。首次处理请预留模型下载时间。更新成功后，下次问答会重新加载助手。若同步失败，先检查原件是否可访问及哈希是否一致。

视频审核发布会生成单个视频的正式 JSON。助手从配置指定的 `published-videos.json` 汇总文件加载片段。增删或重新发布视频后，应同步该汇总文件并重新加载助手。更新教材不会同步视频片段。

## 本地开发与验证

### 本地开发与前端热更新

修改前端源码时，可以分别启动 FastAPI 后端和 Vite 开发服务器。Vite 会在保存前端代码后更新页面，并将 API 请求转发到本机 8000 端口。两个终端都在仓库根目录执行。

终端一运行后端。

```powershell
conda activate learning
python -m backend
```

终端二运行前端。依赖安装命令在首次开发或锁文件变更后执行。

```powershell
conda activate learning
pnpm --dir web1028 install --frozen-lockfile
pnpm --dir web1028 dev
```

打开 <http://127.0.0.1:5188/>。按上面的新机验收步骤运行时，仍使用统一入口 `python main.py`。

### 测试与构建

```powershell
New-Item -ItemType Directory -Force .runtime | Out-Null
python -m unittest discover -s backend/tests -v
Push-Location lxh_code
python -m unittest discover -s mycode/tests -v
Pop-Location
pnpm --dir web1028 install --frozen-lockfile
pnpm --dir web1028 test
pnpm --dir web1028 build
```
