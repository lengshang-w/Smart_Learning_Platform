# 从教材构建专业知识库

入口为 `construct.py`，独立于现有资源库问答流程。复用 `config.py` 的 `Settings` 和 `llm.py` 的 `ChatClient`，聊天模型、API Key、兼容服务地址、代理、重试策略均沿用现有配置，不新增密钥文件。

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

# 第三步：读取 draft.txt，语义去重与统一表达
python mycode/construct.py --stage refine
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
  knowledge.txt           最终知识库，空行分隔知识段
  build_report.json       知识段数量、模型、构建参数和限制
  .cache/                 MinerU 原始产物和模型批次缓存
```

`parsed.json` 的每个文档遵循需求中的 `source → chapters → blocks` 格式，页码从 1 开始。正文、独立公式、图片、表格分别保留；表格提供 `headers`、`rows`，同时保留含合并单元格和公式的完整 `html` 作为下一阶段的可靠输入。正文内嵌图片也会复制并改写路径。公式无法识别、表格正文缺失、素材缺失或出现未支持的块类型都会报错，供人工核查。

`draft.txt` 与 `knowledge.txt` 仅含正文，没有来源、章节、页码或知识点字段。每段单独解释一个概念、定理或方法，模型被要求保留前提、变量含义、维数与关键公式，使用 LaTeX 表达公式和表格；图片以 `source/images/...` 相对路径保留，基准目录为 `knowledge_base/`。

第二次调用模型以前，先消除完全重复段落，再按草稿中生成的主题名称在全书范围聚拢候选，装入有界批次。真正的语义合并由大模型完成。程序直接接受模型返回的知识段，仅检查 JSON 中 `paragraphs` 为非空数组、各项 `content` 为非空字符串；不要求 `source_ids`，不校验输入输出对应关系，也不执行失败自动拆批或原文回填。正文和图片的保留要求通过提示词交给模型处理。

日志中的“输入 12 段”等表示本次请求包含的草稿知识段数量，并非固定参数，也不是去重后的段数。当前按正文长度加每段约 100 字符的结构开销，在 `--batch-chars` 预算内装批，因此每批数量不同。

本次简化修改了去重提示词，旧去重缓存不会命中，新运行会重新调用模型整理各批次。PDF 解析缓存和草稿不受影响，只需运行 `python construct.py --stage refine`（位于 `mycode/` 时）。相同新请求的后续运行仍可复用缓存。

可以人工修改 `draft.txt` 再运行 refine。程序会检测草稿是否被修改，失效时不再使用旧的主题元数据。`knowledge.txt` 的图片仍是路径；后续由 `main.py` 完成视觉模型解释图片、公式文字说明及 Embedding。当前按最新要求使用全量遍历检索，不构建 HNSW 索引；本入口负责产出知识正文与图片。

## 验证

```powershell
python -m unittest discover -s mycode/tests -v
```

测试覆盖版本要求、章节层级、原始页码、素材复制与越界检查、数学块完整性、两次模型编排、缓存恢复和无需 ID 对应的结果接收，不访问收费接口。实现参考 [MinerU Python SDK](https://opendatalab.github.io/MinerU/usage/sdk_api/)、[Basic 模式说明](https://opendatalab.github.io/MinerU/usage/tiers/) 和 [输出协议](https://opendatalab.github.io/MinerU/reference/output_files/)。
