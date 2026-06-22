# AI 招聘助手 Demo

围绕笔试题"原生 AI 招聘助手 Demo 搭建"实现的 MVP，主线选择 **场景 A：智能简历解析与试题生成引擎**。

输入 JD + 多份简历，自动输出：简历结构化卡片、JD 匹配评分（0-100）与推进建议、匹配理由与风险点、每人 10 道定制面试题、3-5 个模糊点追问。

已接入 **DeepSeek API**：配置 Key 后由 DeepSeek 做 JD/简历结构化解析、面试题与追问生成；未配置或调用失败时自动回退到本地规则 Harness，Demo 始终可完整运行。

---

## 快速启动

本 Demo 使用 Python 标准库实现，**无需安装任何第三方依赖**即可运行。可选依赖（PyMuPDF + RapidOCR）仅用于增强扫描版 PDF 解析。

```powershell
python app.py
```

浏览器打开 `http://127.0.0.1:8000`，页面已内置一份 JD 和两份模拟简历，直接点击"生成评估报告"即可查看完整闭环。

---

## 配置 DeepSeek

```powershell
copy .env.example .env
```

编辑 `.env` 填入 API Key：

```text
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
PORT=8000
```

重启后页面右上角显示 DeepSeek 启用状态，报告中也会标注每条结果是否经 LLM 生成。

---

## 支持输入

| 输入方式 | JD | 简历 |
|----------|----|------|
| 粘贴文本 | 文本框直接填写 | 多份之间用 `---` 分隔 |
| 上传文件 | `.txt` / `.docx` / `.pdf` | `.txt` / `.docx` / `.pdf`（可多选） |

DOCX 解析通过标准库 `zipfile` + `xml.etree` 解包 Word XML；PDF 解析为三层降级策略（见下文）。

---

## 架构

```mermaid
flowchart LR
    A["JD / 简历输入"] --> B["文档解析层<br/>DOCX / TXT / PDF 三层降级"]
    B --> C["DeepSeek 结构化抽取<br/>(JSON mode)"]
    B --> D["本地规则 Harness<br/>(SKILL_LEXICON + 正则)"]
    C --> E["结果校验与格式兜底<br/>parse_json_object + coerce_string_list"]
    D --> E
    E --> F["匹配评分引擎<br/>(纯本地规则, 可解释)"]
    F --> G["推进决策与理由"]
    F --> H["DeepSeek / 规则兜底<br/>生成 10 道定制面试题"]
    F --> I["DeepSeek / 规则兜底<br/>生成 3-5 个追问"]
    G --> J["Web 评估报告"]
    H --> J
    I --> J
    J --> K["JSON 报告归档<br/>+ 上传文件保留/清理"]
```

---

## 五大维度深度剖析

### 1. AI 工程化能力

**Harness 编排模式 —— "LLM 增强，本地规则兜底"**

整个系统围绕一个核心设计原则构建：**LLM 是增强器，不是替代品**。本地规则 Harness 是系统的骨架，LLM 在其上叠加智能；任一层 LLM 调用失败，系统自动降级，不会中断流程。

具体体现：

```
extract_requirements() / extract_candidate_profile()
  ├── 第一层：本地规则先行（SKILL_LEXICON 关键词匹配 + 正则提取姓名/风险/亮点）
  ├── 第二层：DeepSeek 深度解析（结构化 JSON 输出）
  └── 第三层：结果合并与校验（LLM 结果增量 enrich 本地结果，不会覆盖）
```

- `score_candidate()` **完全由本地规则计算** —— 不依赖 LLM 打分，确保评分可复现、可审计。公式：`35 + coverage×55 + evidence_bonus − risk_penalty`，每个因子都有明确来源。
- `generate_questions()` 和 `generate_followups()` 优先使用 LLM 生成定制化内容，失败时回退到 `QUESTION_BANK` 预设题库和规则拼接，保证至少输出 10 题 + 3 追。
- 上传文件的解析采用 **三层降级**：PyMuPDF + RapidOCR（扫描版 PDF）→ pdfplumber（文本型 PDF）→ 轻量正则提取 ActualText + PDF 字面量。每种编码尝试 utf-8 → gb18030 → utf-16 → 容错解码。

**Prompt 健壮性**

所有 LLM 调用统一走 `deepseek_json()`，具备以下保障：

| 措施 | 实现位置 |
|------|----------|
| `response_format: {"type": "json_object"}` 强制 JSON 输出 | `deepseek_json()` L139 |
| System prompt 明确约束 "只基于原文，不要编造" | 每一处 LLM 调用 |
| `temperature=0.2` 低随机性 | `deepseek_json()` L138 |
| 超时控制（默认 45s） | `deepseek_json()` L129 |
| URL 错误 / 超时 / JSON 解码错误全部捕获 | L153-155 |

