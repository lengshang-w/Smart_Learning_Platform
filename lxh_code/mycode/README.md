# 智能学习助手：专业知识库＋资源库双 RAG

专业知识库增量更新入口为 `update.py`；单独构建入口为 `construct.py`。安装、三次模型处理、断点恢复和产物说明见 [CONSTRUCT.md](CONSTRUCT.md)。下文介绍双库问答入口 `main.py`。

在本目录放入新增 PDF 后执行：

```powershell
conda activate learning
python update.py
```

也可在仓库根目录运行 `python lxh_code/mycode/update.py`。程序扫描脚本所在目录，每份 PDF 的状态保存在同目录的 `<文件名>.pdf.knowledge.json`，记录文件哈希、是否已构建和入库知识 ID。已有 PDF 被跳过，新增或内容变化的 PDF 独立构建后合并进 `knowledge_base/knowledge.txt`，然后生成知识点向量。现有库通过来源和已归档 PDF 的哈希接管，无须重建。合并前自动备份；构建或向量生成失败时保留原知识库和未完成状态，重新运行可复用构建缓存。更新完成后重启已运行的平台后端。更新流程不读取或改写资源 JSON、资源向量。

默认读取现有 `knowledge_base/knowledge.txt` 和终期演示资源 JSON。直接使用现有知识库正文进行检索。

加载流程：读取知识点、正文与来源 → Qwen3 Embedding 仅编码知识点名称；不生成额外的图片或公式说明。资源库仍只嵌入五个指定字段。两个库均保存归一化向量，每次查询全量遍历计算余弦相似度，不构建 HNSW 索引。

提问流程：结合历史自由分解查询知识点 → 知识点与库内知识点匹配 → 取回命中知识点下全部知识段和来源 → 汇总知识并提炼学习需求 → 逐需求检索资源库 → 两库结果与原问题交给 Qwen → 返回含来源的解答与资源推荐 → 追加 `RAG.log`。每次完整问答通常调用三次聊天模型。构建与查询均不使用数据库 `knowledge_points` 表。

接口仍返回 `question`、`answer`、`recommendations`。回答以 `[knowledge_id]` 标注依据，并在末尾列出各引用的全部 PDF 与 `title` 原文；完整正文和来源同步保存在日志中。

## 1. 创建环境

在项目根目录执行：

```powershell
conda env create -f mycode/environment.yml
conda activate teaching-assistant
```

已有 Python 3.12 环境也可直接安装：

```powershell
python -m pip install -r mycode/requirements.txt
```

默认自动选择 CUDA（可用时）或 CPU。环境文件不强制绑定特定 CUDA 版本；如果需要 GPU，请根据本机驱动安装对应的 PyTorch 版本。

## 2. 修改集中配置

从 Git 仓库首次拉取后，先在项目根目录复制配置模板：

```powershell
Copy-Item mycode/config.example.py mycode/config.py
```

在 `config.py` 中填写自己的 API Key，或设置 `DASHSCOPE_API_KEY` 环境变量。模板不包含真实密钥，生成的 `config.py` 已被 Git 忽略；已有本地配置时无需再次复制。

所有配置均在 `config.py` 中，包括已填写的 API Key、服务地址、聊天模型、Embedding 模型、资源 JSON 路径、下载路径、缓存路径、批量大小和检索阈值。

默认聊天模型为 `qwen3.8-flash`，服务地址已使用百炼控制台提供的北京业务空间专属兼容接口。也支持通过 `DASHSCOPE_API_KEY` 和 `DASHSCOPE_BASE_URL` 覆盖凭证和地址。API Key 与接口地域必须对应；更换业务空间时，在 `BASE_URL` 中填写新空间控制台提供的完整 OpenAI 兼容地址，结尾为 `/compatible-mode/v1`，不要使用旁边的 Anthropic 地址。

`config.py` 含本地凭证，已加入本目录 `.gitignore`；分享代码时请先清除密钥。程序不会将密钥写入结果和日志。

默认资源为 [终期演示资源](../../backend/data/final_demo_20261207/published-videos.json)，含 6 个视频的 29 个片段。支持以下三种输入：

- 一个发布视频对象：`{"video_id":"...", "segments":[...]}`。
- 多个发布视频对象组成的数组。
- 独立资源分段对象组成的数组。

父对象的 `video_id` 可以由分段继承。要求每个分段包含唯一 `segment_id`、有效时间范围、标题、摘要和三个字符串数组。时长必须等于 `end_ms - start_ms`，单位均为毫秒。不从额外字段筛选发布状态，输入应为已审核发布、允许推荐的资源导出文件。

