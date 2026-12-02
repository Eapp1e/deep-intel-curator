<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="76" height="76" />

# Deep Intel Curator

**面向 AI Agent 的防偷懒信息源搜罗、高韧性抓取、两段式打分、引用审计与中英双语可视化报告 Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-10B981.svg)](./SKILL.md)
[![Zero API Keys](https://img.shields.io/badge/Paid%20API%20Keys-Zero%20Required-F59E0B.svg)](#零配置开箱与渐进式增强)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

[English](./README.md) | **简体中文**

[效果展示](#-效果展示与产品卖点) · [为什么需要它](#-为什么需要-deep-intel-curator) · [快速上手](#-快速上手) · [运行模式](#-四大运行模式) · [核心架构](#-核心架构与六阶段流水线) · [安全防护](#-安全防护ssrf-与不可信网页隔离)

<br />

<img src="./docs/images/report-zh-light.png" alt="Deep Intel Curator — 中文浅色编辑部风可视化报告、左侧目录与右侧中英切换按钮" width="100%" />

<sub><em>基于真实调研一键生成的零 CDN 单文件 HTML 报告：大屏自适应排版、可点击 <code>[E#]</code> 引用核验、左右可切换无感折叠目录、5 套主题与顶栏右侧一键 <code>EN / 中</code> 切换。</em></sub>

</div>

---

## ✨ 效果展示与产品卖点

每次通过门禁验收的调研，除纯净 Markdown 终稿外，还可一键交付**零 CDN 单文件离线可视化 HTML 报告**与**面向下游 AI 的结构化交接文件**。

### 1. 中英双语沉浸阅读（`正文 / Report`）— 5 套主题 · 大屏自适应 · 极致无感目录

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/report-zh-light.png" alt="中文浅色报告与左侧目录" />
      <p align="center"><sub><b>中文 · 报刊浅色 · 左侧目录</b> — 正文页纯净聚焦调研核心结论，支持目录左右互换、无感竖线拖拽调宽/一键收起及横线折叠标题栏。</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/report-en-dark.png" alt="英文深色报告与右侧目录" />
      <p align="center"><sub><b>英文 · 报刊深色 · 右侧目录</b> — 点击顶栏最右侧 <code>EN / 中</code> 即时切换全量 UI、图表标签与完整双语正文（自动识别同目录 <code>report_en.md</code> / <code>report_zh.md</code>）。</sub></p>
    </td>
  </tr>
</table>

- **一键中英文无缝切换**：顶栏最右侧 `EN / 中` 按钮持久化记忆用户偏好，瞬间联动切换导航、KPI、SVG 图表 `<tspan>` 坐标轴/图例、筛选器、提示浮窗与完整双语正文/目录/洞察/审计视图。
- **27 寸大屏原生友好**：基于视口流式排版 + 顶栏一键切换页面大小（`标准 / 宽屏 / 铺满`），宽屏阅读不再拥挤或发小。
- **极简聚合控件**：单点展开 **5 套 WCAG AA 配色主题**（`报刊 / 瑞士 / 北欧 / 宣纸 / 黑白`）、浅色/深色/跟随系统开关、专属离线 SVG 标签页图标与 PDF 打印排版。
- **极致无感目录分隔线**：目录支持一键切换至左侧或右侧；中间 1px 极细竖线支持拖拽调宽、拖至边缘自动折叠或直接点击一键收起/展开；目录标题下方横线同样支持收起/展开标题栏。

### 2. 报告内容可视化（`洞察 / Insights`）与全景信源分析（`信源 / Sources`）

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/insights-dashboard.png" alt="洞察页内容可视化分析" />
      <p align="center"><sub><b>洞察（Insights）</b> — 专注<i>报告内容本身</i>：核心论点速览卡、正文自动提炼的关键量化指标（点击直达对应章节）、章节深度与引用密度图、高频概念实体图谱及核心对比矩阵汇总。</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/sources-analytics.png" alt="信源页多维可视化图表与证据台账" />
      <p align="center"><sub><b>信源（Sources）</b> — 全部信源质量图表与可检索证据台账合二为一：5 项核心 KPI、规则分 vs 精读分象限散点、四类生态环形图、五维视角雷达、可点击 5×4 交叉热力矩阵、时效时间线、Top-12 排行与 CSV 导出。</sub></p>
    </td>
  </tr>
</table>

### 3. 运行治理审计（`审计 / Audit`）与一键导出给其他 AI 使用

<img src="./docs/images/audit-ai-handoff.png" alt="审计页筛选漏斗、反面证据表与一键导出 AI 交接菜单" width="100%" />

- **正文与运行治理彻底解耦**：反面证据争议表、信息盲区披露、筛选漏斗、淘汰记录、检索轨迹与原始 Markdown 附录统一归入 **`审计 / Audit`**，让正文阅读回归纯粹。
- **一键导出交付给其他 AI**：点击顶栏 **AI 交接导出**按钮（或运行 `ledger.py export-ai --format md|json`），可一键下载或复制带 XML 语义分块、已核验结论、`[E#]` 原文链接映射与明确盲区边界的 `.md` / `.json` 文件，直接投喂给下一个 AI 或 Agent 无缝衔接工作。

---

## 🎯 为什么需要 Deep Intel Curator？

直接让 AI “搜索并总结某个领域”常面临两类结构性失效：**检索偷懒**（只搜 1–2 个浅词、只看搜索引擎两行摘要、跳过一手论文/官方文档与反面声音）和**上下文降智**（SEO 农场、洗稿搬运与原始 HTML 淹没主对话窗口，引发引用幻觉与确认偏误）。

**Deep Intel Curator** 不靠脆弱的口头 Prompt，而是用**确定性 Python 脚本台账 + 两段式打分 + 三阶段硬门禁**在工程层根治偷懒与降智：

| 传统 AI 搜索痛点 | `deep-intel-curator` 的工程化解法 |
| :--- | :--- |
| **单一视角浅搜、被预设站点锁死** | **全领域通用动态寻源 + 热门领域加速包**：核心不写死垂直站点，任何领域（金融、医疗、法律、消费、设计等）在 Stage 1a 通过 `discover-plan` + `register-sources` 自动摸底权威源；AI/科技/学术/编程等热门领域自动加载 `resources/domain_packs/tech_ai_coding.yaml`。 |
| **只看摘要不读原文、抓取易被限流或改版破坏** | **借鉴 Scrapling 的高韧性正文引擎（`fetcher.py`）**：按域响应延迟自适应 `DomainAutoThrottle`、`429/503` `Retry-After` 退避、自适应正文结构指纹重定位（`domain_fingerprints.json`）、保留 Markdown `<table>` 与中文编码自动探测、arXiv HTML5/PDF 直抽、可选 `--respect-robots`、离线 `--cache-html`/`--replay-cache` 与 `fetcher.py links`（网页/Sitemap 规范链接提取）。 |
| **SEO 农场刷屏与单平台霸榜** | **七维分意图打分 + 中英文去重 + RRF + 单根域上限（`scorer.py`）**：剔除 `Tier D` 内容农场、跨检索流 RRF 融合（`K=60`）、限制单根域占比 `<= 28%`，并按五视角 × 四原型双层保底选池。 |
| **大模型拍脑袋打分漂移** | **两段式可解释 100 分体系**：Python 确定性规则初筛（`0–50` 分）+ LLM 原文分批精读评估（`0–50` 分）→ 严格输出 `S / A / B / DROP` 分级。 |
| **提前收尾、编造链接、截断敷衍** | **三阶段硬门禁脚本（`gate_check.py`）**：`--stage breadth`（广度硬门禁）→ `--stage coverage`（覆盖度硬门禁与定向 Delta 补搜）→ `--stage report`（终稿 `[E#]` 引用校验、防截断与注入披露）。 |
| **每次调研从零开始、信源无法沉淀** | **自进化信源库飞轮（`registry_cli.py`）**：自动提名 S/A 级新域名（附自动探测的 RSS/Atom 链接）、支持 `health-check` 巡检、跨轮对比 `ledger.py diff` 与 OPML 2.0 双向导出。 |

---

## ⚡ 快速上手

严格遵循开放 **[Agent Skills（`SKILL.md`）](https://agentskills.io)** 规范，原生兼容 **Antigravity**、**Claude Code**、**Cursor**、**Codex** 等主流 AI Agent。

### 1. 安装 Skill

**方式 A — 一键安装（推荐，使用标准 Skills CLI）：**

```bash
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4
```

**方式 B — 克隆仓库本地安装（支持可选增强依赖）：**

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .                 # 核心依赖（零付费 Key）
# pip install -e ".[full]"       # 可选：trafilatura, feedparser, httpx, yt-dlp
# pip install -e ".[scrapling]"  # 可选：Scrapling 增强抓取器
```

<details>
<summary><b>手动注册到各主流 AI Agent 的目录路径</b></summary>

- **Antigravity（全局生效）**：软链接 / Junction 或复制到 `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor（项目级）**：放置于项目根目录 `.agents/skills/deep-intel-curator`
- **Claude Code**：放置于 `~/.claude/skills/deep-intel-curator` 或 `.claude/skills/deep-intel-curator`

</details>

### 2. 在对话中自然触发

安装完成后，直接向 Agent 提出调研需求即可：

- *“用 `deep-intel-curator` 的 `deep-dive` 模式，深度调研 2026 年主流本地知识库方案的技术路线与优劣，并生成中英双语可视化 HTML 报告。”*
- *“用 `deep-intel-curator` 的 `radar` 模式，汇总近 14 天具身智能领域的高信号动态。”*
- *“用 `deep-intel-curator` 的 `ultra` 模式，评估生产级 RAG 向量数据库选型，附红蓝对抗反面证据。”*
- *“用 `deep-intel-curator` 的 `source-hunt` 模式，搜罗并实测分布式系统领域最值得订阅的一手信息源，导出 OPML。”*

### 3. 命令行独立运行参考

<details>
<summary><b>展开完整 9 步独立 CLI 流水线命令</b></summary>

```bash
# 1. 初始化运行目录（自动锁定当前日期作为时间锚点）
python scripts/ledger.py init --topic "AI Agent 记忆架构" --mode deep-dive --out-dir runs

# 2. 注册 5 维正交检索矩阵（缺少必需视角将拒绝执行）
python scripts/ledger.py plan --run-dir runs/<run_id> --file examples/sample_plan.json

# 3. 中英双语单次并发采集（自动按领域包路由，支持 --zh-query 分流中文社区与 RSS）
python scripts/harvester.py harvest --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30 --limit 10 --run-dir runs/<run_id>

# 4. 七维分意图打分 + 黑名单剔除 + 去重 + RRF 选池 + Gate 1 广度硬门禁
python scripts/scorer.py score --run-dir runs/<run_id>
python scripts/gate_check.py --stage breadth --run-dir runs/<run_id>

# 5. 高韧性正文抽取（arXiv HTML5 直抽、AutoThrottle、自适应正文定位、SSRF 与注入隔离）
python scripts/fetcher.py fetch --run-dir runs/<run_id>

# 6. 按四原型均衡轮询领取精读批次，录入第二段证据卡并运行 Gate 2 覆盖度硬门禁
python scripts/ledger.py next-batch --run-dir runs/<run_id> --size 6 --include-preview
python scripts/ledger.py add-evidence --run-dir runs/<run_id> --file examples/sample_evidence_cards.json
python scripts/gate_check.py --stage coverage --run-dir runs/<run_id>

# 7. 导出信源透明表与视角分组整合简报，校验台账完整性并运行 Gate 3 终稿审计硬门禁
python scripts/ledger.py export-bib --run-dir runs/<run_id> --out runs/<run_id>/bib_appendix.md
python scripts/ledger.py export-brief --run-dir runs/<run_id> --out runs/<run_id>/synthesis_brief.md
python scripts/ledger.py verify-integrity --run-dir runs/<run_id>
python scripts/gate_check.py --stage report --run-dir runs/<run_id> --report runs/<run_id>/report.md

# 8. 生成中英双语 5 主题可视化 HTML 报告（自动检测同目录 report_en.md / report_zh.md）及 AI 交接文件
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md

# 9. 自进化信源库：配置查看、高分域名提名、存活巡检、历史运行列表/对比与 OPML 2.0 导出
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --out-dir runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

</details>

---

## 🧭 四大运行模式

| 模式 | 适用场景 | 独立信源硬门槛 | 核心产出物 |
| :--- | :--- | :---: | :--- |
| **`deep-dive`** *（默认）* | 技术路线调研、行业格局分析、产品选型评估 | ≥ 12 独立家族 *（一手源 ≥ 30%，反证 ≥ 2）* | 带 `[E#]` 引用校验的深度报告 + 信源透明表 + 盲区披露 |
| **`ultra`** | 立项尽调、关键架构决策等高风险场景 | ≥ 20 独立家族 + 并行 Subagent + 红蓝审稿 | 完整证据审计台账 + 红蓝对抗修订版报告 + 可视化 HTML |
| **`radar`** | 近 7–30 天前沿热点、社区风向与高信号动态 *（14 天半衰期）* | ≥ 8 独立家族 | 跨源印证高分资讯榜 + 趋势信号提炼 |
| **`source-hunt`** | 挖掘并实测某垂直领域最值得长期订阅的一手信息源 | ≥ 15 个经实时抓取验证的信源 | S/A/B 分级信源图谱 + 标准 OPML 2.0 订阅文件 |

---

## 🏗️ 核心架构与六阶段流水线

```mermaid
flowchart TD
    S0["Stage 0: 时间锚定与个人偏好加载"] --> S1["Stage 1a/1b: 全领域动态寻源\n与 5 维广度检索矩阵规划"]
    S1 --> S2A["通道A: 零Key多源并发采集\n(OpenAlex / HN / arXiv / GitHub / Reddit / V2EX / 掘金 / RSS)"]
    S1 --> S2B["通道B: 中英双语开放检索\n(宿主联网搜索 / 并行 Subagent)"]
    S2A --> INGEST["ledger.py ingest: DOI/arXiv/URL 规范化与跨通道合并"]
    S2B --> INGEST
    INGEST --> S3A["Stage 3a: 七维分意图规则初筛 (0–50分)\n黑名单 + 中英文去重 + RRF融合 + 单根域上限"]
    S3A --> GATE0{"Gate 1: 广度硬门禁\n(gate_check.py --stage breadth)"}
    GATE0 -->|"Exit 2 广度不足"| S2B
    GATE0 -->|"Exit 0 通过"| FETCH["fetcher.py: 分级正文抽取 + AutoThrottle\n+ 自适应正文定位 + SSRF 与注入隔离"]
    FETCH --> S3B["Stage 3b: 四原型均衡分批精读打分 (0–50分)\nledger.py next-batch -> 结构化证据卡 (E1..En)"]
    S3B --> GATE1{"Gate 2: 覆盖度硬门禁\n(gate_check.py --stage coverage)"}
    GATE1 -->|"Exit 2 未达标 (最多2轮)"| DELTA["输出精确缺口JSON -> 定向 Delta 补搜"]
    DELTA --> S2B
    GATE1 -->|"Exit 0 通过"| S5["Stage 5: 基于磁盘证据卡整合撰写\n(export-brief + ultra 模式红蓝对抗审校)"]
    S5 --> GATE2{"Gate 3: 终稿审计硬门禁\n(gate_check.py --stage report)"}
    GATE2 -->|"Exit 1 不通过 (最多3轮自愈)"| S5
    GATE2 -->|"Exit 0 验收通过"| S6["Stage 6: 交付报告 + 中英双语可视化 HTML\n+ AI 交接导出 (.md/.json) + 高分新源提名 (OPML 2.0)"]
```

### 两段式可解释打分模型（0–100 分）

$$\text{总分}(0\text{–}100) = \text{Python 规则初筛分}(0\text{–}50) + \text{LLM 精读深度分}(0\text{–}50)$$

- **第一段：Python 确定性规则分（`scripts/scorer.py`，0–50 分）**：七维分意图信源质量分（`0–20`）+ 动态半衰期时效分（`0–10`，`radar` 取 $H=14\text{天}$，`deep-dive`/`ultra` 取 $180\text{天}$）+ RRF 跨源融合（`K=60`）与分平台 $\log(1+x)$ 归一化互动分（`0–15`）+ 信号密度启发分（`0–5`）。
- **第二段：LLM 原文精读深度分（`references/scoring-rubric.md`，0–50 分）**：信息增量（`0–20`）+ 论证严谨度（`0–15`，未读全文硬上限 `<= 8.0`）+ 深度与可操作性（`0–15`）。
- **综合分级**：**S 级**（`85–100`）· **A 级**（`70–84`）· **B 级**（`55–69`）· **DROP**（`< 55`）。

---

## 🔌 零配置开箱与渐进式增强

| 层级 | 配置要求 | 能力说明 |
| :--- | :--- | :--- |
| **L0 零配置默认层** | 无需任何付费 API Key | 宿主联网搜索 + 免费 **OpenAlex**（2.5 亿+全学科文献）/ HN / arXiv / GitHub / Reddit / V2EX / 掘金 / Dev.to / 内置 RSS & Atom（支持 `rsshub://` 简写）+ arXiv HTML5 / 自适应 `BeautifulSoup` / `trafilatura` / Jina Reader 回退 |
| **L1 可选环境变量增强** | 按需配置 `SEARXNG_URL`、`TAVILY_API_KEY`、`EXA_API_KEY`、`BRAVE_API_KEY`、`GITHUB_TOKEN`；可选 `scrapling`（`--use-scrapling`）/ `crawl4ai`（`--use-crawl4ai`） | `harvester.py --channels default` 自动识别增强召回；`fetcher.py` 支持 `--respect-robots`、离线 `--cache-html`/`--replay-cache` 与 `fetcher.py links`（网页/Sitemap 规范链接提取） |
| **L2 生态外接扩展** | 标准 RSS / OPML 及宿主级 MCP | 通过 OPML 2.0 与 **Folo**、**RSSHub** 互通；可按需搭配外部 MCP（如 **Firecrawl**、**TrendRadar**） |

---

## 📂 清晰轻量的项目结构

严格遵循 **[Agent Skills（`agentskills.io`）](https://agentskills.io)** 渐进式披露规范：轻量 `SKILL.md` 入口（< 230 行）、确定性脚本、按需加载操作手册、紧凑 YAML 资源与动静分离的前端资产：

```text
deep-intel-curator/
├── SKILL.md                         # Skill 主入口规范（渐进式披露）
├── README.md / README.zh-CN.md      # 中英文图文展示文档
├── assets/                          # 运行时静态资产（渲染时内联打包进零 CDN 单文件 HTML）
│   ├── icon.svg                     # 专属几何图标（README 与 HTML 标签页 Favicon）
│   ├── report.css                   # 5 主题 WCAG AA 编辑部风样式表
│   └── report.js                    # 中英切换、无感目录分隔线、主题与导出交互控制器
├── scripts/                         # 确定性零 Key Python 核心流水线
│   ├── _common.py                   # URL/DOI/arXiv 规范化、中英文相似度、安全与通用 CLI 辅助
│   ├── ledger.py                    # 原子化运行台账、证据卡状态机与 AI 交接导出 CLI
│   ├── harvester.py                 # 中英双语 L0 + L1 多源并发采集器
│   ├── fetcher.py                   # 高韧性正文抽取器（AutoThrottle、自适应定位、SSRF 防护）
│   ├── scorer.py                    # 七维分意图打分、CJK/EN 去重、RRF 与单根域上限
│   ├── gate_check.py                # 广度 -> 覆盖度 -> 终稿审计三阶段硬门禁
│   ├── visualizer.py                # 中英双语 5 主题单文件 HTML 报告生成器
│   └── registry_cli.py              # 动态寻源、七维矩阵审计、订阅源巡检与 OPML 2.0
├── references/                      # 按运行模式按需加载的操作手册、评分细则与报告模板
├── resources/                       # 紧凑全领域通用配置 + 可扩展领域加速包 domain_packs/
├── examples/                        # 检索计划、动态寻源与证据卡标准 JSON 示例
├── docs/images/                     # README 效果展示截图
└── tests/
    └── test_pipeline.py             # 31 项单元、安全、Skill 规范与全链路门禁测试
```

---

## 🛡️ 安全防护（SSRF 与不可信网页隔离）

正文抓取层内置 SSRF 与协议校验（拦截回环地址、RFC 1918 内网、云元数据地址及字面量 `198.18.0.0/15`，覆盖重定向跳转）。所有外部抓取的网页正文在清洗零宽/双向隐蔽字符后经过中英文 Prompt Injection 模式扫描，严格隔离在 `<untrusted_source_data>` 边界中并对内嵌闭合标签做无害化转义；若被引用的信源触发注入警示，终稿必须显式披露，否则 `gate_check.py --stage report` 将拦截交付。可视化 HTML 报告内置 XSS 转义、不安全 URI 过滤及全 10 套配色的 WCAG AA 对比度校验。详情参见 [SECURITY.md](./SECURITY.md)。

---

## 🧪 运行测试与参与贡献

```bash
pip install -e ".[dev]"
pytest -v
```

欢迎提交 PR 或 Issue，尤其欢迎贡献新的领域加速包（`resources/domain_packs/`）与零 Key 垂直采集器！详见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

---

## 📄 开源协议与致谢

本项目基于 [MIT License](./LICENSE) 开源。

核心算法与工程治理设计吸收了开源社区中多个高星活跃项目的优秀实践，包括 `mvanhorn/last30days-skill`、`bytedance/deer-flow`、`affaan-m/ECC`、`obra/superpowers`、`D4Vinci/Scrapling`、`assafelovic/gpt-researcher` 与 `LearningCircuit/local-deep-research`。完整署名见 [NOTICE](./NOTICE)。
