# 00 — 主计划顺序（Plan Order）

> **现行唯一计划**：[16-athena-sma.md](16-athena-sma.md) — Athena 单策略化简化方案，周线 SMA20/SMA50 山丘回踩策略（`sma-weekly-v1`）。本册只保留**与该册相关**的阶段顺序、当前指针与执行纪律。
>
> **旧策略已归档**：原 NFR / wheel / Advisor / Guardian 策略的目标、13 步排序、依赖图、D1–D111 裁定清单、实施欠账、里程碑、迁移号登记，已 **逐字归档** 至 [00-plan-order-archive.md](00-plan-order-archive.md)；分册 01–15 保留为带归档标记的历史记录。**归档正文不改写、不重排、不删除**。
>
> **性质**：只做计划、决定与方案，不含实现，也不授权实现。每阶段先写契约 → 操作者批准 → 实现 → 验证 → 独立 commit / rollback。
>
> **文档语言**：中文；代码标识符、表名、tag 保持英文。
>
> **归档批次**：`C-20261129-2`（2026-11-29）。

---

## 1. 阶段顺序（S0–S6，固定顺序）

| 阶段 | 内容 | 出口门禁（16 册 §12） | 状态 | 契约 / 交付 |
| --- | --- | --- | --- | --- |
| **S0** | 简化：删除所有非 SMA 策略，收敛到零策略基座 | 零策略基座可跑、全量测试绿、诚实测试差量 | ✅ **已交付** | §16 契约 `C-20261128-4`；S0a–S0e 五个独立批次；全量 **1032/1032**；tag `s0/zero-strategy-baseline` = `5b1546a` |
| **S1** | 数据层：IBKR 周线 2y + 日线 1y 拉取、持久化、earnings marks、suitability verdicts | 活库有真实 bar；适合性清单可见；read-only dry-run → 备份 → 落库 | 🟡 **契约已合并，未批准** | 16 册 **§22**（`C-20261129-1`，commit `36cef96`）；零代码、零迁移、零删表 |
| **S2** | Case 引擎：BacktestScanner + case/frame/features 存储 + 图渲染 | 由真实数据建成历史库；case film 可看 | ⬜ 未启动 | 需独立契约 + 操作者批准 |
| **S3** | LiveScanner 每日运行 + case 完结入库 + 策略面板 | 收盘后运行推进真实 case；面板显示 live 状态 | ⬜ 未启动 | 需独立契约 + 操作者批准 |
| **S4** | 相似度 + 预测 + ghost-car 对比画布 | 帧级 Top-10 与 ghost 未来帧；库不足时诚实 `insufficient_library` | ⬜ 未启动 | 需独立契约 + 操作者批准 |
| **S5** | 风险／敞口 + TradeRequest 进审批 + 账户级开关 | 真实信号走完 request→approval；零未审批下单 | ⬜ 未启动 | 需独立契约 + 操作者批准 |
| **S6** | AI 口头建议（严格限于 SMA20 入场）+ 周报 | 输出严格引用引擎数字 | ⬜ 未启动 | 需独立契约 + 操作者批准 |

**硬规则**（§12 / §16.3）：无 look-ahead、仅复权价、无审批不下单、每批独立回滚、诚实测试差量、台账与 memory 同步。**S1–S6 一律不自动启动**。

---

## 2. 当前指针与下一步