## 3. 运行

```powershell
python mycode/main.py
```

首次会下载 Embedding 模型并生成双库向量，然后进入交互提问模式。知识点向量生成不调用聊天或视觉模型。已有向量缓存会复用。输入 `exit`、`quit` 或 `退出` 结束。模型权重约需 1.2 GB，耗时取决于网络；CPU 也可执行向量化。

单次提问：

```powershell
python mycode/main.py --question "为什么AX=B与XA=B的解不一样？推荐相关讲解视频。"
```

分步检查：

```powershell
python mycode/main.py --download-only
python mycode/main.py --check-api
python mycode/main.py --embed-only
python mycode/main.py --embed-only --rebuild
python mycode/main.py --resources mycode/your_resources.json --question "如何用初等行变换求逆矩阵？"
```

可选另存最终结果（检索过程始终追加至 `mycode/RAG.log`）：

```powershell
python mycode/main.py -q "如何求逆矩阵？" --output mycode/answer.local.json
```

路径配置相对于 `config.py` 所在目录，不依赖启动位置。命令行 `--resources` 和 `--output` 则相对于当前工作目录。

### 网页聊天界面

在项目根目录、已安装上述依赖的环境中运行：

```powershell
python mycode/main.py --web
```

模型及向量缓存加载完成后，终端会显示网页地址。在浏览器打开 **http://127.0.0.1:8000** 即可提问；不要直接双击 `index.html`。按 `Ctrl+C` 停止服务。原来的 `python mycode/main.py` 命令行交互方式保持不变。

端口被占用时可改用 `python mycode/main.py --web --port 8001`，然后打开对应地址。也可配合 `--resources` 指定资源文件，或配合 `--rebuild` 重建缓存。

页面使用原生 HTML、CSS、JavaScript，无需前端构建工具或额外 Python Web 框架。提供新建/切换/删除会话、浏览器本地历史、连续追问、复制回答、失败重试、等待提示及推荐资源卡片；Enter 发送，Shift+Enter 换行。手机窄屏可从左上角展开历史会话。资源卡片展示标题、摘要、知识点、推荐原因、时间段及视频/片段 ID；当前资源数据没有可播放地址，因此不提供视频播放按钮。

问答接口为 `POST /api/chat`，JSON 请求包含 `question` 和可选 `history`（`role`、`content` 数组），返回现有的 `question`、`answer`、`recommendations`。问题最多 6000 字，每次追问传递最近 20 条有效历史消息（每条最多 6000 字）作为模型参考，检索仍使用本轮新生成的学习需求。回答完成后整段展示，当前不采用流式输出。模型在服务启动时加载一次，多个请求同时到达时会提示忙碌，避免重复占用模型。

会话保存在当前浏览器的 `localStorage`，刷新后可以恢复；更换浏览器、端口或清除网站数据后不会共享历史。服务器将每次问题、拆分、检索结果及回答写入 `mycode/RAG.log`；处理追问时会将本轮问题及上述历史发送给配置的大模型接口。服务仅监听本机 `127.0.0.1`，用于本地开发演示。

### 百炼网络排查

`--check-api` 会发送一条简短的真实请求，检查网络、密钥及聊天模型权限，不加载 Embedding 模型。如果已经进入 `mycode` 目录，执行 `python .\main.py --check-api`。

连接报错会显示实际失败阶段（需求分解或汇总回答）、目标主机和底层错误类型。`SSLEOFError` 表示 TLS 连接被中断；证书验证失败、DNS 解析失败及超时也会分别显示。系统代理可能影响 HTTPS 连接；如果确认需要直连，可在 `config.py` 中设置 `use_system_proxy=False`，仅改变本程序的连接方式，不修改系统代理，也不关闭证书验证。

如果修改配置后仍访问旧地址，请检查是否设置了 `DASHSCOPE_BASE_URL` 环境变量，该变量会覆盖配置文件里的默认地址。

## 4. 输出与检索策略

标准输出为 JSON：`question`、`answer` 和 `recommendations`。每条推荐包含：

```text
knowledge_points, start_ms, end_ms, duration_ms, title, summary,
teaching_roles, presentation_modes, video_id, vedio_id, segment_id
```

兼容需求中的 `vedio_id` 拼写，同时保留实际 JSON 的标准字段 `video_id`。模型负责解答和资源选择；推荐原因 `reason` 为可选字段。资源元数据从原始 JSON 回填，未知或重复的分段 ID 会触发重新生成，连续两次不合规则明确报错。

