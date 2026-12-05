# Report Output Templates

All reports MUST pass `python scripts/curator.py check --stage report --run-dir <RUN_DIR>`:
- Cite exact ledger IDs (`[E1]`, `[E2]`) inline in the report body — never citation ranges (`[E1-E5]`).
- Tag single-source claims `[单源待核]`; label inferences `【推论】`; disclose unresolved gaps openly.
- No lazy placeholders (`TODO`, `TBD`, `略`, `待补充`, `其余省略`).
- Append the verified transparency table from `<RUN_DIR>/_workspace/bib_appendix.md` (auto-generated when `check --stage coverage` passes; `curator.py render` automatically moves counterevidence/gaps/appendices to the `审计 / Audit` tab so `正文 / Report` stays focused).
- For `deep-dive` / `ultra`, include **at least 3 substantive Markdown comparison tables** and explain underlying mechanisms, preconditions, and failure boundaries rather than thin bullet summaries.

---

## Template A: `deep-dive` / `ultra`

```markdown
# <主题>：深度信息整合与调研报告
*时间锚点：<YYYY-MM-DD> | 模式：<deep-dive/ultra> | 入选高质信源：<N> 篇（独立信源家族 <M> 个） | 综合置信度：<高/中/低>*

## 核心结论速览（TL;DR）
- **核心判断 1（高置信）**：... [E1][E4]
- **核心判断 2（高置信）**：... [E2][E7]
- **关键风险与反面信号**：... [E9][E11]
- **分角色行动建议**：...

## 深度整合分析
### 1. <维度一：前沿态势与核心驱动机制>
（拆解背景催化、底层机制、量化实证与产业影响，精确引用 `[E#]`；推论显式标注 `【推论】`）

| 话题 / 维度 | 核心事实与催化 | 量化指标 / 实证 | 影响与适用边界 | 证据 |
| :--- | :--- | :--- | :--- | :--- |

### 2. <维度二：核心技术路线与方案权衡>
| 方案 / 路线 | 解决的瓶颈 | 核心机制与代表项目 | 量化收益与测试前提 | 主要局限 / 门槛 | 证据 |
| :--- | :--- | :--- | :--- | :--- | :--- |

### 3. <维度三：代表性项目 / 产品 / 论文拆解>
| 名称 | 定位 / 类型 | 核心方法或架构 | 关键量化指标 | 适用场景与局限 | 证据 |
| :--- | :--- | :--- | :--- | :--- | :--- |

### 4. <维度四：社区一线实测体感与落地经验>
（跨社区真实部署体验、隐藏成本、迁移痛点与工程实践反馈 `[E#]`）

## 分歧、争议与反面证据（Counterevidence）
| 争议维度 | 主流乐观叙事 | 反面实证与失效案例 | 根因与缓解策略 | 证据 |
| :--- | :--- | :--- | :--- | :--- |

- **争议点拆解**：逐条说明前提条件与实测边界 [E9][E11]。
- *(仅 `ultra`)* **红蓝对抗审校记录**：列出挑战者视角质疑与核验后的修正。

## 信息源评分排行榜与筛选透明表
（粘贴 `<RUN_DIR>/_workspace/bib_appendix.md` 内容）

## 信息盲区、分角色行动建议与后续追踪
- **公开渠道查证不到的关键信息**（宁可留白，不可编造）：...

| 读者角色 | 短期可执行动作（1–3 个月） | 需规避的陷阱 | 重点观测信号 | 证据 |
| :--- | :--- | :--- | :--- | :--- |

## 参考信源索引
（来自 `<RUN_DIR>/_workspace/bib_appendix.md`）
```

---

## Template B: `radar`

```markdown
# <领域/主题> 近期高信号资讯雷达（近 <N> 天）
*时间锚点：<YYYY-MM-DD> | 覆盖窗口：<日期范围> | 有效独立信源：<M> 个*

## 核心趋势速览
| 趋势信号 | 代表事件 / 发布 | 跨源印证与热度 | 影响判断 | 证据 |
| :--- | :--- | :--- | :--- | :--- |

## 精选高分资讯榜
### S 级必读（≥ 85 分）
- **[E1] <标题>**（<分数>分 · <来源/日期>）：核心事实、关键数字与局限性。

### A 级值得关注（70–84 分）
- **[E2] <标题>**：...

### 值得警惕的争议与降温声音
- **[E8] <标题>**：...

## 信息源评分排行榜与筛选透明表
（粘贴 `<RUN_DIR>/_workspace/bib_appendix.md` 内容）
```

---

## Template C: `source-hunt`

```markdown
# <领域> 高价值信息源实测图谱
*时间锚点：<YYYY-MM-DD> | 实测候选源：<T> 个 | 推荐入选：<N> 个*

## 信源图谱总览
- 领域信息生态特征与推荐的最小高信噪比订阅组合（3–5 个核心源覆盖 80% 动态）。

## 分级信源推荐
### S 级：一手核心必订
| 名称 | 类型与语言 | 更新频率 | 实测得分 | 推荐理由与适用场景 | 入口 / RSS |
| :--- | :--- | :---: | :---: | :--- | :--- |

### A 级：高信号深度解读与社区雷达
...

### 建议避坑的低信噪比渠道
- 列出实测发现的洗稿、搬运或停更源。

## 信息源评分排行榜与筛选透明表
（粘贴 `<RUN_DIR>/_workspace/bib_appendix.md` 内容）
```