| 项 | 值 |
| --- | --- |
| 当前指针 | **S1 §22 数据层契约 = `CONSOLIDATED, NOT APPROVED`** |
| 下一步（固定顺序） | 操作者确认 §22 → S1 实现批次（自己的契约／交付／验证／独立 commit）→ 仅退役被 S1 替代的债务 → S2 → S3 → S4 → S5 → S6 |
| 分支 | `strategy/sma20-sma50-crossover` |
| 回滚基线 | annotated tag `s0/zero-strategy-baseline`（`5b1546a`）；本地 / 远端 / tag 三者一致 |
| 排除项 | `.cursor/`、`docs/partnerships/` 不进入任何 commit |
| 并行 UX 设计轨道 | **§24 关键 UX 需求 = `CONSOLIDATED, NOT APPROVED`**（`C-20261130-1`）；**§25 round-1 mocks（六屏 A–F，canvases 15–20）已按操作者「先画一轮 mocks」指示以设计夹具形式交付**（`C-20261130-2`）；**§26 已修复六屏在独立预览根下的渲染**（`C-20261130-3`）；**§27 已按操作者反馈为每个 frame 增加每周竖线尺**（`C-20261130-4`，24 条 faint 线 + 每 4 周 major + HTML 图例，零数字、零 SVG text）；**§28 已按操作者反馈为每个 case frame 增加周 K 线柱 + SMA20 + SMA50 三层与开关 helper**（`C-20261130-5`，同一 ATR 空间、observed-only、body 级 CSS 开关、15–18 屏各一个 helper）；**§29 已按操作者反馈把显示归一化为 SMA20 百分比距离并大幅拉宽值域**（`C-20261201-1`，`−25% … +40%`、`viewBox 300×150`、SMA20 白 / SMA50 橙 Finviz 配色、柱堆在白线之上、仅 2–3 周回踩切穿线顶、SMA50 为 10–20 周后才被穿越的长慢波）；**§30 已按操作者质疑修掉柱覆盖 SMA20 的视觉缺陷**（`C-20261201-2`，R3a：白线移到 bars 之后保持连续且 2px、非回踩柱 wick 留 ≥ +1.5% 间隙、下跌更陡切穿更浅、B 屏 price-space 周线两轮加宽到 `close − 11 / − 20` 并以 emitted SVG 像素守卫）；**§31 已按操作者反馈把 SMA20 / SMA50 改成会被价格切穿的 52 周真实均线**（`C-20261201-3`，R4：纵轴改为「相对第 0 周涨跌 %」、`−15% … +40%`、52 周、SMA20 白 / SMA50 橙为带 60 周预热 trailing mean 的真实曲线，价格在回踩时切穿 SMA20（~11 次）、深调时切穿 SMA50（下穿+收复 2 次）、移除 §29 的 SMA50 zone band 与平坦零线）；**§32 已按操作者要求新增 SMA Dashboard 画布（Iris 页改监控看板）**（`C-20261201-4`，R5：一股一行、`2fr/1fr`、左 52 周滚动窗 + 四条均线、右最相似 library case、底部全英文可点击图例一次切换所有行对应线、Finviz 配色 SMA10 蓝 / SMA20 紫 / SMA50 橙 / SMA200 黄，引擎 cockpit 与 Iris 路由不改）—— mocks 是实现前的可视化审阅物，**不构成 §24 批准、不授权任何实现**；S0–S6 固定顺序不变 |

---

## 3. 与 16 册相关的细节（只列指针，不重复正文）