**幻觉与格式错误处理**

```python
# parse_json_object() —— 两层 JSON 解析兜底
def parse_json_object(content: str) -> dict[str, Any] | None:
    # 第一层：标准 JSON 解析
    parsed = json.loads(content)
    # 第二层：正则提取 {...}，应对 LLM 输出包裹 Markdown 或多余文本
    match = re.search(r"\{.*\}", content, re.S)

# coerce_string_list() —— 防御性类型转换
# 接受 list[dict]（取 values 拼接）、list[str]、甚至单值
# 每条截断 240 字符、限制总数，防止 LLM 输出撑爆页面
```

所有 LLM 输出字段都有硬截断（题目 500 字符、评分标准 500 字符、能力标签 80 字符），且 `isinstance` 校验类型后才使用。

---

### 2. 系统完整性

**核心闭环（端到端可运行）**

```
输入 → 文档解析 → 结构化抽取 → 匹配评分 → 面试题/追问生成 → Web 报告 → JSON 归档
```

每个环节都经过真实简历（含 PDF 扫描件）验证。报告的 JSON 归档到 `data/reports/` 目录，上传的源文件保留在 `data/uploads/` 并提供 **用户自主清理** 流程（见下文）。

**输入输出对照**

| 输入 | 输出 |
|------|------|
| JD 文本 / 文件 | 岗位角色识别、必须能力列表、关键词 |
| 简历文本 / 文件（可多份） | 候选人姓名、能力标签、可验证经历、风险点 |
| — | 0-100 分匹配评分 + "推进面试/人工复核/暂缓" 三级决策 |
| — | 匹配/缺口/额外能力明细 + 逐条理由 |
| — | 10 道定制面试题（含考察点、难度、评分标准） |
| — | 3-5 个追问（针对简历模糊点和 JD 缺口） |
| — | JSON 报告持久化 + 源文件管理 |

**异常处理清单**

| 场景 | 处理方式 |
|------|----------|
| DeepSeek API 不可用 | 捕获异常 → 打印日志 → 回退本地规则，页面正常渲染 |
| LLM 返回非 JSON | `parse_json_object` 正则兜底 → 失败返回 None → 使用本地结果 |
| LLM 返回 JSON 但字段类型错误 | `coerce_string_list` / `isinstance` 校验 → 丢弃异常字段 → 规则补位 |
| 上传文件无法解析文本 | 输出 warning 消息，不阻塞流程（其他简历正常处理） |
| 扫描版 PDF 无 OCR 依赖 | 三层降级，最差情况返回空字符串并提示用户转换格式 |
| TXT 编码未知 | 依次尝试 utf-8 → gb18030 → utf-16 → 容错解码 |
| 无简历输入 | 提示用户提供简历；勾选 "使用内置样例" 可自动填充 |
| 多份简历拼接边界 | `---` 分隔符 + 文件名 mapping |
| 文件清理权限问题 | `unlink(missing_ok=True)` + PermissionError 捕获 |

---

### 3. 创新与深度

**三层 PDF 解析降级策略**

针对真实场景中 PDF 简历格式各异的问题，设计了自动降级链：

```
PyMuPDF + RapidOCR（扫描版识别）
    ↓ ImportError / 无文本
pdfplumber（结构化文本抽取）
    ↓ ImportError
轻量正则（ActualText + PDF 字面量，多编码自动探测）
```

这是同类 Demo 中少见的工程化处理，确保从电子生成的 PDF 到拍照扫描件都能尽可能提取信息。

**文件生命周期管理**

系统在分析完成后不会自动删除用户上传的简历文件，而是在报告中嵌入一个 **保留/清理** 决策面板：

1. 分析完成后，上传的文件以 UUID 前缀重命名存入 `data/uploads/`
2. 报告底部渲染一个黄色提示框，用户可以选择 "保留" 或 "清理"
3. 决策结果持久化到报告 JSON 中，页面刷新后显示确认状态
4. 选择 "清理" 会真正从磁盘删除文件

这体现了对用户数据隐私的考虑，同时保持了 Demo 的操作透明。

**LLM 标记透传**

整个管道中，每一条由 LLM 生成的数据都带有 `llm_used` 标记，最终在报告页面以 "DeepSeek 已参与生成" 或 "本地规则模式" 的徽章展示——让用户清楚知道哪些结果来自模型、哪些来自规则，避免"黑盒幻觉"。

**可解释评分公式**

评分不依赖 LLM 的黑盒判断，而是由三个可审计的因子组成：