每个需求独立检索 `top_k` 条，过滤低于 `min_score` 的候选；各需求第一名优先进入上下文，其余按相似度补齐至 `max_candidates`，同一分段只出现一次。模型最终仍会判断资源是否适合，无匹配资源时允许返回空推荐。默认阈值 `0.45` 是启动值，余弦分数不是概率，需要用真实问题验证并调整。

`cache/` 保存资源向量 `.npz` 和人工可读的 `embedding_texts.json`；资源内容、模型标识、版本或嵌入配置变化会生成新缓存。查询时全量遍历向量并计算余弦相似度，分别进行 Top-K 和阈值过滤。模型文件在 `models/` 下。若手动替换模型权重，请使用 `--rebuild`；生产环境可将 `model_revision` 固定为模型提交哈希。

## 5. 验证

```powershell
python -m unittest discover -s mycode/tests -v
```

单元测试使用模拟大模型和向量，不调用收费接口。真实链路验证使用上面的单次提问命令。

## 文件说明

| 文件 | 职责 |
| --- | --- |
| `config.py` | 集中配置 |
| `resources.py` | 读取、校验 JSON，构造五字段嵌入文本 |
| `embedding.py` | 模型下载、last-token pooling、L2 归一化、向量缓存 |
| `llm.py` | 百炼兼容接口、超时重试、JSON 校验及修复 |
| `prompts.py` | 需求分解和最终回答提示词、少样本 |
| `assistant.py` | 自由知识点分解、双库检索、来源回填、推荐校验与日志 |
| `knowledge_rag.py` | 知识点/正文/来源读取、知识点向量缓存 |
| `update.py` | PDF 状态维护、增量构建合并、知识点 embedding |
| `retrieval.py` | 全量遍历检索与逐查询汇总 |
| `main.py` | 命令行入口和交互提问 |
| `index.html` | 原生聊天前端与浏览器会话历史 |
| `web.py` | 本地网页服务、问答接口与请求校验 |

实现参考：[Qwen Embedding 官方模型说明](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)、[Qwen3.8-Flash 官方模型说明](https://help.aliyun.com/en/model-studio/qwen3-8-flash)、[百炼 OpenAI 兼容接口](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)。

## 双库配置与日志

配置项（本地 `config.py` 与 `config.example.py` 均已补充）：

| 配置 | 默认值／含义 |
| --- | --- |
| `knowledge_path` | `knowledge_base/knowledge.txt`，也可用 `--knowledge` 覆盖 |
| `knowledge_top_k` / `knowledge_min_score` | 每个查询最多 1 个不同知识点／最低 0.4 |
| `max_knowledge_candidates` | 汇总最多 15 个不同知识点；每个点对应全部段落均返回 |
| `rag_log_path` | `mycode/RAG.log` |

知识 ID 根据知识点、正文与来源生成。同名知识点允许多个不同知识段，不会按名称丢弃正文。知识向量只编码知识点名称，同名知识点只编码一次，再映射回全部知识段。查询也只使用自由分解的知识点；正文、PDF、title 不参与知识点匹配。回答模型收到原有正文、公式和来源，不附加生成的图片或公式说明。

`cache/knowledge_embedding_texts.json` 中 `embedding_text` 是实际编码的知识点，正文和来源同时保留以便核查。旧的 `knowledge_prepared/` 缓存不再读取，`semantic_text`、`image_descriptions`、`formula_description` 不再生成或传给回答模型。知识点向量使用新版本缓存键，不复用旧正文向量。旧版纯正文知识库须从现有 parsed.json 依次执行 draft、refine、label 生成新格式。

`RAG.log` 使用 **JSON Lines**：每行一个完整 JSON 对象，每个问题一个单元，多次问答追加保存。包含 `request_id`、`question`、`query_knowledge_points`、`knowledge_hits`（知识点、完整原文、全部来源、分数）、`knowledge_points`、`learning_needs`、`resource_hits`、逐查询命中记录、最终回答和状态。失败记录保留已完成阶段与错误类型，不写 API Key 或请求头。

资源日志的 `knowledge_id` 是本轮命中中知识点向量最接近该资源的一段（`knowledge_link_method=nearest_retrieved_knowledge`），仅用于诊断，不代表经人工确认的关联。无知识命中时为 `null`；`score` 是学习需求对资源的检索分数，`knowledge_match_score` 是资源与知识点的关联分数。


知识点向量生成使用已下载的 `Qwen/Qwen3-Embedding-0.6B`；PDF 知识提炼、整理、命名及问答使用配置的文本聊天模型。