| 主题 | 16 册位置 |
| --- | --- |
| 策略契约 `sma-weekly-v1`（状态机、无失败终态、`RE_TEST`/`GRIND` 子阶段） | §2 |
| 数据层 pull spec / 存储字段 / 复用 vs 新建 | §3 |
| 帧级对比与 ghost-car 渲染（核心视觉资产） | §6 |
| 风险、敞口、账户级开关 | §7 |
| 每日运行与 realtime | §8 |
| 面板 / 视觉规格 | §9 |
| 数据模型（6 张 `sma_*` 表；S1 只建 `sma_universe_verdicts`） | §10 |
| 已批准裁定 **D1–D8 + 修正案 A1** | §11 / §14 |
| 分层宇宙与硬门（ADV ≥ $40M、borrow < 3%、earnings 5 日、SMA20 > SMA50 且 slope(3w) > 0） | §15 / §2.4 |
| S0 移除契约与五批交付记录 | §16–§21 |
| **S1 契约**：调研、规划缺口、冻结边界、R1–R10、债务逐项处置、验证门、批准门 | **§22** |
| **关键 UX 需求契约**：6 个新关键屏幕、shape-first 原则、跨屏不变量、诚实状态、动效契约、设计系统贴合、10 项规划缺口、U1–U8 裁定、批准门 | **§24**（`C-20261130-1`，pre-mock，`CONSOLIDATED, NOT APPROVED`） |
| **Round-1 UX mocks 交付记录**：六屏 A–F、共享原语、identical-axes 不变量、诚实状态、明确不做、验证与回滚 | **§25**（`C-20261130-2`，design ideation fixtures，非实现） |
| **独立渲染修复**：artifact-card 隔离根导致外链 404 的根因、内联快照生成器、mutation traps、独立根 6/6 渲染验证 | **§26**（`C-20261130-3`，仅修复渲染，不改任何 UX 裁定） |
| **每周 frame 竖线尺**：R1 裁定（24 条 faint 线 / 每 4 周 major / 无 SVG text / identical axes 不变）、明确不做、验证与回滚 | **§27**（`C-20261130-4`，design fixture refinement，非实现） |
| **Case frame 三层 + 开关**：R2 裁定（周 K 柱 / SMA20 / SMA50 同处 ATR 空间、wick 触及 SMA20 = 周内低点回踩、observed-only、`body.hide-*` CSS 开关、15–18 屏各一个 helper）、明确不做、验证与回滚 | **§28**（`C-20261130-5`，design fixture refinement，非实现；单位与配色见 §29） |
| **百分比归一化 + 拉宽值域 + Finviz MA 配色**：R3 裁定（`% vs SMA20`、`−25% … +40%`、`viewBox 300×150`、SMA20 白 / SMA50 橙 / T0 黄、柱堆在白线上方且仅 2–3 周切穿线顶、SMA50 长慢波且 10–20 周后才被穿越）、ATR 仅保留于风险数学、明确不做、验证与回滚 | **§29**（`C-20261201-1`，design fixture refinement，非实现） |
| **SMA20 hurdle 不被柱覆盖**：R3a 裁定（白线在 bars 之后绘制保持连续、2px、非回踩柱 wick `≥ +1.5%` 间隙、`PATH` 下跌更陡切穿更浅、B 屏 price-space 周线两轮加宽到 `close − 11 / − 20`）、守卫量 emitted SVG 像素、诚实回答「`Hurdle geometry rewritten:` 只是聊天摘要措辞」、明确不做、验证与回滚 | **§30**（`C-20261201-2`，design fixture refinement，非实现） |
| **真实 SMA20/SMA50 曲线 + 52 周**：R4 裁定（纵轴改「相对第 0 周涨跌 %」、`−15% … +40%`、`TOTAL=52`、SMA20 白 / SMA50 橙为 60 周预热 trailing mean 的真实曲线、价格回踩切穿 SMA20 ~11 次 / 深调切穿 SMA50 2 次、移除 SMA50 zone band 与平坦零线）、明确不做、验证与回滚 | **§31**（`C-20261201-3`，design fixture refinement，非实现） |
| **SMA Dashboard 画布（Iris 改监控看板）**：R5 裁定（一股一行 `2fr/1fr`、左 52 周滚动窗 + SMA10/20/50/200、右最相似 library case、底部全英文可点击图例按层切换所有行、Finviz 配色 SMA10 蓝 / SMA20 紫 / SMA50 橙 / SMA200 黄、引擎 cockpit 与 Iris 不改、自包含不进 inline_assets 管线）、明确不做、验证与回滚 | **§32**（`C-20261201-4`，design ideation fixture，非实现） |
| 零策略基座保留项（canonical news、SSE/Iris、drafts/approvals/orders、账户控制、P4 plumbing） | §1.4 / §16.3 |
| 债务登记（8 orphan 表 + 7 项代码债，逐项处置） | §21.1 / §22.5 |

