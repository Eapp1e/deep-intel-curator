<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**面向 AI Agent 的防偷懒信息源搜罗、筛选、两段式打分与引用审计整合 Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skill](https://img.shields.io/badge/Standard-Agent%20Skills%20(SKILL.md)-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

[English](./README.md) | **简体中文**

</div>

---

## 为什么需要 Deep Intel Curator？

直接让 AI 去“搜索并总结某个领域的最新资讯或技术方案”时，极易出现两类结构性失效：

- **检索偷懒**：只搜 1–2 个浅层关键词、仅凭搜索引擎两行摘要下结论、跳过一手官方文档/论文、缺少反面质疑视角便草草收尾。
- **上下文降智**：SEO 内容农场、全网洗稿搬运和原始 HTML 直接灌入主对话窗口，导致注意力稀释、软文与一手源混淆、甚至出现引用幻觉与确认偏误。

**Deep Intel Curator** 不依赖“请认真搜索、不要偷懒”这类脆弱的口头 Prompt，而是通过**确定性 Python 脚本台账 + 两段式可解释打分 + 双阶段硬门禁**，在工程层面根治偷懒与降智：

| 传统 AI 搜索痛点 | `deep-intel-curator` 的工程化解法 |
| :--- | :--- |
| 单一视角浅搜、被预设站点局限 | **全领域通用动态寻源 + 热门领域加速包**：核心不写死垂直站点，任何领域（金融、医疗、法律、消费、设计、人文等）在 Stage 1a 通过 `discover-plan` + `register-sources` 自动摸底该领域的权威机构、数据库、垂直媒体与实战社区；同时在 **AI / 科技 / 学术 / 编程** 等高频领域自动加载 `resources/domain_packs/tech_ai_coding.yaml` 加速包（`GitHub`、`Hugging Face`、`arXiv`、`OpenReview`、`Linux.do`、`V2EX`、`HN` 等） |
| 只看摘要不读原文 | **分级正文穿透抽取**：`fetcher.py` 将清洗后的 Markdown 落盘，`fulltext_read` 比例直接纳入覆盖度硬门禁校验 |
| SEO 农场刷屏与单平台霸榜 | **分意图七维打分 + 中英文近重复聚类 + RRF + 单根域上限**：`scorer.py` 剔除内容农场与营销引流帖、给无投票源（如 arXiv）提供均势补偿、限制单根域占比 ≤ 28%，并按五视角 × 四原型双层保底选池 |
| 大模型拍脑袋打分漂移 | **两段式可解释 100 分体系**：Python 确定性规则初筛（0–50 分）+ LLM 原文分批精读深度评估（0–50 分） |
| 提前收尾、编造链接、截断敷衍 | **三阶段硬门禁脚本**：`gate_check.py` 依次执行 `--stage breadth`（广度门禁）→ `--stage coverage`（覆盖度门禁与 Delta 补搜）→ `--stage report`（终稿引用审计、防截断与注入披露） |
| 每次调研从零开始、信源无法沉淀 | **自进化信源库飞轮**：`registry_cli.py` 自动提名本次新发现的 S/A 级优质信源写入 `sources_registry.yaml`，并支持 OPML 2.0 双向导出 |
| 纯文本长报告难复核、分享或交给下游 AI 衔接 | **可选极简双语多主题可视化 HTML 报告 & AI 交接导出**：`visualizer.py` 将 `assets/report.css` 与 `assets/report.js` 内联打包为零 CDN 依赖的自适应单页报告，支持**一键中英文无缝切换**（顶栏 `EN` / `中`，全量界面、图表、筛选与提示词双语联动，同目录存在 `report_en.md` / `report_zh.md` 时自动切换完整双语正文/目录/洞察）、一键切换页面大小（`标准 / 宽屏 / 铺满`）；默认 **`正文`** 页纯净聚焦报告成果，目录支持左右切换与极致无感竖/横分隔线拖拽调宽及点击收起展开；独立 **`洞察`** 页聚焦报告正文内容可视化；**`信源`** 页整合全部信源质量图表与可检索台账；**`审计`** 页收纳反面证据/信息盲区/筛选漏斗/淘汰与检索轨迹；顶栏提供聚合单点 5 主题配色选择器、专属离线 Favicon，以及一键导出/复制 **AI 交接文件**（`ledger.py export-ai` 同步支持 CLI 导出 `.md` / `.json`） |

---

## 核心架构与六阶段流水线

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
    GATE0 -->|"Exit 0 通过"| FETCH["fetcher.py: 分级正文抽取 (arXiv HTML5 / PDF / HTML)\n+ SSRF 防护与隐蔽 Prompt Injection 隔离"]
    FETCH --> S3B["Stage 3b: 四原型均衡分批精读打分 (0–50分)\nledger.py next-batch -> 结构化证据卡 (E1..En)"]
    S3B --> GATE1{"Gate 2: 覆盖度硬门禁\n(gate_check.py --stage coverage)"}
    GATE1 -->|"Exit 2 未达标 (最多2轮)"| DELTA["输出精确缺口JSON -> 定向 Delta 补搜"]
    DELTA --> S2B
    GATE1 -->|"Exit 0 通过"| S5["Stage 5: 基于磁盘证据卡整合撰写\n(export-brief + ultra 模式红蓝对抗审校)"]
    S5 --> GATE2{"Gate 3: 终稿审计硬门禁\n(gate_check.py --stage report)"}
    GATE2 -->|"Exit 1 不通过 (最多3轮自愈)"| S5
    GATE2 -->|"Exit 0 验收通过"| S6["Stage 6: 交付报告 + 可选 5 主题可视化 HTML\n+ 高分新源提名 (OPML 2.0) 与跨轮对比"]
```

---

## 四大运行模式

| 模式 | 适用场景 | 独立信源硬门槛 | 核心产出物 |
| :--- | :--- | :---: | :--- |
| **`deep-dive`** *（默认）* | 技术路线调研、行业格局分析、产品选型评估 | ≥ 12 独立信源家族（一手源 ≥ 30%，反证 ≥ 2） | 带 `[E#]` 引用校验的深度报告 + 信源评分透明表 + 信息盲区披露 |
| **`ultra`** | 立项尽调、关键架构决策等高风险场景 | ≥ 20 独立信源家族 + 并行 Subagent + 红蓝审稿 | 完整证据审计台账 + 红蓝对抗修订版决策报告 |
| **`radar`** | 近 7–30 天前沿热点、社区风向与高信号动态（14 天半衰期） | ≥ 8 独立信源家族 | 跨源印证高分资讯榜 + 趋势信号提炼 |
| **`source-hunt`** | 挖掘并实测某垂直领域最值得长期订阅的一手信息源 | ≥ 15 个经实时抓取验证的信源 | S/A/B 分级信源图谱 + 标准 OPML 2.0 订阅文件 |

---

## 两段式可解释打分模型（0–100 分）

$$\text{总分}(0\text{–}100) = \text{Python 规则初筛分}(0\text{–}50) + \text{LLM 精读深度分}(0\text{–}50)$$

- **第一段：Python 确定性规则分（`scripts/scorer.py`，0–50 分）**
  - **七维分意图信源质量分（0–20 分）**：融合通用核心权重（`resources/source_matrix.yaml`）、动态发现的该领域权威源（`discovered_sources.json`）、可选热门领域加速包（`resources/domain_packs/tech_ai_coding.yaml`）与 `domain_tiers.yaml`，按权威度、全面度、讨论量、信息产出量、信噪比、时效响应、一手可核验度七维加权，随 `--intent` 动态调整权重；`Tier D` 内容农场自动淘汰。
  - **动态半衰期时效分（0–10 分）**：$10 \times 2^{-\Delta t / H}$（`radar` 取 $H=14\text{天}$；`deep-dive`/`ultra` 取 $H=180\text{天}$）。
  - **RRF 跨源融合与分平台互动分（0–15 分）**：跨检索流倒数排名融合（$K=60$）+ 分平台 $\log(1+x)$ 归一化互动热度（对无投票按钮的学术/官方源提供中性均势补偿）。
  - **信号密度启发分（0–5 分）**：对含实测数据/代码/论文/一手制品加分，对标题党、软广与引流帖扣分。
- **第二段：LLM 原文精读深度分（`references/scoring-rubric.md`，0–50 分）**
  - **信息增量（0–20 分）** + **论证严谨度（0–15 分）** + **深度与可操作性（0–15 分）**。
- **综合分级**：**S 级（85–100，核心支柱）** · **A 级（70–84，重要支撑）** · **B 级（55–69，背景参考）** · **DROP（< 55，记入淘汰统计）**。

---

## 安装与部署

本项目严格遵循开放 **Agent Skills（`SKILL.md`）** 规范，原生兼容 **Antigravity**、**Claude Code**、**Cursor**、**Codex** 等主流 AI Agent 宿主。

### 1. 克隆仓库并安装基础依赖

```bash
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .
```

如需更强本地正文抽取与扩展解析（`trafilatura`、`feedparser`、`httpx`、`yt-dlp`），可安装完整版依赖：

```bash
pip install -e ".[full]"
```

### 2. 注册到你的 AI Agent

- **Antigravity（全局生效）**：将仓库目录软链接 / Junction 或复制到 `~/.gemini/config/skills/deep-intel-curator`
- **Antigravity / Codex / Cursor（项目级）**：放置于项目根目录 `.agents/skills/deep-intel-curator`
- **Claude Code**：放置于 `~/.claude/skills/deep-intel-curator` 或 `.claude/skills/deep-intel-curator`

---

## 快速上手

### 方式一：在 AI 对话中直接触发

安装完成后，直接向 Agent 提出需求即可自动激活对应模式：

- *“用 `deep-intel-curator` 的 `deep-dive` 模式，深度调研 2026 年主流本地知识库方案的技术路线与优劣。”*
- *“用 `deep-intel-curator` 的 `radar` 模式，汇总近 14 天具身智能领域的高信号动态。”*
- *“用 `deep-intel-curator` 的 `source-hunt` 模式，帮我搜罗并实测分布式系统领域最值得订阅的一手信息源，导出 OPML。”*

### 方式二：命令行独立运行与调试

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

# 5. SSRF 防护正文抽取（支持 arXiv HTML5 全文直抽、PDF/RSS/日期自动探测与隐蔽注入隔离）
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

# 8. （可选）一键生成极简中英双语 5 主题可视化 HTML 报告，及面向下游 AI 的结构化交接文件（.md / .json）
#    （同目录放置 report_en.md 或 report_zh.md 即可自动开启完整双语正文切换，也可用 --report-en / --lang 指定）
python scripts/visualizer.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
python scripts/ledger.py export-ai --run-dir runs/<run_id> --format md --out runs/<run_id>/ai_handoff.md

# 9. 查看偏好配置、自动提名高分域名、订阅源存活巡检、多轮运行管理/对比与导出 OPML 2.0
python scripts/registry_cli.py profile
python scripts/registry_cli.py nominate --run-dir runs/<run_id>
python scripts/registry_cli.py health-check
python scripts/ledger.py list-runs --runs-root runs
python scripts/ledger.py diff --old runs/<prev_run_id> --new runs/<run_id> --format md
python scripts/registry_cli.py export-opml --out curated_sources.opml
```

---

## 零配置开箱与渐进式增强

| 层级 | 配置要求 | 能力说明 |
| :--- | :--- | :--- |
| **L0 零配置默认层** | 无需任何付费 API Key | 宿主联网搜索 + 免费 **OpenAlex**（2.5 亿+全学科同行评审文献）/ HN / arXiv / GitHub / Reddit / V2EX / 掘金 / Dev.to / 内置 RSS & Atom（支持 `profile.yaml` 配置 `rsshub://` 简写）+ arXiv HTML5 / `BeautifulSoup` / `trafilatura` / Jina Reader 正文抽取 |
| **L1 可选环境变量增强** | 按需配置 `SEARXNG_URL`、`TAVILY_API_KEY`、`EXA_API_KEY`、`BRAVE_API_KEY`、`GITHUB_TOKEN`；可选 `scrapling`（`--use-scrapling`）/ `crawl4ai`（`--use-crawl4ai`） | `harvester.py --channels default` 自动识别已配置引擎增强召回；`fetcher.py` 内置按域 AutoThrottle、自适应结构定位、可选 `--respect-robots`、离线 `--cache-html`/`--replay-cache` 与 `fetcher.py links`（网页/Sitemap 规范链接提取） |
| **L2 生态外接扩展** | 标准 RSS / OPML 及宿主级 MCP | 通过 OPML 2.0 与 **Folo**、**RSSHub** 互通；可在宿主层按需挂载外部 MCP（如 **Firecrawl**、**TrendRadar**） |

---

## 项目目录结构

```text
deep-intel-curator/
├── SKILL.md                         # Skill 主入口规范（渐进式披露）
├── README.md / README.zh-CN.md      # 中英文双语文档
├── assets/
│   ├── icon.svg                     # Skill 专属几何图标（用于 README 及 HTML 报告标签页 Favicon）
│   ├── report.css                   # 可视化报告样式表（渲染时内联打包进零 CDN 单文件 HTML）
│   └── report.js                    # 可视化报告交互脚本（中英文切换、目录分隔线、主题、导出）
├── pyproject.toml                   # 项目元数据与可选依赖声明
├── scripts/
│   ├── _common.py                   # URL/DOI/arXiv 规范化、中英文相似度、安全与通用 CLI 辅助
│   ├── ledger.py                    # 确定性运行台账与状态机 CLI
│   ├── harvester.py                 # 零 Key + L1 多源并发采集器
│   ├── fetcher.py                   # 分级正文 Markdown 抽取 + 防 Prompt Injection 隔离
│   ├── scorer.py                    # 七维分意图打分、黑名单过滤、CJK/EN 去重、RRF 与单根域上限
│   ├── gate_check.py                # 广度 -> 覆盖度 -> 终稿审计三阶段硬门禁
│   ├── visualizer.py                # 极简中英双语 5 主题编辑部风可视化 HTML 报告生成器（纯 SVG 零 CDN）
│   └── registry_cli.py              # 七维矩阵审计、广度矩阵规划、白名单管理与 OPML 2.0 同步
├── references/                      # 按运行模式按需加载的操作手册
│   ├── workflow-deep-dive.md
│   ├── workflow-radar.md
│   ├── workflow-source-hunt.md
│   ├── scoring-rubric.md
│   └── report-templates.md
├── resources/                       # 全领域通用配置 + 可扩展热门领域加速包
│   ├── source_matrix.yaml           # 通用七维评估权重、四大普适信源象限与跨领域通用平台
│   ├── domain_packs/
│   │   └── tech_ai_coding.yaml      # AI / 科技 / 学术 / 编程热门领域优化加速包
│   ├── sources_registry.yaml        # 预置中英文高信号种子 RSS/官方源
│   ├── domain_tiers.yaml            # S/A/B/C 域名权威度分级与内容农场黑名单
│   └── profile.yaml                 # 默认模式、语种及外接集成配置
├── examples/                        # 检索计划、动态寻源与证据卡标准 JSON 示例
└── tests/
    └── test_pipeline.py             # 30 项单元、安全与全链路防偷懒门禁测试
```

---

## 运行测试

```bash
pip install -e ".[dev]"
pytest -v
```

---

## 安全防护（SSRF 与不可信网页隔离）

正文抓取层内置 SSRF 与协议校验（拦截回环地址、RFC 1918 内网、云元数据地址及字面量 `198.18.0.0/15`，覆盖重定向跳转）。所有外部抓取的网页正文在清洗零宽/双向隐蔽字符后经过中英文 Prompt Injection 模式扫描，被严格隔离在 `<untrusted_source_data>` 边界中并对内嵌闭合标签做无害化转义；若被引用的信源触发注入警示，终稿必须显式披露，否则 `gate_check.py --stage report` 将拦截交付。可视化 HTML 报告内置 XSS 转义与不安全 URI 过滤。详情参见 [SECURITY.md](./SECURITY.md)。

---

## 开源协议与致谢

本项目基于 [MIT License](./LICENSE) 开源。

核心算法与工程治理设计吸收了开源社区中多个高星活跃项目的优秀实践，包括 `mvanhorn/last30days-skill`、`bytedance/deer-flow`、`affaan-m/ECC`、`obra/superpowers`、`D4Vinci/Scrapling`、`assafelovic/gpt-researcher` 与 `LearningCircuit/local-deep-research`。完整署名见 [NOTICE](./NOTICE)。
