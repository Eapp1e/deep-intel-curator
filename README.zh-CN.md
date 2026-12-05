<div align="center">

<img src="./assets/icon.svg" alt="Deep Intel Curator" width="72" height="72" />

# Deep Intel Curator

**轻量级单入口 Agent Skill：强制多源搜罗、高韧性抓取、两段式打分、引用审计与中英双语可视化报告**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills](https://img.shields.io/badge/Standard-Agent%20Skills-10B981.svg)](./SKILL.md)
[![CI](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml/badge.svg)](https://github.com/Eapp1e/deep-intel-curator/actions/workflows/ci.yml)

[English](./README.md) | **简体中文**

[产出物与界面](#产出物与界面) · [系统架构](#系统架构) · [安装与使用](#安装与使用) · [运行模式](#运行模式) · [安全防护](#安全防护)

<br />

<img src="./assets/previews/report-zh-light.png" alt="Deep Intel Curator 中文浅色编辑部风可视化 HTML 报告" width="100%" />

<sub><em>基于真实调研一键生成的零 CDN 单文件 HTML 报告：大屏自适应排版、可点击 <code>[E#]</code> 引用核验、左右可切换无感折叠目录、5 套主题与顶栏最右侧 <code>EN / 中</code> 切换。</em></sub>

</div>

---

## 解决什么问题

直接让 AI 去“搜索并总结某个领域”，通常会出现两类结构性失效：

- **检索偷懒**：只搜 1–2 个浅层关键词、仅凭两行摘要下结论、跳过一手文档或反面证据便提前收尾。
- **上下文降智**：SEO 内容农场、洗稿搬运和原始 HTML 灌入上下文，导致引用幻觉与确认偏误。

**Deep Intel Curator** 通过**单一统一 CLI（`scripts/curator.py`）**与三阶段硬门禁（`广度 -> 覆盖度 -> 终稿`）在工程层约束完整调研流程，默认零付费 API Key，覆盖全领域。

---

## 产出物与界面

每次归档后的运行目录保持极简——根目录只展示用户直接会打开的交付文件与一份自动生成的 `README.md` 导航，所有中间台账、原文缓存与审计记录隔离在 `_workspace/` 内：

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
      <img src="./assets/previews/report-zh-light.png" alt="中文浅色报告与左侧目录" />
      <p align="center"><sub><b>中文 · 报刊浅色 · 左侧目录</b> — 正文纯净聚焦核心结论，支持目录左右切换、1px 无感竖线拖拽调宽/一键收起及横线折叠标题栏。</sub></p>
    </td>
    <td width="50%">
      <img src="./assets/previews/report-en-dark.png" alt="英文深色报告与右侧目录" />
      <p align="center"><sub><b>英文 · 报刊深色 · 右侧目录</b> — 点击顶栏最右侧 <code>EN / 中</code> 即时切换全量 UI、图表标签与完整双语正文（自动识别同目录 <code>report_en.md</code> / <code>report_zh.md</code>）。</sub></p>
    </td>
  </tr>
</table>

- **一键中英文切换**：顶栏最右侧 `EN / 中` 按钮记忆用户偏好，同步切换导航、KPI、SVG 图表 `<tspan>` 标签、筛选器与引用浮窗；同目录存在伴生译稿时完整切换正文、目录、洞察与审计页。
- **克制的阅读控件**：大屏自适应缩放 + `标准 / 宽屏 / 铺满` 一键切换、单点 5 套 WCAG AA 主题（`报刊 / 瑞士 / 北欧 / 宣纸 / 黑白`）、浅色/深色/系统切换与 PDF 打印排版。
- **无感目录分隔线**：支持目录左右互换；1px 极细竖线兼顾拖拽调宽与一键收起/展开；标题下方横线可折叠目录标题栏。

### 内容可视化（`洞察 / Insights`）与全景信源（`信源 / Sources`）

<table>
  <tr>
    <td width="50%">
      <img src="./assets/previews/insights-dashboard.png" alt="洞察页内容可视化分析" />
      <p align="center"><sub><b>洞察（Insights）</b> — 核心论点卡片、自动提炼的关键量化指标（点击跳转正文）、章节深度与引用密度图、高频实体图谱及核心对比矩阵汇总。</sub></p>
    </td>
    <td width="50%">
      <img src="./assets/previews/sources-analytics.png" alt="信源页多维可视化图表与证据台账" />
      <p align="center"><sub><b>信源（Sources）</b> — 5 项核心 KPI、规则分 vs 精读分象限散点、四类生态环形图、五维视角雷达、可点击 5×4 交叉热力矩阵、时效时间线、Top-12 排行与 CSV 导出。</sub></p>
    </td>
  </tr>
</table>

### 运行治理（`审计 / Audit`）与 AI 交接导出

<img src="./assets/previews/audit-ai-handoff.png" alt="审计页筛选漏斗、反面证据表与一键导出 AI 交接菜单" width="100%" />

- **正文与运行态解耦**：反面证据争议矩阵、信息盲区披露、筛选漏斗、淘汰记录、检索轨迹与原始附录统一收纳至 **`审计`**，避免干扰正文阅读。
- **面向其他 AI 的结构化导出**：渲染时自动生成 `ai_handoff.md`（也可通过网页顶栏导出 `.md` / `.json`），包含 XML 语义分块、已核验结论、`[E#]` 链接映射与盲区说明，直接投喂给其他 AI 即可延续任务。

---

## 系统架构

单行水平流水线，全部命令收拢至 `scripts/curator.py`，由三道确定性硬门禁串联：

```mermaid
flowchart LR
    S1["1. 初始化与规划\n5 视角 · 4 生态原型"]
    S2["2. 采集与初筛\nL0/L1 + 七维 RRF"]
    S3["3. 抓全文与精读\n正文抽取 + 证据卡"]
    S4["4. 整合撰写\n绑定 [E#] 引用终稿"]
    S5["5. 渲染与交付\n双语 HTML · AI 交接 · README"]

    S1 --> S2
    S2 -->|"Gate 1: 广度门禁"| S3
    S3 -->|"Gate 2: 覆盖度门禁"| S4
    S4 -->|"Gate 3: 终稿审计"| S5
    S3 -. "定向 Delta 补搜 (最多 2 轮)" .-> S2
```

| 常见失效点 | 本项目实现 |
| :--- | :--- |
| 单一视角浅搜、被预设站点锁死 | **全领域动态寻源 + 可选领域包（`assets/sources.yaml`）**：`curator.py plan` 为任意领域自动生成寻源与双语广度矩阵；AI/科技/编程自动加载 `tech_ai_coding`。 |
| 只看摘要、抓取限流或改版失效 | **高韧性正文引擎（`scripts/fetch.py`）**：按域响应延迟自适应 `DomainAutoThrottle`、`429/503` `Retry-After` 退避、自适应正文指纹重定位（`domain_fingerprints.json`）、保留 `<table>` 与中文编码探测、arXiv HTML5/PDF 直抽、可选 `--respect-robots`、离线 `--cache-html` / `--replay-cache` 与 `--links`（网页/Sitemap 规范链接提取）。 |
| SEO 农场刷屏与单平台霸榜 | **七维分意图打分 + 去重 + RRF（`scripts/harvest.py`）**：动态加权 7 项信源因子、自动淘汰 `Tier D` 农场、中英文近重复聚类、RRF 融合（`K=60`）、单根域占比 `<= 28%` 上限，并按五视角 × 四原型保底选池。 |
| 大模型拍脑袋打分漂移 | **两段式可解释 100 分**：规则初筛分（`0–50`）+ 原文精读分（`0–50`，未读全文时论证严谨度硬上限 `<= 8.0`）→ `S (85–100) / A (70–84) / B (55–69) / DROP (< 55)`。 |
| 输出目录杂乱无主次 | **工作区隔离与自动 `README.md`**：`curator.py render` / `finalize` 保持根目录只有核心交付物和导航说明，中间状态全量隔离至 `_workspace/`。 |

---

## 安装与使用

遵循开放 [Agent Skills（`SKILL.md`）](https://agentskills.io) 规范，原生兼容 **Antigravity**、**Claude Code**、**Cursor**、**Codex**。

```bash
# 通过 Skills CLI 一键安装
npx skills add Eapp1e/deep-intel-curator
pip install pyyaml requests beautifulsoup4

# 或源码安装
git clone https://github.com/Eapp1e/deep-intel-curator.git
cd deep-intel-curator
pip install -e .                 # 零付费 API Key
# pip install -e ".[full]"       # 可选：trafilatura, feedparser, httpx
# pip install -e ".[scrapling]"  # 可选：Scrapling 增强抓取器
```

<details>
<summary>展开 7 步统一 CLI 独立流程（仅需一个入口：<code>scripts/curator.py</code>）</summary>

```bash
# 1. 初始化运行目录（自动生成 README.md + _workspace/）
python scripts/curator.py init --topic "AI Agent 记忆架构" --mode deep-dive --out-dir runs

# 2. 生成并注册 5 维正交双语检索矩阵
python scripts/curator.py plan --run-dir runs/<run_id> --en-topic "AI Agent Memory" --register

# 3. 并发采集 Channel A（自动入账并记录检索跳）+ Gate 1 广度门禁（自动触发打分）
python scripts/curator.py harvest --run-dir runs/<run_id> --query "AI agent memory" --zh-query "AI 智能体记忆" --days 30
python scripts/curator.py check --stage breadth --run-dir runs/<run_id>

# 4. 正文抽取 + 四原型均衡分批精读打分
python scripts/curator.py fetch --run-dir runs/<run_id>
python scripts/curator.py grade --run-dir runs/<run_id> --size 6 --include-preview
python scripts/curator.py grade --run-dir runs/<run_id> --file runs/<run_id>/_workspace/tmp/cards.json

# 5. Gate 2 覆盖度门禁（通过后自动在 _workspace/ 生成 bib_appendix.md 与 synthesis_brief.md）
python scripts/curator.py check --stage coverage --run-dir runs/<run_id>

# 6. 撰写 runs/<run_id>/report.md 后执行 Gate 3（完整性审计 + 引用核验 + 密钥扫描）
python scripts/curator.py check --stage report --run-dir runs/<run_id>

# 7. 一键渲染双语 HTML 报告、导出 ai_handoff.md、清理临时文件并刷新 README.md
python scripts/curator.py render --run-dir runs/<run_id> --style paper --theme system --lang auto
```

</details>

---

## 运行模式

| 模式 | 适用场景 | 独立信源硬门槛 | 核心产出物 |
| :--- | :--- | :---: | :--- |
| `deep-dive` *（默认）* | 技术路线、行业格局、产品选型深度调研 | ≥ 12 独立家族 *（一手 ≥ 30%，反证 ≥ 2）* | 引用核验报告 + 双语 HTML + AI 交接包 |
| `ultra` | 立项尽调、关键架构决策等高风险场景 | ≥ 20 家族 + 并行 Subagent + 红蓝审稿 | 完整证据审计台账 + 红蓝对抗修订版报告 |
| `radar` | 近 7–30 天前沿热点与社区风向 *（14 天半衰期）* | ≥ 8 独立家族 | 高信号资讯榜 + `curator.py diff` 跨轮对比 |
| `source-hunt` | 挖掘并实测某垂直领域最值得长期关注的信源 | ≥ 15 个实测信源 | S/A/B 分级信源图谱 |

---

## 项目结构

遵循极简 [Agent Skills（`agentskills.io`）](https://agentskills.io) 规范——根目录仅 **4 个目录 + 5 个文件**：

```text
deep-intel-curator/
├── SKILL.md                  # 轻量 Skill 入口（约 125 行，单入口 CLI SOP）
├── README.md / README.zh-CN.md
├── LICENSE                   # MIT 协议与第三方致谢声明
├── pyproject.toml            # Python 依赖与可选扩展
├── scripts/
│   ├── curator.py            # 唯一统一 CLI 入口（init / plan / harvest / ingest / fetch / grade / check / render）
│   ├── _core.py              # URL/DOI/arXiv 规范化、中英文相似度、安全扫描、_workspace/ 与自动 README
│   ├── harvest.py            # 零 Key / L1 并发采集器、七维打分、去重与 RRF 选池
│   ├── fetch.py              # 防 SSRF 正文引擎、AutoThrottle、自适应 BS4 与网页/Sitemap 链接提取
│   └── render.py             # 中英双语零 CDN HTML 报告与 AI 交接包生成器
├── references/
│   ├── rubric.md             # 模式门槛、执行要点与 100 分精读量表
│   └── templates.md          # 结构化报告模板
├── assets/
│   ├── sources.yaml          # 统一信源等级、七维矩阵、领域包与精选 RSS 种子
│   ├── icon.svg / report.css / report.js
│   └── previews/             # README 预览截图
└── tests/
    └── test_curator.py       # 离线自动化测试套件（CI 覆盖 Ubuntu/Windows + Python 3.10–3.12）
```

---

## 安全防护

- **防 SSRF**：拦截内网、回环、链路本地、云元数据及字面 `198.18.0.0/15` 地址（含重定向复验）。
- **防 Prompt Injection**：规范化零宽/双向混淆字符、中英双语注入检测、转义 `</untrusted_source_data>` 越狱标签，Gate 3 强制披露。
- **密钥与 XSS 防护**：扫描证据卡与报告中的泄露 Token；对 HTML 渲染做严格转义与链接净化。
- **合规抓取**：绝不绕过 CAPTCHA 或付费登录墙，支持 `--respect-robots` 与按域限速。详见 [.github/SECURITY.md](./.github/SECURITY.md) 与 [.github/CONTRIBUTING.md](./.github/CONTRIBUTING.md)。

## 开源协议

[MIT](./LICENSE)。
