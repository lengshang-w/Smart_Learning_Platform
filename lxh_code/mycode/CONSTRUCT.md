# 从教材构建专业知识库

入口为 `construct.py`，独立于现有资源库问答流程。复用 `config.py` 的 `Settings` 和 `llm.py` 的 `ChatClient`，聊天模型、API Key、兼容服务地址、代理、重试策略均沿用现有配置，不新增密钥文件。

## 日常增量更新

将 PDF 放在 `lxh_code/mycode/`，在该目录执行 `python update.py`。也可以从仓库根目录执行 `python lxh_code/mycode/update.py`。默认输出使用 `config.py` 的 `knowledge_path`。

- 每个 PDF 对应同目录的 `文件名.pdf.knowledge.json`，保存 SHA256、完成状态及入库知识 ID；这些本地状态文件不提交 Git。
- 首次运行会核对旧知识段来源及 `knowledge_base/input/` 中原 PDF 副本的哈希，接管已经构建的资料。
- 仅为新增或内容变化的 PDF 执行解析、提炼、整理、知识点分配。每份文档的中间产物保存在 `knowledge_base/.updates/`，失败后重新执行可复用解析、模型批次及整份文档构建缓存。
- 新知识段与已有知识合并，只消除完全重复的段落；同名知识点的不同知识段全部保留。文件内容变化时替换该 PDF 原有的知识来源，其他 PDF 的知识保留。
- 完整库只按知识点名称生成 embedding，同名知识点只编码一次。不会生成图片或公式说明，也不处理资源库。
- 全部构建、向量生成成功后发布完整 `knowledge.txt`、元数据、解析结果和素材，再将 PDF 标记完成。原库备份在 `knowledge_base/backups/before-update-*/`；更新摘要为 `update_report.json`。
- 同时只允许一个更新任务。更新成功后重启已运行的平台后端，以加载新知识和缓存。

`python update.py --rebuild-embeddings` 可以强制重建知识点向量。`--batch-chars`、`--ocr-mode`、`--max-output-tokens` 可调整新 PDF 的构建参数。

下文的 `construct.py` 用于指定输入的独立全量构建，输出会替换其目标目录中的完整知识文件；日常添加教材使用 `update.py`。

## 安装与运行

在已经能够运行 `main.py` 的环境中安装解析依赖：

```powershell
python -m pip install -r mycode/requirements-construct.txt
python mycode/construct.py
```

默认处理 `mycode/` 直属的所有 PDF。使用 MinerU **4.1.7 Basic** 本地 SDK（代码支持 4.1.x）；不调用 MinerU 云解析接口，不需要额外 MinerU Token。首次解析会下载 MinerU 所需的模型，Basic 支持 CPU，大型教材在 CPU 上可能耗时较长。

### 旧版运行出现 `Unsupported warp settings`