```
score = min(100, 35 + coverage × 55 + evidence_bonus − risk_penalty)

其中：
  coverage       = len(匹配能力) / len(JD 要求能力)        → 0.0 ~ 1.0
  evidence_bonus = min(len(可验证经历) × 3, 15)            → 0 ~ 15
  risk_penalty   = min(len(风险点) × 5, 15)                → 0 ~ 15
```

决策阈值也明确定义：≥75 推进面试，≥60 人工复核，<60 暂缓。

---

### 4. 代码与文档质量

**代码结构**

单文件 `app.py`，约 1070 行，按职责清晰分段：

| 行范围 | 模块 | 说明 |
|--------|------|------|
| 1-18 | Imports | 纯标准库 + 可选依赖 |
| 20-53 | Config | 常量、路径、`load_dotenv`、DeepSeek 配置 |
| 56-66 | Sample Data | 内置 JD 和两份示例简历 |
| 91-114 | Lexicon | 9 类能力词典 + 9 题预设题库 |
| 117-173 | LLM Layer | `deepseek_json` + `parse_json_object` + `coerce_string_list` |
| 192-308 | Document Parser | DOCX / TXT / PDF（三层降级） |
| 310-345 | HTTP Helpers | Multipart 解析、文本提取路由 |
| 348-611 | Pipeline | JD 提取 → 简历提取 → 评分 → 出题 → 追问 → 报告构建 |
| 614-784 | Rendering | HTML 页面 + 报告 HTML + CSS |
| 787-878 | HTTP Handler | GET/POST 路由、cleanup 工作流 |
| 884-1059 | CSS | 完整响应式样式系统 |

**代码规范**
- 全文件类型标注（`from __future__ import annotations` + type hints）
- `@dataclass` 用于结构化数据（`UploadedFile`）
- 所有外部输入路径都有 `Path` 封装和 suffix 校验
- 临时文件使用 `NamedTemporaryFile` + `finally` 清理

**复现成本**

```powershell
git clone <repo> && cd <repo> && python app.py
```

零依赖即可运行完整闭环（不含扫描版 PDF OCR）。不需要 Node、数据库、Docker 或任何第三方服务。

---

### 5. Demo 易用性与美观度

**一键体验**

页面预填了 JD 和两份模拟简历，打开浏览器即可点"生成评估报告"看到完整结果 —— 不需要配置 API Key，不需要准备文件。

**渐进式加载动画**

提交分析后，页面展示一个全屏遮罩层，包含旋转 spinner + 分段进度条 + 动态文字提示，模拟从"解析文件"到"生成报告"的五个阶段，避免用户在 LLM 调用（30-60s）期间焦虑。

**响应式卡片布局**

- 顶部：深色渐变 Hero 区，展示产品标题和 DeepSeek 状态
- 中部：双栏表单区（JD | 简历），移动端自动切换为单栏
- 底部：候选人卡片依次排列，每张卡片包含：
  - 头部：姓名 + 大号评分 + 决策标签
  - 双栏：匹配理由 | 简历证据
  - 追问列表
  - 完整面试题表格（含考察点、难度、评分标准）
- 报告头部汇总：总候选人数、推进数、复核数
- 配色方案：基于 CSS 自定义属性，品牌绿 + 暖色强调

**文件上传体验**

支持拖拽多文件上传，简历文件可多选。上传后自动识别 JD/简历类型（根据 field name 和文件名），无需手动分类。

---

## 项目结构

```text
.
├── app.py              # 完整 Web 服务（~1070 行）
├── README.md           # 本文档
├── .env.example        # DeepSeek 配置模板
├── .gitignore          # 忽略 .env / __pycache__ / 上传文件
└── data/
    ├── uploads/        # 上传文件归档（.gitkeep 保留目录）
    └── reports/        # JSON 报告归档（.gitkeep 保留目录）
```

---

## 能力边界与后续方向

**当前已实现**
- [x] 多格式文档解析（TXT / DOCX / PDF 三层降级）
- [x] DeepSeek + 本地规则双路径 Harness
- [x] 可解释匹配评分与三级推进决策
- [x] 10 道定制面试题 + 3-5 个追问（LLM 生成 + 规则兜底）
- [x] 上传文件生命周期管理（保留/清理）
- [x] JSON 报告归档
- [x] 零依赖快速启动

**未实现（真实约束）**
- 无数据库 / 向量存储 —— 当前不跨请求积累数据，无法形成"越用越聪明"的飞轮
- 无反思 / self-critique 机制 —— LLM 调用结果不经过第二轮校验或自我修正
- 无多轮对话 / 场景 B 模拟面试 —— 当前仅覆盖单次分析
- 无批量任务队列 —— 同步处理，大量简历时页面等待时间长
- LLM 调用无重试 / 限流 / 成本统计
- PDF OCR 需要手动 `pip install PyMuPDF rapidocr-onnxruntime`