**S1 最短阅读路线**：§12 的 S1 行 → §3 / §10 / §2.4 / §15 → §22（只读 20 行则看 §22.3 冻结边界 → §22.8 批准门）→ `logs/2026-11-29.md`。

---

## 4. 每批执行与验证纪律

1. **doc-first**：先更新设计文档并使其自洽 → 操作者确认 → 再实现。文档是唯一真源，实现跟随文档。
2. **台账三处同步**：`CHANGELOG.md` + `logs/YYYY-MM-DD.md` + `.workbuddy/memory/YYYY-MM-DD.md`；`node scripts/check-changelog.mjs` 机检双向闭合。
3. **验证链**：全量测试绿并给出诚实差量；AST suite；保留路由 smoke-render；compileall；`uv lock --check`；`git diff --check`；wheel；ledger 机检；mutation traps（破坏须失败、恢复须逐字节一致）；strict residual grep。
4. **每批独立 commit / rollback**；不夹带 `.cursor/` 与 `docs/partnerships/`；历史 verbatim 行只追加、不重写。

---

## 5. 归档索引（不再具有前向约束力）

| 归档物 | 位置 | 说明 |
| --- | --- | --- |
| 旧主计划全文（500 行逐字） | [00-plan-order-archive.md](00-plan-order-archive.md) | 旧 00 册快照：目标、排序原则、13 步总表、依赖图、D1–D111 裁定清单、实施欠账、里程碑、迁移号登记 |
| 旧分册 01–15 | 见下表 | 历史记录，已加归档标记；正文 verbatim 保留 |

| 分册 | 主题 | 分册 | 主题 |
| --- | --- | --- | --- |
| [01](01-price-single-source.md) | 价格与 bar 单一口径 | [09](09-risk-control-ui.md) | Risk control 界面 |
| [02](02-safety-invariants.md) | 安全不变量与硬门 | [10](10-implementation-gaps.md) | 落地后缺口复核（已关闭） |
| [03](03-audit-discernibility.md) | 审计可辨性 | [11](11-draft-reasoning-counsel.md) | 草案推理深度 |
| [04](04-indicator-tags.md) | 指标与 tags 层 / 真 IV | [12](12-germany-equity-ifx.md) | 德国 IFX 股票 |
| [05](05-screener-metrics.md) | 选股与排序 | [13](13-portfolio-advisor.md) | 组合顾问（引擎已删） |
| [06](06-wheel-state-machine.md) | 轮动状态机 + ticket（引擎已删） | [14](14-guardian-escalation.md) | Guardian / R1–R7 / VIX |
| [07](07-enablement-acceptance.md) | 启用、配置与验收 | [15](15-athena-v2-iris.md) | Athena v2 / Iris 架构 |
| [08](08-portfolio-diagnostics.md) | 组合诊断 | — | — |

> 旧分册中「**主计划**：[00-plan-order.md](00-plan-order.md)」的链接仍指向本册；本册 §5 即归档说明。历史日志（`logs/`）与 `CHANGELOG.md` 中提到的旧路径／旧行号按 verbatim 纪律保留，不作回改。15 册中关于 canonical news、SSE/Iris、drafts/approvals、账户控制、P4 plumbing 的**保留项**已由 16 册 §1.4 / §16.3 继承，不再从旧册推导。

---

## 6. 本批明确不做

- 不删除、不改写任何历史正文（只归档 + 加标记）。
- 不恢复旧 NFR / wheel / Advisor / Guardian 策略为前向契约。
- 不触碰 canonical news read model、SSE/Iris 事件传输、drafts/approvals/orders、账户隔离、`decide()` gate。
- 本批零生产代码、零迁移、零删表、零 IBKR 调用、零 engine 重启；仅文档、测试断言指向与台账。