MinerU 4.0.12 对某些宽度或高度取整后为 0 的 OCR 文字框裁剪失败，会中断整份 PDF。官方已在 4.1.0 修复，详见 [官方问题 #5664](https://github.com/opendatalab/MinerU/issues/5664)。本项目原先固定的 4.0.12 已替换为 4.1.7，不修改 PDF，不切换到会改变解析能力的其他模式。

如果终端当前就在 `mycode/`，执行：

```powershell
python -m pip install --upgrade -r requirements-construct.txt
python -c "from importlib.metadata import version; print(version('mineru'))"
python construct.py
```

请用运行 `construct.py` 的同一个 Python 安装依赖。升级后解析缓存按版本自动失效，无需删除缓存或添加 `--rebuild`。失败批次不会标记完成，会重新解析。`Ignoring wrong pointing object ...` 是 PDF 对象索引读取警告；本次日志中它出现后程序仍继续执行，直接导致退出的是后面的 OCR 裁剪异常。

建议先做少量页面的真实流程验证，并使用独立输出目录：

```powershell
python mycode/construct.py --pages 19-21 --output-dir mycode/knowledge_base_trial
```

`--pages` 指 PDF 从 1 开始的物理页码，和教材印刷页码可能不同；不指定时解析全书。试验目录的产物只包含所选页面。

指定多个文件或一个目录：

```powershell
python mycode/construct.py --input "mycode/线性代数（第5版）.pdf" another.pdf
python mycode/construct.py --input mycode/knowledge_base/input
```

显式传入的路径相对当前工作目录；默认输出目录相对 `construct.py`，不受启动目录影响。

## 分步执行

```powershell
# 第一步：只解析，不调用聊天模型
python mycode/construct.py --stage parse

# 第二步：读取 parsed.json，按章节提炼草稿
python mycode/construct.py --stage draft

# 第三步：读取 draft.txt，语义去重、统一表达并汇总来源
python mycode/construct.py --stage refine

# 第四步（第三次大模型处理）：自由分配知识点，生成最终 knowledge.txt
python mycode/construct.py --stage label
```

每次运行默认复用已完成的 PDF 和模型批次。模型、提示词、输入正文、输出 token 限制变更会使相关模型缓存失效；密钥不会参与缓存或写入结果。Ctrl+C 后重新执行相同命令可复用已完成批次；正在解析的单个 PDF 需要重新解析。`--rebuild` 忽略当前阶段的缓存，`--stage all --rebuild` 重做全部。

若模型提示输出截断，可以减小输入批次，或提高单次输出限制：

```powershell
python mycode/construct.py --stage draft --batch-chars 4000 --max-output-tokens 8192
python mycode/construct.py --stage refine --batch-chars 4000 --max-output-tokens 8192
```

默认每批正文 6000 字符，另有章节信息、前后各最多 600 字符的参考上下文和提示词；字符限制不是模型 token 上限。完整公式、表格或知识段超限会明确要求调整参数，不会静默截断。OCR 有误时可通过 `--stage parse --ocr-mode ocr --rebuild` 重解析，然后重新执行 draft 和 refine。

## 产物

```text
knowledge_base/
  input/                  原始 PDF 副本（哈希前缀防止同名覆盖）
  documents/              各 PDF 的规范化章节 JSON
  parsed.json             合并后的 {"documents": [{"source": ..., "chapters": ...}]}
  source/images/          图片，文件名前缀区分教材，内容哈希防止覆盖
  draft.txt               第一次按章节提炼的知识段
  draft.meta.json         内部主题信息，用于聚拢去重候选
  refined.txt             合并后的知识段及全部来源，等待知识点分配
  refined.meta.json       合并结果及来源元数据
  knowledge.txt           知识点、正文、来源；空行分隔知识段
  knowledge.meta.json     最终结构化知识段及来源
  build_report.json       知识段数量、模型、构建参数和限制
  .cache/                 MinerU 原始产物和模型批次缓存
```

`parsed.json` 的每个文档遵循需求中的 `source → chapters → blocks` 格式，页码从 1 开始。正文、独立公式、图片、表格分别保留；表格提供 `headers`、`rows`，同时保留含合并单元格和公式的完整 `html` 作为下一阶段的可靠输入。正文内嵌图片也会复制并改写路径。公式无法识别、表格正文缺失、素材缺失或出现未支持的块类型都会报错，供人工核查。

`draft.txt`、`refined.txt`、`knowledge.txt` 的每段均携带来源。章节信息直接使用 `parsed.json` 的 `title` 原文，不重建章、节层级。最终格式如下；草稿和合并中间文件尚无第一行知识点：

```text
知识点：单位向量
对于非零向量 $v$，$v/\|v\|$ 是单位向量。
来源：[{"source": "A.pdf", "title": "1.1 向量"}, {"source": "B.pdf", "title": "向量的长度"}]
```

来源行采用 JSON 数组，避免文件名、标题中的标点导致歧义。每段单独解释一个概念、定理或方法，保留前提、变量含义、维数与关键公式，使用 LaTeX 表达公式和表格；图片以 `source/images/...` 相对路径保留，基准目录为 `knowledge_base/`。

第二次调用模型以前，先消除完全重复段落并合并其来源，再按草稿主题聚拢候选，装入有界批次。模型返回整理后的正文及 `input_ids`；程序验证每个输入均被覆盖，再从输入确定性地汇总全部 PDF、title，避免模型漏抄或编造来源。不同来源的相同正文不会丢失来源。

第三次模型调用只返回每段的 `id` 和一个 `knowledge_point`，不允许改写正文、来源或合并段落。知识点自由命名，不读取 SQLite 的 `knowledge_points` 表。模型须覆盖全部输入 id；多个知识段可以具有相同知识点。

日志中的“输入 12 段”等表示本次请求包含的草稿知识段数量，并非固定参数，也不是去重后的段数。当前按正文长度加每段约 100 字符的结构开销，在 `--batch-chars` 预算内装批，因此每批数量不同。

来源与知识点格式升级会使旧模型批次和正文向量缓存失效，PDF 解析缓存仍可复用。旧版纯正文草稿已经丢失来源，不能只执行 refine 或 label；需要从已有 `parsed.json` 顺序执行 draft、refine、label，无须重解析 PDF。相同新请求后续运行仍可复用缓存。

可以人工修改 `draft.txt` 再运行 refine、label，但必须保留各段来源行。程序检测到正文变化后不再使用旧主题元数据。Embedding 只使用知识点名称，正文、title、PDF 均不进入知识检索向量。不再额外生成图片或公式说明，回答上下文保留知识段原文、原公式及来源。查询也自由分解为知识点，与库内知识点匹配；命中后返回完整正文及全部来源。同名知识点下全部知识段均返回，Top-K 与候选数量限制按不同知识点计算。

## 验证

```powershell
python -m unittest discover -s mycode/tests -v
```

测试覆盖 title 与来源保留、原始页码、素材安全、数学块完整性、三次模型编排、缓存恢复、合并来源并集、知识点向量输入、同名知识点多段召回与回答来源，不访问收费接口。解析实现参考 [MinerU Python SDK](https://opendatalab.github.io/MinerU/usage/sdk_api/)、[Basic 模式说明](https://opendatalab.github.io/MinerU/usage/tiers/) 和 [输出协议](https://opendatalab.github.io/MinerU/reference/output_files/)。
