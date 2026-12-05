<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**面向 AI Agent 的防偷懒信息源搜罗、高韧性抓取、两段式打分、引用审计与中英双语可视化报告 Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

[English](./README.md) | **简体中文**

[产出物与界面](#产出物与界面) · [系统架构](#系统架构) · [安装与使用](#安装与使用) · [运行模式](#运行模式) · [安全防护](#安全防护)

<br />

<img src="./docs/images/report-zh-light.png" alt="Deep Intel Curator 中文浅色编辑部风可视化 HTML 报告" width="100%" />

<sub><em>基于真实调研一键生成的零 CDN 单文件 HTML 报告：大屏自适应排版、可点击 <code>[E#]</code> 引用核验、左右可切换无感折叠目录、5 套主题与顶栏最右侧 <code>EN / 中</code> 切换。</em></sub>

</div>

---

## 解决什么问题

直接让 AI 去“搜索并总结某个领域”，通常会出现两类结构性失效：

- **检索偷懒**：只搜 1–2 个浅层关键词、仅凭搜索引擎两行摘要下结论、跳过一手论文或官方文档、缺少反面质疑便提前收尾。
- **上下文降智**：SEO 内容农场、洗稿搬运和原始 HTML 直接灌入上下文，导致引用幻觉与确认偏误。

**Deep Intel Curator** 不依赖口头 Prompt，而是用确定性 Python 脚本、磁盘台账与三阶段硬门禁（`广度 -> 覆盖度 -> 终稿`）在工程层约束完整调研流程。默认零付费 API Key，覆盖全领域。

---

## 产出物与界面

每次验收并归档的调研，根目录只保留**面向用户的核心交付物**和一份自动生成的 `README.md` 导航说明，所有流水线中间状态、原文缓存与审计账本统一收纳至 `_workspace/`：

```text
runs/<date>_<topic>/
├── README.md            # 自动生成的使用导航：先看哪个、文件大小与各文件适用场景
├── report_visual.html   # 阅读首选：零 CDN 单文件可视化报告（中英切换、图表、信源筛选）
├── report.md            # 带 [E#] 引用核验的完整 Markdown 报告（适合归档、二次编辑）
├── report_en.md         # 可选英文伴随版 Markdown
├── ai_handoff.md        # 面向下游 AI / Agent 的高信噪比 XML 语义交接包
└── _workspace/          # 内部流水线状态、fulltexts/ 原文与审计账本（日常阅读可忽略）
```

### 中英双语阅读页（`正文 / Report`）

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/report-zh-light.png" alt="中文浅色报告与左侧目录" />
      <p align="center"><sub><b>中文 · 报刊浅色 · 左侧目录</b> — 正文纯净聚焦核心结论，支持目录左右切换、1px 无感竖线拖拽调宽/一键收起及横线折叠标题栏。</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/report-en-dark.png" alt="英文深色报告与右侧目录" />
      <p align="center"><sub><b>英文 · 报刊深色 · 右侧目录</b> — 点击顶栏最右侧 <code>EN / 中</code> 即时切换全量 UI、图表标签与完整双语正文（自动识别同目录 <code>report_en.md</code> / <code>report_zh.md</code>）。</sub></p>
    </td>
  </tr>
</table>

- **一键中英文切换**：顶栏最右侧 `EN / 中` 按钮记忆用户偏好，同步切换导航、KPI、SVG 图表 `<tspan>` 坐标轴与图例、筛选器、引用浮窗，并在存在伴生译稿时完整切换正文、目录、洞察与审计页。
- **大屏自适应排版**：视口流式缩放 + 顶栏一键切换页面大小（`标准 / 宽屏 / 铺满`），兼顾笔记本与 27 寸以上外接显示器。
- **克制的顶栏控件**：单点展开 **5 套 WCAG AA 配色主题**（`报刊 / 瑞士 / 北欧 / 宣纸 / 黑白`）、浅色/深色/跟随系统开关、专属离线 SVG 标签页图标与 PDF 打印排版。
- **无感目录分隔线**：支持目录左右互换；中间 1px 极细竖线支持拖拽调宽、拖至边缘自动折叠或点击一键收起/展开；标题下方横线支持收起/展开目录标题栏。

### 内容可视化（`洞察 / Insights`）与全景信源（`信源 / Sources`）

<table>
  <tr>
    <td width="50%">
      <img src="./docs/images/insights-dashboard.png" alt="洞察页内容可视化分析" />
      <p align="center"><sub><b>洞察（Insights）</b> — 聚焦报告内容本身：核心论点卡片、自动提炼的关键量化指标（点击跳转正文）、章节深度与引用密度图、高频实体图谱及核心对比矩阵汇总。</sub></p>
    </td>
    <td width="50%">
      <img src="./docs/images/sources-analytics.png" alt="信源页多维可视化图表与证据台账" />
      <p align="center"><sub><b>信源（Sources）</b> — 整合全部信源图表与可检索证据台账：5 项核心 KPI、规则分 vs 精读分象限散点、四类生态环形图、五维视角雷达、可点击 5×4 交叉热力矩阵、时效时间线、Top-12 排行与 CSV 导出。</sub></p>
    </td>
  </tr>
</table>

### 运行治理（`审计 / Audit`）与 AI 交接导出

<img src="./docs/images/audit-ai-handoff.png" alt="审计页筛选漏斗、反面证据表与一键导出 AI 交接菜单" width="100%" />

- **正文与运行态解耦**：反面证据争议矩阵、信息盲区披露、筛选漏斗、淘汰记录、检索轨迹与原始附录统一收纳至 **`审计`**，避免干扰正文阅读。
- **面向其他 AI 的结构化导出**：点击顶栏 **AI 交接导出**按钮（或运行 `ledger.py export-ai --format md|json`），一键下载或复制带 XML 语义分块、已核验结论、`[E#]` 链接映射与盲区说明的 `.md` / `.json` 文件，方便交付给其他 AI 继续下一步工作。

---

## 系统架构

单行水平流水线，由 `scripts/gate_check.py` 的三道确定性硬门禁串联：

```mermaid
flowchart LR
    S1["1. 寻源与规划\n5 视角 · 4 生态原型"]
    S2["2. 采集与初筛\nL0/L1 + 七维 RRF"]
    S3["3. 抓全文与精读\n正文抽取 + 证据卡"]
    S4["4. 整合撰写\n绑定 [E#] 引用终稿"]
    S5["5. 交付与沉淀\n双语 HTML · AI 交接 · OPML"]

    S1 --> S2
    S2 -->|"Gate 1: 广度门禁"| S3
    S3 -->|"Gate 2: 覆盖度门禁"| S4
    S4 -->|"Gate 3: 终稿审计"| S5
    S3 -. "定向 Delta 补搜 (最多 2 轮)" .-> S2
```

- **Gate 1（`breadth`）**：抓取全文前先校验动态寻源、中英双语覆盖、四类生态原型均衡度与单根域上限（`<= 28%`）。
- **Gate 2（`coverage`）**：校验独立信源家族数、一手信源占比、反面证据数量与全文精读率；不达标则返回精确缺口 JSON，驱动最多 2 轮定向 Delta 补搜。
- **Gate 3（`report`）**：逐条核验正文 `[E#]` 引用是否存在于 `evidence_cards.jsonl`，拦截截断占位符与密钥泄漏，并强制披露触发注入警示的信源。

### 关键工程机制

| 常见失效点 | 本项目实现 |
| :--- | :--- |
| 单一视角浅搜、被预设站点锁死 | **全领域动态寻源 + 可扩展领域包**：Stage 1a（`discover-plan` + `register-sources`）为任意领域自动摸底权威机构、数据库、垂直媒体与实战社区；高频领域自动加载可选加速包（如 `resources/domain_packs/tech_ai_coding.yaml`）。 |
| 只看摘要、抓取易限流或改版失效 | **高韧性正文引擎（`scripts/fetcher.py`）**：按域响应延迟自适应 `DomainAutoThrottle`、`429/503` `Retry-After` 退避、自适应正文结构指纹重定位（`domain_fingerprints.json`）、保留 Markdown `<table>` 与中文编码探测、arXiv HTML5/PDF 直抽、可选 `--respect-robots`、离线 `--cache-html` / `--replay-cache` 与 `fetcher.py links`（网页/Sitemap 规范链接提取）。 |
| SEO 农场刷屏与单平台霸榜 | **七维分意图打分 + 去重 + RRF（`scripts/scorer.py`）**：按意图动态加权 7 项信源因子、自动淘汰 `Tier D` 农场、中英文近重复聚类、RRF 融合（`K=60`）、单根域占比 `<= 28%` 上限，并按五视角 × 四原型保底选池。 |
| 大模型拍脑袋打分漂移 | **两段式可解释 100 分**：Python 确定性规则分（`0–50`）+ LLM 原文分批精读分（`0–50`，未读全文时论证严谨度硬上限 `<= 8.0`）→ `S (85–100) / A (70–84) / B (55–69) / DROP (< 55)`。 |
| 每次调研从零开始 | **自进化信源库飞轮（`scripts/registry_cli.py`）**：自动提名 S/A 级新域名（附探测到的 RSS/Atom 地址）、订阅源 `health-check` 巡检、跨轮 `ledger.py diff` 与 OPML 2.0 导出。 |
| 产物目录杂乱无主次 | **工作区隔离与自动 `README.md`（`ledger.py finalize`）**：根目录仅保留用户交付物和自动生成的使用说明 `README.md`，所有机器台账（`*.jsonl`、`fulltexts/`、配置清单）隔离至 `_workspace/`，并自动清理临时批处理文件（完全向后兼容旧版扁平运行目录）。 |

---

## 安装与使用

遵循开放 [Agent Skills（`SKILL.md`）](https://agentskills.io) 规范，原生兼容 **Antigravity**、**Claude Code**、**Cursor**、**Codex** 等主流 AI Agent。

### 1. 安装

**通过 Skills CLI 一键安装：**

```bash
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4
```

**源码安装：**

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .                 # 核心依赖（零付费 API Key）
# pip install -e ".[full]"       # 可选：trafilatura, feedparser, httpx, yt-dlp
# pip install -e ".[scrapling]"  # 可选：Scrapling 增强抓取器
```

<details>
<summary>手动注册到各主流 AI Agent 的目录路径</summary>

- **Antigravity（全局生效）**：软链接 / Junction 或复制到 `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor（项目级）**：放置于项目根目录 `.agents/skills/deep-intel-curator`
- **Claude Code**：放置于 `~/.claude/skills/deep-intel-curator` 或 `.claude/skills/deep-intel-curator`

</details>

### 2. 在对话中触发

安装后直接向 Agent 提出需求：

- *“用 `deep-intel-curator` 的 `deep-dive` 模式，深度调研 2026 年主流本地知识库方案的技术路线与优劣，并生成中英双语可视化 HTML 报告。”*
- *“用 `deep-intel-curator` 的 `radar` 模式，汇总近 14 天具身智能领域的高信号动态。”*
- *“用 `deep-intel-curator` 的 `ultra` 模式，评估生产级 RAG 向量数据库选型，附红蓝对抗反面证据。”*
- *“用 `deep-intel-curator` 的 `source-hunt` 模式，搜罗并实测分布式系统领域最值得订阅的一手信息源，导出 OPML。”*

### 3. 独立 CLI 流水线参考

<details>
<summary>展开完整 9 步独立命令行流程</summary>

```bash
# 1. 初始化运行目录（自动锁定当前日期作为时间锚点）
python scripts/ledger.py init --topic "AI Agent 记忆架构" --mode deep-dive --out-dir runs

# 2. 注册 5 维正交检索矩阵
python scripts/ledger.py plan --run-dir runs/<run_id> --file examples/sample_plan.json

# 3. 中英双语并发采集（自动按领域包路由）
python scripts/harvester.py harvest --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30 --limit 10 --run-dir runs/<run_id>

# 4. 七维分意图打分 + RRF + Gate 1（广度门禁）
python scripts/scorer.py score --run-dir runs/<run_id>
python scripts/gate_check.py --stage breadth --run-dir runs/<run_id>

# 5. 正文抽取与防注入隔离
python scripts/fetcher.py fetch --run-dir runs/<run_id>

# 6. 四原型均衡分批精读 + Gate 2（覆盖度门禁）
python scripts/ledger.py next-batch --run-dir runs/<run_id> --size 6 --include-preview
python scripts/ledger.py add-evidence --run-dir runs/<run_id> --file examples/sample_evidence_cards.json
python scripts/gate_check.py --stage coverage --run-dir runs/<run_id>

# 7. 导出信源透明表与整合简报至 _workspace/，校验完整性 + Gate 3（终稿审计）
python scripts/ledger.py export-bib --run-dir runs/<run_id> --out runs/<run_id>/_workspace/bib_appendix.md
python scripts/ledger.py export-brief --run-dir runs/<run_id> --out runs/<run_id>/_workspace/synthesis_brief.md
python scripts/ledger.py verify-integrity --run-dir runs/<run_id>
python scripts/gate_check.py --stage report --run-dir runs/<run_id> --report runs/<run_id>/report.md

# 8. 生成中英双语可视化 HTML 报告、AI 交接文件并收尾归档运行目录
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md
python scripts/ledger.py finalize --run-dir runs/<run_id>

# 9. 信源库沉淀：查看配置、提名新域名、存活巡检、历史运行管理/对比与 OPML 2.0 导出
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --out-dir runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

</details>

---

## 运行模式

| 模式 | 适用场景 | 独立信源硬门槛 | 核心产出物 |
| :--- | :--- | :---: | :--- |
| `deep-dive` *（默认）* | 技术路线调研、行业格局分析、产品选型评估 | ≥ 12 独立家族 *（一手源 ≥ 30%，反证 ≥ 2）* | 带 `[E#]` 引用校验的深度报告 + 信源透明表 + 盲区披露 |
| `ultra` | 立项尽调、关键架构决策等高风险场景 | ≥ 20 独立家族 + 并行 Subagent + 红蓝审稿 | 完整证据审计台账 + 红蓝对抗修订版报告 + 可视化 HTML |
| `radar` | 近 7–30 天前沿热点、社区风向与高信号动态 *（14 天半衰期）* | ≥ 8 独立家族 | 跨源印证高分资讯榜 + 趋势信号提炼 |
| `source-hunt` | 挖掘并实测某垂直领域最值得长期订阅的一手信息源 | ≥ 15 个经实时抓取验证的信源 | S/A/B 分级信源图谱 + 标准 OPML 2.0 订阅文件 |

---

## 零配置与渐进增强

默认无需任何付费 API Key，配置可选环境变量或扩展依赖后自动启用增强能力。

| 层级 | 配置要求 | 能力说明 |
| :--- | :--- | :--- |
| **L0 零配置默认层** | 无 | 宿主联网搜索 + 免费 OpenAlex（2.5 亿+全学科文献）、HN、arXiv、GitHub、Reddit、V2EX、掘金、Dev.to、内置 RSS/Atom（支持 `rsshub://` 简写）+ arXiv HTML5 / 自适应 `BeautifulSoup` / `trafilatura` / Jina Reader 回退 |
| **L1 可选增强层** | 按需配置 `SEARXNG_URL`、`TAVILY_API_KEY`、`EXA_API_KEY`、`BRAVE_API_KEY`、`GITHUB_TOKEN`；可选 `scrapling`（`--use-scrapling`）或 `crawl4ai`（`--use-crawl4ai`） | `harvester.py --channels default` 自动识别启用；`fetcher.py` 支持 `--respect-robots`、离线 `--cache-html` / `--replay-cache` 与 `fetcher.py links`（网页/Sitemap 规范链接提取） |
| **L2 生态扩展层** | 标准 RSS / OPML 及宿主级 MCP | 通过 OPML 2.0 与 Folo、RSSHub 互通；可按需搭配外部 MCP（如 Firecrawl、TrendRadar） |

---

## 项目结构

遵循 [Agent Skills（`agentskills.io`）](https://agentskills.io) 渐进式披露结构：轻量 `SKILL.md` 入口（< 230 行）、确定性脚本、按需加载操作手册、紧凑 YAML 配置与独立静态前端资产。

```text
deep-intel-curator/
├── SKILL.md                         # Skill 主入口规范（渐进式披露）
├── README.md / README.zh-CN.md      # 中英文文档
├── assets/                          # 运行时静态资产（渲染时内联打包进零 CDN 单文件 HTML）
│   ├── icon.svg                     # 专属几何图标（README 与 HTML 标签页 Favicon）
│   ├── report.css                   # 5 主题 WCAG AA 编辑部风样式表
│   └── report.js                    # 中英切换、无感目录分隔线、主题与导出控制器
├── scripts/                         # 零 Key Python 核心流水线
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

## 安全防护

正文抓取层内置 SSRF 与协议校验（覆盖重定向跳转，拦截回环地址、RFC 1918 内网、云元数据地址及字面量 `198.18.0.0/15`）。所有外部网页正文在清洗零宽/双向隐蔽字符后经过中英文 Prompt Injection 扫描，严格隔离在 `<untrusted_source_data>` 边界中并对内嵌闭合标签做无害化转义；若引用了触发注入警示的信源，终稿必须显式披露。可视化 HTML 报告内置 XSS 转义、不安全 URI 过滤及全 10 套配色的 WCAG AA 对比度校验。详情见 [SECURITY.md](./SECURITY.md)。

---

## 测试与贡献

```bash
pip install -e ".[dev]"
pytest -v
```

欢迎提交 PR 或 Issue，尤其欢迎贡献新的领域加速包（`resources/domain_packs/`）与零 Key 垂直采集器。详见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

---

## 开源协议与致谢

基于 [MIT License](./LICENSE) 开源。

核心算法与工程治理设计参考了 `mvanhorn/last30days-skill`、`bytedance/deer-flow`、`affaan-m/ECC`、`obra/superpowers`、`D4Vinci/Scrapling`、`assafelovic/gpt-researcher` 与 `LearningCircuit/local-deep-research` 等开源项目。完整署名见 [NOTICE](./NOTICE)。
