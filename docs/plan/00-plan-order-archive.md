# Athena 信号入场改造 · 主计划（Plan Order）· 【已归档】

> **ARCHIVED — 2026-11-29, `C-20261129-2`.** This is a **byte-exact, verbatim
> snapshot** of the old `00-plan-order.md` as it stood after `C-20261129-1`.
> It records the retired NFR / wheel / Advisor / Guardian strategy: the
> original goals, step order, dependency graph, D1–D111 decision ledger,
> implementation-debt registers, milestones and migration-number registry.
>
> It is **history, not a forward contract**. Athena's only current plan is
> [`16-athena-sma.md`](16-athena-sma.md) (weekly SMA20/SMA50,
> `sma-weekly-v1`); the slim current plan order is
> [`00-plan-order.md`](00-plan-order.md). Booklets 01–15 remain as verbatim
> historical records with archival banners. **Nothing below this banner was
> rewritten, reordered or deleted** — historical verbatim rows are append-only.
>
> Retained foundations (canonical news read model, SSE/Iris event fabric,
> drafts/approvals/orders, account controls, settings toggles, P4 calendar /
> gap-audit / weekly-aggregation plumbing) are governed by Booklet 16
> §1.4 / §16.3, not by this archive.

---

> **性质：只做计划、决定与方案。本套文档不含任何实现，也不授权实现。**
> 每一步先定方案与决策，经确认后才进入开发；开发前不动代码。
>
> **依据**：`docs/ds_v4_flash_athena_strategy_review_2026-10-10.md`（deepseek-v4.1-flash 评审）。
> 本计划的每一条步骤都能反查到评审中的一条取证。
>
> **文档语言**：本套计划文档用中文；代码标识符、表名、tag 名保持英文原样，便于直接落码。

---

## 1. 目标与验收定义

目标（用户原话收敛为可执行判据）：**让 Athena 能检测信号，产出 Long / CSP / CC 的草案，单个或多个；CC 只在持股存在时出现。**

拆成三条硬判据，缺一不算达成：

| # | 判据 | 可执行形式 |
| --- | --- | --- |
| G1 | **能开口** | 在一个刻意构造的"有序回调"序列上，paper 账本出现一条 `BUY` 草案与一条 `OPEN_CSP` 草案（同一标的、同一批） |
| G2 | **能收口** | 在持股存在且价格进入区间上沿的序列上，出现一条 `OPEN_CC` 草案，且**行权价 ≥ 持仓成本** |
| G3 | **不会失控** | 在无持股、无合法状态、无数据、模型输出不可解析这四类输入下，**不产生任何可提交的裸卖单**，且审计能分别识别出这四类 |

G3 是前置约束，不是加分项：任何一步若使 G3 退化，该步不予验收。

---

## 2. 排序原则

1. **先让系统"看得对"** —— 一切判断都建立在"当前价格 / 当前日线"之上。口径不对，后面每一步的验收都会作废重做。
2. **再让系统"不会犯错"** —— 任何能产出可提交订单的路径，必须先坐在硬性不变量之后。当前开口路径是关闭的，风险是潜在的；一旦打开就是实时的。
3. **再让系统"能自证"** —— 后面所有步骤靠审计来验收；审计分不清"没数据"和"没信号"、分不清"模型没说话"和"模型说错了"，验收就没有依据。
4. **最后才动策略内核** —— 状态机与选股是重量级改造，必须站在"数据对、门禁在、审计清"的地基上，否则改完无法归因。
5. **每步都必须能独立回滚**，且回滚不需要回滚前序步骤。

---

## 3. 步骤总表

| 步 | 名称 | 解决的问题（评审编号） | 依赖 | 可并行 | 分册 |
| --- | --- | --- | --- | --- | --- |
| **1** | 价格与 bar 单一口径 | 3.11（数据源分歧）、3.5（52 周轨道退化） | — | — | [01-price-single-source.md](01-price-single-source.md) |
| **2** | 安全不变量与硬门 | 3.2（裸卖 CC）、3.3（冲突规则禁排列）、3.7（批量风险） | 1 | 与 3 并行 | [02-safety-invariants.md](02-safety-invariants.md) |
| **3** | 审计可辨性 | 3.8（quiet ≡ broken）、3.9（成本与噪声） | 1 | 与 2 并行 | [03-audit-discernibility.md](03-audit-discernibility.md) |
| **4** | 指标与 tags 层 | 3.4（IV 反相**去伪**）、3.6（六月 dip 不可表达）、3.5（残余） | 1、3 | — | [04-indicator-tags.md](04-indicator-tags.md) |
| **4b①** | **真 IV 采集（D4b-采集，新增）** | 3.4 的**根因**（分子冻结）—— 分子必须随市场刷新 | 1 | **已落地（2026-10-11）**。不在关键路径；20 个交易日从下一个实盘 slot 起算 | [04](04-indicator-tags.md) §3.1.4 |
| **4b②** | **真 IV 消费（D4b-消费，新增）** | 让 `IV_RICH` / `IV_CHEAP` 真正可用 | 4b①（同 method 样本 ≥ 20）、5 | 不在关键路径。**未做** | [04](04-indicator-tags.md) §3.1.4 |
| **5** | 选股与排序下沉到代码 | 3.11（one expiry one shot）、Q1（agent 看不到数字）、**新增：`strangle_otm_pct=10` 丢掉全部 10% 以内的行权价** | 4 | — | [05-screener-metrics.md](05-screener-metrics.md) |
| **6** | 轮动状态机 + ticket | 3.1（开不出仓）、3.6、3.7（排列一等公民） | 2、4、5 | — | [06-wheel-state-machine.md](06-wheel-state-machine.md) |
| **7** | 启用、配置与验收 | 3.1、3.10（Long 配置不可达）、3.11（文档漂移） | 6 | — | [07-enablement-acceptance.md](07-enablement-acceptance.md) |
| **8** | 组合诊断与跨标的风险预算 | **新增**：无跨标的配给、无集中度约束、I2 仅 ticket 级 | 2、4、5 | **已落地（2026-10-11）** | [08-portfolio-diagnostics.md](08-portfolio-diagnostics.md) |
| **9** | Risk control 界面（D4a / D39） | 3.4 的**可见性**（反相长期存活因界面不显示它） | 4、7 | — | [09-risk-control-ui.md](09-risk-control-ui.md) |
| **11** | Draft reasoning（explain + counsel） | **新增**：草案 Reason 过薄；CLOSE 无 LLM；缺 ATM/ITM/OTM | 6（Narrator / manage） | **不在关键路径**。**已落地（2026-10-15）** | [11-draft-reasoning-counsel.md](11-draft-reasoning-counsel.md) |
| **12** | Germany equity（IFX） | **新增**：欧股未路由；IFX 被当成 US SMART/USD | IB 合约 / Universe | **不在关键路径**。**已落地（2026-10-16）**。仅股票，无欧期权 | [12-germany-equity-ifx.md](12-germany-equity-ifx.md) |
| **13** | Portfolio advisor | **新增**：持仓该不该止盈；草案仍等人批 | 6（manage） | **不在关键路径**。**已落地（2026-10-16）** | [13-portfolio-advisor.md](13-portfolio-advisor.md) |

**关键路径**：1 → 4 → 5 → 6 → 7 → 9。步 2 与步 3 可与 4 并行推进，但**必须在步 6 之前全部完成**——步 6 会第一次真正打开"合法开仓"，2 与 3 是它的入场券。

**侧轨（步 11）**：在轮动与 Narrator 落地之后，加深**全部** pending 草案的 Reason（OPEN 走更深 Narrator；CLOSE 走 ManageExplainer），允许 counsel 供人工 Reject，但**不**改 tactic / size / strike（D11）。详见 [11](11-draft-reasoning-counsel.md)。

**侧轨（步 12）**：Universe Market `de` → SMART/EUR/IBIS（验收名 IFX）。仅股票报价与 BUY；无 EUREX 期权。详见 [12](12-germany-equity-ifx.md)。

**侧轨（步 13）**：Advisor 读持仓与指导篮子（宇宙 IB 报价 + Yahoo 标题 + 已存 Fed / 财报日期），写出 `advisor_signals`。Manage 据此为股票和空头期权起草 CLOSE 或 TRIM。草案仍 pending。详见 [13](13-portfolio-advisor.md)。

**另一条日历门轨道（不阻塞、但越早越好）**：**1 → 4b① 采集**。

- **为什么要单独说**：步 4b① 的成本是**日历**而不是工时 —— `chain_marks` 无历史、**不可回填**，且 rank 需 20 个同 method 样本，所以"上线 → 有 IV"之间固定隔着 20 个交易日。**这段静默期无法用加班压缩**，只能靠早点开始计时。这也是把采集从关键路径里拉出来、挂到步 1 之后的唯一理由：它早一天跑，`IV_RICH` 就早一天存在，而它对下游零影响（只写自己的表）。
- 步 4b② 的**消费**端（解 BS → `IV_RICH` / `IV_CHEAP` 标签）仍排在**步 5 之后** —— 它要接进步 4 的 tag 词汇表和步 5 的选股口径，在两者定型前接进去会返工。

**步 9 的性质**：它在关键路径末端。`paper` 档与 D36 的换轴改名已在步 7 落地，旋钮在现有风控表。本步仍负责 Volatility reading 卡（把该旋钮与 `rv_high_pctl` 放在一起）、反相证据页，以及 D39。

**步 8 的性质不同**：它不由评审的缺陷驱动，而由"跨标的视角完全缺失"驱动。其中三条约束（I4/I5/I6）进核心逻辑，一张面板为只读诊断。它不阻塞任何一步，也不被任何一步阻塞（只依赖 2/4/5）。**主计划建议：M3 达成后再启动步 8**，因为 I5 的桶上限在当前 71% 的 `AI_NARRATIVE` 集中度下会立刻成为紧约束（见 08 册 §2.3）。

---

## 4. 依赖图

```mermaid
graph TD
  S1["1 价格与 bar 单一口径"]
  S2["2 安全不变量与硬门"]
  S3["3 审计可辨性"]
  S4["4 指标与 tags 层"]
  S5["5 选股与排序下沉"]
  S6["6 轮动状态机 + ticket"]
  S7["7 启用·配置·验收"]
  S8["8 组合诊断与风险预算（不在关键路径）"]
  S4B1["4b① 真 IV 采集（日历门，越早越好）"]
  S4B2["4b② 真 IV 消费（不在关键路径）"]
  S9["9 Risk control 界面"]

  S1 --> S2
  S1 --> S3
  S1 --> S4
  S3 --> S4
  S4 --> S5
  S2 --> S6
  S4 --> S6
  S5 --> S6
  S6 --> S7
  S7 --> S9
  S2 -.-> S8
  S4 -.-> S8
  S5 -.-> S8
  S1 -.-> S4B1
  S4B1 -.-> S4B2
  S5 -.-> S4B2
```

---

## 5. 各步摘要

### 步 1 — 价格与 bar 单一口径

全库目前有 **6 套互不相同的"当前价格"规则**，其中 `agents._bars` 完全不筛 source，把合成 `seed` bar（NVDA/QCOM/T 各 15 条、值为常数的假 bar）与小时级 `ib-delayed` 混进"63 个交易日"窗口。实测 NVDA：窗口 63 行里只有 29 行是真日线，窗口低点算出 **208.93**，而真日线口径是 **190.01** —— 差 10%，足以把 `LOWER_RAIL` 从"不触发"变成"触发"。本步定义唯一真源，并统一读法。

**落地（2026-10-11）**：读路径收进 `pricing.py`。一日一根；同日 delayed 只改 close。`seed` 与 `pool-sync` 已删。不足 252 日的标的标 `history_short` 并用 `HIGH_RANGE`。详见 [01](01-price-single-source.md)。

### 步 2 — 安全不变量与硬门

`OPEN_CC` **没有任何持股前置校验**：`_drafts` 只对 `BUY` 校验 flags，`stage_draft` 只查"冲突空头"，`contracts` 也不受 `shares/100` 约束。账面 MRVL/QCOM/T 各持 1 股，模型一旦提案即成裸卖 call。同时 `_has_short` 会阻断同标的一切开仓，使"空头 put ＋ 持股 ＋ 空头 call"这个轮动常态不可表示。本步把三件事变成代码铁律：持股覆盖、ticket 批量风险、状态感知冲突规则。

**落地（2026-10-11）**：三门已在 `drafts` 与 `athena_risk.block_ticket_reason`。轮动组合放行；`strict_conflict` 可收回。详见 [02](02-safety-invariants.md)。

### 步 3 — 审计可辨性

`parse_json` 解析失败返回 `{}`，`_drafts` 把 `{}` 记为 `quiet` —— 模型崩了和真没信号在审计里长得一样。本步把"没数据 / 没信号 / 模型输出不合法"三态分开，加一次 schema 重试，并预过滤不合格标的以省掉无效调用。

**落地（2026-10-11）**：`drafted` / `quiet` / `no_data` / `invalid` 已分开，非法回复重试一次。迁移 `033` 加了 CHECK。预过滤下限是 63 根，不是 252。详见 [03](03-audit-discernibility.md)。

### 步 4 — 指标与 tags 层

`iv_proxy = (put_limit + call_limit) / close`，分子取自**永不变化的静态** `option_plans`，因此**实测 `iv_proxy ≡ credit/underlying`（逐行恒等，误差 1e−21）、`corr(iv_proxy, 1/underlying) = 1.000000`** —— 代理 ∝ 1/price，`HIGH_IV` 实际含义是"价格低"，语义反相，且与 `LOWER_RAIL` 重复计数。本步先把反相的量**从判据里摘除**（`HIGH_IV` 不再进 `_panic()`，改用对价格缩放不变的 `RV_HIGH/RV_LOW`），并补齐真正需要的确定性指标（`DIP_BOUGHT`、趋势斜率、`rail_pos`、回撤区间、量能枯竭、ATR、财报倒数、市场 regime），统一 Engine A 与 Engine B 的 tag 词汇表。

> **本步不产出 IV**（D4a）。早前版本曾设想"用 ATM 跨式近似反推 IV 即可消除反相"，**实测证伪**：因 `credit` 与 `expiry` 每 symbol 各只有一个取值，该近似退化为**正线性缩放**，`iv_rank` 逐位不变。真 IV 移交**步 4b**。

**落地（2026-10-11）**：D4a 已落地（A1–A9）。`estimated_iv()` 仍返回 `None`。**4b① 已落地**：实盘 slot 只追加 `chain_marks`，不写 IV。**4b② 未做。** Risk 页 sanity 列（A10）仍属步 9。详见 [04](04-indicator-tags.md)。

### 步 5 — 选股与排序下沉到代码

每条 listed line 目前只给模型 `expiry / right / strike / limit` 四个裸值。本步在代码里算出 delta 代理、DTE、OTM 距离、年化收益、流动性，只把 top 2–3 条**带数字**的线喂给 agent —— 这是业界标准做法，也是让"落点"可被定义、可被审计的前提。

**本步新增的关键修正（D37/D38）**：`strangle_otm_pct = 10` 不是"以 10% 为中心取带"，而是 `strike <= 0.9·S` 的**硬切**再加取最近 4 档 —— 于是**所有 10% 以内的行权价被直接丢弃**。实测七个标的的阶梯**全部落在 10% 之外**（`NVDA` 最浅 put 在 −10.59%，205 与现价之间是空的）。这与实务口径冲突：30–45 DTE 的 strangle 实务上按**约 28–29 delta**（≈ `0.5·σ√T`）定，宽度随波动率变化 —— 操作者给的三个数点（`MRVL` 上下各 7–10%、`NVDA`/`AAPL` 约 5%）用 `RV20` 即可复现（详见 [05](05-screener-metrics.md) §2.7）。故本步把行权价带从"固定百分比"改为**按波动率缩放的 delta 目标**，`strangle_otm_pct` 降级为"候选发现"参数并更名 `chain_band_pct`。

**落地（2026-10-11）**：`screener.candidates` 按目标 delta 排序，发现带宽默认 25、宽度 8，带内每个到期日都存 ask。护栏 3%–20%，夹紧写入审计 `otm_clamped`。三档倍数在 Strategy 卡片上，文案标明是假设。`estimated_iv()` 仍返回 `None`。波动率阅读卡仍属步 9。详见 [05](05-screener-metrics.md)。

### 步 6 — 轮动状态机 + ticket

把"标的"从"四个互不相干的 agent"改造成**单一状态机**。开仓由代码决定。一张 ticket 是有序的腿。模型只剩 Location、News、Narrator。

**落地（2026-10-11）**：默认开启。`ATHENA_STATE_MACHINE=off` 回到旧路径。已有 strangle 信号且持股至少 100 时，一张票先 put 后 call。裸 call 与冲突账本不自动平仓。验收是 ZZTEST 夹具。迁移是 `038` / `039`。详见 [06](06-wheel-state-machine.md) §0。

### 步 7 — 启用、配置与验收

**落地（2026-10-11）**：观察与草案已拆开。`may_buy` 与意图分开。`fixture_june_dip` 与 `fixture_intc_high` 已有。五态各有一条夹具。`paper` 档已在 `ZZTEST` 上保存并恢复。**活配置（2026-11-03 实测）**：三个 IBKR 账户为 `custom`，`paper` 账户（`DUR253115`）为 `paper`，`ZZTEST` 为 `standard`。现有六个开关关掉后仍写审计。多日影子对照是操作步骤。**`Volatility reading` 卡已落地**（`/risk` 页，`pages.py:2548` / `:2868`）。详见 [07](07-enablement-acceptance.md) §0。

### 步 4b — 真 IV：采集与消费（非关键路径，新增）

步 4 把反相的量从判据里摘除了，但**没有换来 IV**。根因是**分子冻结**：`option_plans` 每标的一行静态 `put_limit + call_limit`，任何比值都只能是 `1/S` 的单调函数。要得到与价格无关的波动率量，**分子必须随市场刷新** —— 每个 cycle 从链上取最接近 ATM 的 call/put 的 mid，落进新表 `chain_marks`（迁移 `035`），再解 Black–Scholes 得 σ。本步**只给设计、不实施**（详见 [04-indicator-tags.md](04-indicator-tags.md) §3.1.4）。

**按裁定拆为两段，日期不同**：

| 段 | 内容 | 依赖 | 为什么在这里 |
| --- | --- | --- | --- |
| **4b① 采集** | 迁移 `035` + 每 cycle 快照 job，**只写表，无下游读取方** | 步 1 | **已落地（2026-10-11）**。无历史、不可回填，20 个交易日从下一个实盘 slot 起算 |
| **4b② 消费** | 解 BS → `estimated_iv()` 返回真值 → 定义 `IV_RICH` / `IV_CHEAP` | 4b①（同 method 样本 ≥ 20）、步 5 | 要接进步 4 的 tag 词汇表与步 5 的选股口径；提前接会返工 |

> **为什么拆而不并**：采集是"接新数据"，消费是"改判据"。合并会让消费被采集的 20 日静默期拖着走；拆开后采集可以立刻开跑、消费在数据就绪时再上。这也是唯一一处**故意提前**的工作 —— 因为它的瓶颈是日历不是人力。

### 步 8 — 组合诊断与跨标的风险预算（非关键路径）

**落地（2026-10-11）**：一轮草稿出来之后，按平仓、`dip_long`、`high_cc`、其余检查现金、保证金、单量、桶和指派。上限 35 / 40 / 10 / 0.30，开关默认开。`/book` 只读，用 `RV20`，不画市场线。没有新表。详见 [08-portfolio-diagnostics.md](08-portfolio-diagnostics.md)。

### 步 9 — Risk control 界面（D4a / D39）

`paper` 档与十项身份判定已在步 7 落到 `/risk`。本页剩下的是把口径事实显示出来。**D4a**：本页最有价值的一列是 `sanity = corr(iv_proxy, 1/underlying)` —— **活数据下它今天应显示 7/7 ⚠ `INVERTED?`**，这不是故障，而是**面板当场证明旧口径反相**；D4b 上线后它须由红转绿，**这个转变本身就是 D4b 的验收**。本册同时删除一个假选项（`straddle_iv`，恒等变换、改了红灯不会变绿）。详见 [09-risk-control-ui.md](09-risk-control-ui.md)。

---

## 6. 关键决策清单（需拍板）

以下决策会改变后续 spec。每条给出推荐，但**最终由你裁定**；未裁定的项在对应分册里以「待决」标注，不阻塞其余部分。

| # | 决策 | 选项 | 推荐 | 归属步 |
| --- | --- | --- | --- | --- |
| D1 | **日线唯一真源** | (a) 仅 `ib-daily` 为日线真源，盘中价另开命名空间 (b) 合并 `ib-daily` + `ib-delayed` 取最新 | **(a)**。日线窗口只许日线进入，盘中价另立 `last_intraday` 概念 | 1 |
| D2 | **合成 `seed` bar 的处置** | (a) 从 `market_bars` 删除并禁止再写 (b) 保留但所有读路径排除 | **(a)**，并保留 `SEED_CLOSE` 仅作单元测试夹具 | 1 |
| D3 | **历史长度目标** | ≥252 交易日 / ≥300 交易日 / 视 vendor 上限 | **≥252 交易日**；不到就**改 tag 名**（`HIGH_52W` → `HIGH_RANGE`），不假装 | 1 |
| **D4a** | **本步是否引入 IV 口径** | (a) `RV × 倍数` (b) 接 IB 链 IV (c) 跨式近似反推 **(d) 本步不引入，只去伪 + 留接口** | **✅ 裁定：(d)**。实测：(c) 因**分子冻结**退化为**正线性缩放**，`iv_rank` 逐位不变；`option_choices` 无 bid/ask/mid/IV 列，(b) 物理上取不到 | 4 |
| **D4b** | **真 IV 的获取路线与排期** | 每 cycle 采 ATM 链 mid → `chain_marks` → 解 BS 得 σ；排期(a) 整步延后 (b) **只提前采集** (c) 采集+消费一起提前 | **✅ 裁定：只提前采集（b）** —— 采集挂步 1 之后（静默期即刻计时），消费留步 5 之后 | 4b① / 4b② |
| D5 | **合法短仓组合集** | 是否允许同标的同时存在 short put 与 short call | **✅ 裁定并落地：允许**。轮动常态（short put ＋ 持股 ＋ short call）放行；仍拒重复空 put、strangle 叠仓、以及超出持股覆盖的空 call。`strict_conflict` 可一键收回，默认 `False` | 2 |
| D6 | **CC 持股粒度** | contracts ≤ `floor(shares/100)`；不满 100 股时 | **拒绝并给出明确原因文本**，不静默放过 | 2 |
| D7 | **ticket 实体化方式** | (a) 新表 `tickets` + `drafts.ticket_id` (b) 仅用同批次 id 分组 | **✅ 裁定并落地：(a)**。表在 `038_tickets.sql` | 6 |
| D8 | **开仓时段语义** | (a) 扫描全天、开仓许可仍限 Athena slot（可配置）(b) 完全放开时段 | **✅ 裁定并落地：(a)**。工作日 07:00 至午夜观察，草案仍限 Athena slot | 7 |
| D9 | **Long 可达方式** | (a) 逐标的设 `intent=accumulate` (b) 新增 `may_buy` 与 intent 正交 | **✅ 裁定并落地：(b)**。缺省是 Long 且意图不是 Income，不是「必须 accumulate」 | 7 |
| **D36** | **`min_iv_rank_new_short` 在 D4a 期间怎么办** | (a) 改指向 `rv_pctl` 并重命名 (b) 保留现状、改名说明为"价格位置过滤" (c) 临时置 0 | **✅ 裁定并落地：(a)**。字段已改名，读 `rv_pctl`。`paper` 档为 40。**与 `rv_high_pctl` 同卡已落地**（`Volatility reading`，`/risk` 页） | 7 / 9 |
| **D37** | **行权价带的口径** | (a) 固定 `strangle_otm_pct = 10` (b) 固定调小（如 5）(c) **按 `σ_ref × 0.5 × √T` 缩放、以 delta 目标选档** (d) 纯 delta、无护栏 | **✅ 裁定：(c)** —— `strangle_otm_pct` 更名 `chain_band_pct`（发现带宽 25），选择由 `screener.candidates` 按目标 delta 做，护栏 `[3%, 20%]` | 5 |
| **D38** | `iv_rv_multiple` 的取值与它算什么 | (a) 写死代码 (b) **进 Settings，按 `RV20` 三档默认 1.05 / 1.35 / 1.80，标注"假设非测量"** (c) 全取 1.0 | **✅ 裁定：(b)** | 5 |
| **D39** | **行权价带的字段放在哪张卡片** | (a) 单开"Strangle band"卡片 (b) 并入 `Volatility reading` (c) 放回原 `strangle_otm_pct` 的位置 | **✅ 裁定：(b)** —— 与 `rv_window` / `rv_high_pctl` / `rv_low_pctl` 同卡 | 9 |
| D10 | **Engine A 的 `choose_tactic`** | (a) 删除 OPEN_* 分支，只留 phase + tags (b) 保留但现在这样改写成 HOLD | **✅ 裁定并落地：(a)**。`phases.py` 不再写开仓 tactic | 6 |
| D11 | **LLM 的权限边界** | (a) LLM 只能提名，合法性与尺寸由代码定 (b) LLM 可否决合法提案 | **✅ 裁定并落地：(a)**。Narrator 只能解释或换一条已列出的行权价 | 6 |

**决策总数：D1–D39。** 上表是**跨步**的主干决策（其中 **D4 已拆为 D4a / D4b**）；其余是各步在细化时新发现的（D12 保证金估计式、D13 重试次数、D14 CHECK 约束、D15 预过滤阈值、D16 指标落库、D17 IV 旧名退场、D18 regime 缺数据、D19 delta 算法、D20 流动性列、D21 top-N、D22 成本价口径、D23 状态落库、D24 收缩程度、D25 腿数上限、D26 验收档位、D27 验收工装、D28 观察窗口、D29 面板形态、D30 风险轴口径、D31 相关性表达、D32 三条约束取值、D33 `PROFILES` 结构、D34 口径的 UI 权限、D35 Portfolio budget 卡片时机、**D36 `min_iv_rank_new_short` 的反相余毒**、**D37 行权价带口径**、**D38 `iv_rv_multiple`**、**D39 带的字段归属**）。逐条定义在对应分册的「决策点」小节：

| 决策 | 所在分册 |
| --- | --- |
| D1 / D2 / D3 | [01](01-price-single-source.md) |
| D5 / D6 / **D12** | [02](02-safety-invariants.md) |
| D13 / D14 / D15 | [03](03-audit-discernibility.md) |
| **D4a / D4b** / D16 / D17 / D18 | [04](04-indicator-tags.md) |
| D19 / D20 / D21 / D22 / **D37 / D38** | [05](05-screener-metrics.md) |
| D7 / D10 / D11 / D23 / D24 / D25 | [06](06-wheel-state-machine.md) |
| D8 / D9 / D26 / D27 / D28 / **D36** | [07](07-enablement-acceptance.md) |
| D29 / D30 / D31 / D32 | [08](08-portfolio-diagnostics.md) |
| **D33 / D34 / D35 / D39** | [09](09-risk-control-ui.md) |

**已裁定**（2026-10-10，两轮）：

| 轮次 | 裁定 | 落地步 |
| --- | --- | --- |
| 一 | **D26**（`paper` 档按 07 册建议值）、**D4a**（本步不引入 IV，只去伪 + 留接口） | 7（D26 已落地，活账户未切换）／4（D4a 已落地） |
| 二 | **D4a/D4b 拆分**（确认）、**D36 (a)**（换轴改名）、**D37 (c)**（按波动率缩放的 delta 目标）、**D38 (b)**（进 Settings 标"假设"）、**D39 (b)**（并入 `Volatility reading`）、**D4b (b)**（只提前采集） | D4a 已落地。D37 / D38 已随步 5 落地。D36 的换轴已在步 7 落地。**D39 已落地**：`Volatility reading` 卡在 `/risk` 页（`pages.py:2548` 定义、`:2868` 挂载），`chain_band_pct` / `strangle_delta_target` 与 `rv_*` 同卡。4b① 采集已落地，4b② 未做 |
| 三（2026-11-03，**追认**） | **D5**（允许 short put ＋ short call 并存）、**D9**（确认 `BUY` ＋ `OPEN_CSP` 必须可达） | **两条都已落地，本轮是补裁定、不改行为**。D5 见 [02](02-safety-invariants.md) §3.3 代码对照；D9 见 [07](07-enablement-acceptance.md) §3.1 |
| 四（2026-11-03，**追认 31 条**） | **D1、D2、D3、D6、D7、D8、D10–D25、D27–D35** —— 即「40 个决策节点 − 前三轮已裁定的 9 条（`D4a`/`D4b`/`D5`/`D9`/`D26`/`D36`/`D37`/`D38`/`D39`）」 | **26 条纯追认现行实现，5 条附修正动作**：`D1` 表述改为「close 可取最新、high/low 锁日线」、`D15` 追认 63 但把常量挪进 Settings、`D18` 追认语义并补拉 SPY 日线、`D33` 追认分工但位置元组改具名字典、`D35` 单开 `Portfolio budget` 卡。**决策层面至此零待决**；剩余是实施欠账，见 §6 末 |
| 五（2026-11-05，**追认旁支 18 条**） | **D40–D45**（[11](11-draft-reasoning-counsel.md) 草案推理深度）、**D46–D50**（[12](12-germany-equity-ifx.md) 德国 IFX 股票）、**D51–D57**（[13](13-portfolio-advisor.md) 组合顾问） | **15 条按现行追认，3 条附修正**：`D42` fact-pack 回退文本要标注「本地生成」；`D52` 篮子由 6/7 半导体换成 `QQQ/SPY/IWM/TLT/GLD/SOXX/NVDA`；`D54` 追认语义但删掉从未被读取的 `profit_take_relief_pct`。至此 **D1–D57 全部 58 个节点均有裁定** |
| 六（2026-11-21，**新增 14 册 8 条**） | **D58–D65**（[14](14-guardian-escalation.md) Guardian 风险监测层与任务告知） | **8 条全取推荐、零偏离**：五档阈值 20/10/5%＋90%、独立 `/guard` 页、NY 锚定两跑、5 分钟仅 red+black 催办、逐条三态闭环、`unmanaged` 意外持仓、家用专用 Mac mini、10 分钟心跳。与前五轮不同：这 8 条是**裁定后将要实现的新层**，不是追认已上线行为。至此 **D1–D65 共 66 个节点全部有裁定** |
| 七（2026-11-21，**D66 单条补裁定**） | **D66**（[14](14-guardian-escalation.md) §7 第七轮：stop line 的处置） | **全取推荐**：删除 R1 里无生产者的 `stop_line` / `trim_line` / `market_price` 与两个死旗标，改为调用方传入 `pending_action` 镜像顾问 `close` / `take_profit` / `trim`；操作者自定价格线只归 R5。**不新增 Settings 字段、不加迁移、不改 advisor / manage / drafts**。至此 **D1–D66 共 67 个节点零待决** |
| 八（2026-11-21，**R7 企划七条**） | **D67–D73**（[14](14-guardian-escalation.md) §7 第八轮／§13.6：午間 Regime Label） | **7 条全取推荐、零偏离**：只读注解不 gate（D67）、降級 `unknown` 不新增源（D68）、组合级存一次注入 `agents.py`（D69）、扩 `/portfolio-analysis`（D70）、单次 12:30 ET Run C（D71）、可重放 `evidence` 且明確否決「80% 機構意圖」（D72）、每个 `unknown` 就地标注缺失原因（D73，由 Q2 附注拆出）。**七条全取 (a) ⇒ §1／§6 边界一条都不用改**；R7 从 Planning 转为已裁定、契约冻结，实现仍待 R4（R3 已于 2026-11-22 交付，`C-20261122-1`）。至此 **D1–D73 共 74 个节点零待决**（当时 14 册 §16 为**待裁定补充企划、未编号**，不属本轮裁定；已于第九轮裁定为 D74–D79，见下行） |
| 九（2026-11-22，**R7 VIX 补充企划六条**） | **D74–D79**（[14](14-guardian-escalation.md) §7 第九轮／§16.5：VIX 预警视角） | **六条中五条取推荐、一条明确偏离（Q2／D75）、零跳过**：Q1 扩 R7 §13.4 只读注解维度并登记 §13.9 四个 VIX 维度（D74）；Q2 操作者明确不选推荐 (a)，手写「add new feeds or build using IBKR」（D75，偏离）；Q3 剥掉动作只留只读状态标签、附注「symbols are for an example」⇒ 举例标的不得硬编码（D76）；Q4 0–5 分改为展示用命中维度数、不新推送、不进 nag（D77）；Q5 11/13 仅未核实第 6 例、**明確否決**作为验收（D78）；Q6 由 Q2 偏离拆出，裁定**另起「R7 数据源」裁定轮、本批次 §6 零修订**（D79）。**§1「no orders / no tactic changes」与 §6「No new market data sources」两条边界仍零修订**，零代码、零迁移，四维度暂 `unknown` ＋ 就地原因。至此 **D1–D79 / 80 个节点零待决** |
| 十（2026-11-22，**R4 实现契约四条**） | **D80–D83**（[14](14-guardian-escalation.md) §7 第十轮／§17.6：Telegram 催办与 dead-man） | **四条中三条取推荐、一条明确偏离（Q4／D83）、零跳过**：Q1 裁 (a) dead-man 只做进程内可观测（run 失败行 ＋ 5 分钟心跳 ＋ 重启后补报），「死亡期间实时告警」归 R6 外部 watchdog，§4 R4 验收栏记口径校正、不改 D65 原文（D80）；Q2 裁 (a) `athena_bots.register_callback(prefix, handler)` 由 `loop.py` 注入 `guardres` → `gv.resolve`，零环依赖（D81）；Q3 裁 (a) 专用 daemon 线程固定 `Event.wait(300)`，不动 `cycle()`（D82）；Q4 操作者手写「每一個 position state 和 portfolio state 管理、state 要有 action/alert 唯一性、未解決不重加、萬一重複了去重也是必要的一個監測」⇒ **偏离推荐 (a) 的进程内存去重**，改裁**唯一性下沉到 R2 state 层**（复用 `guardian_alerts_live` 部分唯一索引 ＋ `sync()` reconcile）＋ 重复 live 行自检；补充确认问项取 (a)「复用 R2 state 唯一性」，逐条发送 ＋ 每条 inline Resolve 保留（D83）。**§1／§6 两条边界与「no second channel」仍零修订，零新迁移、`055` 不动**。至此 **D1–D83 / 84 个节点零待决** |

> **"追认"的意思要写清**：第三轮不是新决策，而是把**已经上线并在运行**的两条行为正式补进裁定表。核实依据是代码与活配置，不是这两句话本身 —— 见 §6 末的核实结论。

**步 1–4 已落地的决策**（2026-10-11，按代码，不单按推荐）：

| 决策 | 落地 |
| --- | --- |
| D1 | 一日一根。同日 `ib-delayed` 更新 close，high/low 留 `ib-daily` |
| D2 (a) | 迁移 `027` 删除 `seed` 与 `pool-sync` |
| D3 | 不足 252 日记 `history_short`，tag 改为 `HIGH_RANGE` |
| D5 | 允许 short put 与 covered call 并存；`strict_conflict` 可收回 |
| D6 | 覆盖不足则拒绝，并写明缺多少股 |
| D12 (a) | `margin_rate` 默认 20% |
| D13 | 非法回复重试 1 次 |
| D14 (a) | 迁移 `033`，含第五态 `observed` |
| D15 | 预过滤下限 **63** 根（未绑 252） |
| D16 (a) | `symbol_phases.indicators` jsonb |
| D17 (a) | `HIGH_IV` / `LOW_IV` 保留别名，不再产生 |
| D18 | regime 指数 `SPY`；缺 bar 记 `regime_unknown` |
| D19 (a) | Black–Scholes delta，`r = 0` |
| D20 (a) | `option_choices` 可空的 bid / open interest / volume / iv，暂不写入 |
| D21 | 每张表最多 3 行，少则全给 |
| D22 (a) | 备兑底价是持股 `avg_price` |
| D37 (c) | 发现带宽 `chain_band_pct` 默认 25；卖出距离按波动率宽度 |
| D38 (b) | 三档倍数在 Settings，文案标明是假设 |

**步 6 已落地的决策**（2026-10-11）：D7、D10、D11、D23、D24、D25，都按推荐。另有四条不在原稿表里的裁定：没有 `CALLED_AWAY`；1–99 股是 `ODD_LOT`，covered call 仍拒绝；收入型回调可单独开 put；奇数股在高位时草案买满 100 股的缺口。

**步 7 已落地的决策**（2026-10-11）：D8 (a)、D9 (b)、D26 (b)、D28、D36 (a)。D27 只落地了干跑开关。D9 的缺省是 Long 且意图不是 Income。活账户没有切到 `paper`。

**决策层面零待决**。D1–D39（40 个节点，`D4` 拆两段）已全部裁定：前三轮 9 条，第四轮追认 31 条；连同旁支 D40–D57、Guardian 层 D58–D66、第八轮 **D67–D73（R7）**、第九轮 **D74–D79（R7 VIX）** 与第十轮 **D80–D83（R4）** 及第十一轮 **D84–D94（R5／架构拆分）** ＋ 第十二轮 **D95–D101（R6）** ＋ 第十三轮 **D102–D108（R7）** ＋ 第十四轮 **D109（10Y 逻辑退役，明确偏离推荐）** ＋ 第十五轮 **D110（Guidance 篮子取推荐案 A，取代 D52）** ＋ 第十六轮 **D111（VIX data-only IB 自动历史，取代 D108 manual-only）**，合计 **D1–D111 / 112 个节点全部有裁定**（累计 **54 条：50 取推荐、4 偏离 D75／D83／D88／D109、零跳过**）。D29–D32 已随步 8 落地。D5 与步 6 已落地。**剩下的不是决策，是实施欠账**（见 §6 末）。

> **旁支 18 条已于 2026-11-05 一并追认**（`D40–D57`，见第一张已裁定表的第五轮）。**D1–D57 共 58 个节点全部有裁定**，不再有任何一条处于"自述落地、未经拍板"的状态。其中 3 条附了修正动作（`D42` / `D52` / `D54`），已并入 §6 末的实施欠账表。

> **2026-11-21 新增第六轮**：[14 册](14-guardian-escalation.md) 的 **D58–D65 共 8 条全部裁定**，至此 **D1–D65 共 66 个节点零待决**。与前五轮性质不同 —— 前五轮是把"已上线"补成"已拍板"，第六轮是**批一个尚未实现的新层**（Guardian 风险监测与任务告知）。它的 6 个迭代 R1–R6 属于实施欠账的**新增组**，见 §6 末；裁定后 R1 已解除阻塞，但本轮仍零代码改动。

> **2026-11-21 第七轮（补裁定）**：**D66** 全取推荐 —— stop line 不臆造，删除 R1 无生产者的分支、改为镜像顾问 `pending_action`，价格触发线只归 R5。至此 **D1–D66 共 67 个节点零待决**。与第六轮不同，此轮**附 R1 代码修订**（`C-20261121-4`），是本日唯一带代码改动的裁定轮。

> **2026-11-21 第八轮（R7 企划裁定）**：操作者确认 §13 合并文档后，按「每個問題問我一遍」分两轮逐条问 Q1–Q7（Q2 附注「we should advise user why VIX is missing」拆成 Q7 单独再问），**7 条全取推荐、零偏离**，裁定后编号 **D67–D73**。至此 **D1–D73 共 74 个节点零待决**。**七条全取 (a)** ⇒ 14 册 §1「no orders / no tactic changes」与 §6「No new market data sources」**均未修订**；R7 保持只读注解、不新增数据源、不 gate、不新开页、不进 nag 循环，实现仍依赖 R3 ＋ R4。本轮**零代码改动**（`C-20261121-7`）。
>
> **2026-11-22 第九轮（R7 VIX 补充企划裁定）**：操作者确认 §16 合并文档后，按「每個問題問我一遍」分两轮逐条问 Q1–Q6（其中 Q6 由 Q2 的偏离答案拆出），**六条中五条取推荐、一条明确偏离（Q2／D75「add new feeds or build using IBKR」）、零跳过**，裁定后编号 **D74–D79**。至此 **D1–D79 / 80 个节点零待决**。Q1 裁 (a) ⇒ [14 册](14-guardian-escalation.md) §13.9 补登记四个 VIX 只读维度（§13.4 加 pointer），**D67–D73 七条结论与 §1／§6 两条边界一字未改**；D75 的「新增行情源」意图由 Q6 → **D79** 排到独立「R7 数据源」裁定轮 ⇒ 本批次 §6 零修订、四维度暂 `unknown` ＋ 就地原因。本轮**零代码改动**（`C-20261122-3`）。
>
> **2026-11-22 第十轮（R4 实现契约裁定）**：操作者 `Start R4`，先按 doc-first 合并落地前契约（14 册 §17 ＋ `C-20261122-4`），再逐条裁定 Q1–Q4（Q4 手写答复后另补一次「state 唯一性落点」确认问项）。**四条中三条取推荐、一条明确偏离（Q4／D83）、零跳过**，编号 **D80–D83**。至此 **D1–D83 / 84 个节点零待决**。**§4 R4 验收栏的 dead-man 悖论按 D80 记为「口径校正」、不改写历史原文**：R4 只做进程内可观测 ＋ 重启后补报，「死亡期间实时告警」归 R6。四条全落在既有接缝内 ⇒ **§1／§6／「no second channel」零修订、零新迁移、`055` 仍归 R7 `regime_labels`**。裁定轮零代码；**实现、验证与交付记录已回填 14 册 §18 与 `C-20261122-6`**。
>
> **2026-11-22 第十一轮（R5 实现契约裁定 ＋ 架构拆分）**：操作者 `start on R5`，先按 doc-first 合并 14 册 §19 落地前契约（`C-20261122-7`），再分两轮逐条裁定 Q1–Q7（Q5 手写偏离后先只读核实、再补确认问项；确认问项两份手写答复引入 processor／VIX ticker 新架构意图 ⇒ 另补四问；其中第 4 问又手写「I am not sure」，按第十轮 Q4／D83 先例再补一次 R5 价格源确认）。**十一条中十条取推荐、一条明确偏离（Q5／D88）、零跳过**，编号 **D84–D94**。至此 **D1–D94 / 95 个节点零待决**。**D91 取 (a) 拆分**：R5 按已答 Q1–Q7 落地，processor 机制与 VIX ticker 归独立「R7 数据源」裁定轮（D79），该轮须先显式修订 §6 ⇒ **本批次 §1／§6 零修订、零代码、零迁移、`055` 仍归 R7 `regime_labels`、不建 `056`**。D92–D94 为该未来轮的**预裁定输入**，不是 R5 实现指令。§4 R5 验收栏的 `VIX > 38` 例子按 D84 记「口径校正」、不改写历史原文；「一个轮询间隔」＝ 300s（D87）、价格取 `last_tradeable_price()`（D94）。裁定轮零代码（`C-20261122-8`）；实现与交付记录另起 14 册 §21。

### D5 / D9 追认的核实结论（2026-11-03，读代码与活配置快照）

| 项 | 核实方式 | 结论 |
| --- | --- | --- |
| D5 组合是否真被放行 | `drafts.py:197` — `strict_conflict=False` 时跳过一刀切 | ✅ 放行。活配置 `risk.strict_conflict = False`，所以「short put ＋ 持股 ＋ short call」现在是可表达的 |
| D5 的拦截边界是否与矩阵一致 | `drafts.py:219-225` `_conflict_reason`、`:199-202` `_cover_reason`、`:243-273` `_held_call_contracts` | ✅ 一致。重复空 put、strangle 叠仓、无覆盖空 call 均被拒；**双开 CC 是靠覆盖度挡住**（持仓 ＋ 在挂 ＋ 未决草案三者求和），不是靠冲突表 |
| D9 `BUY` 是否可达 | `wheel.py:336` `may_buy()`；活配置 34 标的 | ✅ **25/34 可达**（显式 `may_buy=true`）。`intent=both` 的 18 个**全部**带显式 `may_buy=true`，所以「缺省放宽到 `both`」这条在实盘**没有落到任何标的**上 |
| D9 的 `BUY` ＋ `OPEN_CSP` 同票据 | 07 册 G1 夹具 | ✅ `may_buy` 打开时同一 ticket 产 `BUY`（`leg_index=0`）＋ `OPEN_CSP`（`leg_index=1`） |

**顺带核对的活配置取值**（不是 D5/D9 的问题，但会误导读者拿旧裁定值对账）：活配置**按账户各一份**，三个 IBKR 账户**都不是** `harvest`，而是 `custom`。取值逐户不同，方向一致地**比 `paper` 稿更保守**：

| 账户 | `profile` | `max_position_per_symbol` | `min_dte_new` | `min_rv_pctl_new_short` | `otm_floor_pct` | `strangle_delta_target` |
| --- | --- | --- | --- | --- | --- | --- |
| Primary `U3311187` | `custom` | 80000 | 30 | 50 | 5 | 0.28 |
| Relaxed `U3726383` | `custom` | 80000 | 30 | 60 | 8 | 0.16 |
| Defensive `U9390859` | `custom` | 80000 | 30 | 45 | 4 | 0.30 |
| paper `DUR253115` | `paper` | 20000 | 21 | 40 | 3 | 0.28 |
| `ZZTEST` | `standard` | **0** | 7 | 50 | 3 | 0.28 |

`min_rv_pctl_new_short = 40` 与 `otm_floor_pct = 3` 是 **`paper` 档的基准**，不是三个活账户的现行值 —— 三个活账户都把 RV 门与最小距离收紧（最紧的是 Relaxed：60 / 8 / δ 0.16），方向与「Relaxed 是长期低维护、低风险」相符。这属上线后的调参，**不改变已裁定的语义**。

> **`max_position_per_symbol = 0` 的正确读法**（此处更正先前的误判）：它**不是**未解除的缺陷。`drafts.py:585` 的 docstring 写明「One when the money cap is off」，`pages.py:2805` 的界面帮助写明「Zero turns this off」—— 「关掉钱上限 ⇒ 一次开一张」是**写进语义**的行为。`drafts.py:723-726`（标价缺失时不再要求 mark）与 `:1627`（`_amend_cap` 回落到 `max_contracts_per_symbol`）都按同一口径分支，三处一致。三个 IBKR 账户现为 **80000** 名义金额上限（簿记币种，含 FX），`paper` 为 20000，故实盘仓位计算**是活的**。
>
> 取 0 的只有 `ZZTEST`（`standard` 种子档）；而 `model.py:18` 的字段默认值本身就是 `= 0` —— 含义是**任何新建账户若不显式设值，会落在「一张永远」**。历史快照里 `U9390859` 曾有 131 个版本跑 `harvest` 且取 0，2026-10-15 03:19 切到 `custom` / 80000 后解除。要防的是**种子默认值**，不是运行时逻辑；这条应在建户流程里填正数，而不是改 `open_quantity`。

### 实施欠账（第 4、5 轮追认之后，2026-11-05）

决策已全部清零（D1–D57，58 个节点）。以下是**要动手做的事**，按依赖排序。1–3 来自第五轮的三条修正，4–6 来自第四轮，7–9 是既有欠账。

| # | 待做 | 依据 | 性质 | 阻塞谁 |
| --- | --- | --- | --- | --- |
| 1 | fact-pack 回退文本要**标注来源**（本地生成），让读者能区分模型输出与代码拼装 | D42 | 只改 `draft_facts` / 文案拼装层，不动逻辑 | 无 |
| 2 | 删掉 `profit_take_relief_pct`：`model.py:161` 字段、`pages.py:2931` UI 行、`:2963` 保存分支 | D54 | 删除 ＋ 迁移（字段下线）；**策略层本来就没读过它，删了不改行为** | 无 |
| 3 | ~~篮子换成 `QQQ, SPY, IWM, TLT, GLD, SOXX, NVDA`~~ ⇒ **✅ 已解除（2026-11-24，D110／`C-20261124-9`）**：篮子改 `SPY, QQQ, IWM, EEM, SMH, NVDA`，`model.py:157` 与活库设置同步；D52 的 `TLT`／`GLD` 因 `dir_conf=P(r>0)` 符号反转被移除、`SOXX` 换 `SMH`。见 [14 册 §30](14-guardian-escalation.md) | ~~D52~~ **D110** | 改 `model.py:157` 的 `default_factory` ＋ `UNIVERSE_SEED` 补 `IWM`／`EEM` | 第 6 条仍需独立确认（进 universe ≠ 被拉到 bar） |
| 4 | `_MIN_BARS` 由代码常量（`agents._MIN_BARS = 63`）挪进 Settings | D15 | 加字段 ＋ 迁移；行为不变 | 无 |
| 5 | `PROFILES` 的位置元组改具名字典（保留 `GRADE_KNOBS` 分工） | D33 | 纯重构，**断言 `matched_profile` 结果不变** | 无 |
| 6 | 补拉 SPY 日线，一次、只存一处 | D18 | 数据任务；**第 3 条做完后 SPY 自动进 universe，本条退化为"确认它真被拉到"** | 步 4 的 `REGIME_RISK_OFF` 目前**不可能触发** |
| 7 | 单开 `Portfolio budget` 卡，搬 `max_bucket` / `max_assign` / `min_cash_after_assign` / `assign_delta` 出 Limits | D35 | 页面结构调整；`Limits` 卡现已有 19 个字段 | 无 |
| 8 | 4b② 真 IV 消费（`chain_marks` → 解 BS 得 σ → 替换 `estimated_iv()`） | D4b | 步 5 之后的独立排期 | D30 的 (a) 路线、D20 的 `iv` 列都等它 |
| 9 | 建户流程里显式填正数 `max_position_per_symbol` | 种子默认 `model.py:18` | 流程约定，不改代码 | 新账户否则落「一张永远」 |

> **两条要先说清的严重性**：
>
> **第 6 条**：`SPY` 在 `market_bars` 里是 **0 行**。D18 追认的「缺数据 fail-open 并记 `regime_unknown`」不是兜底路径，而是**唯一路径** —— 这个 regime 层从上线起就没工作过。第 3 条换篮子会让 SPY 进 universe，但「进 universe」不等于「被拉到 bar」，所以第 6 条仍要确认。
>
> **第 2 条**：`profit_take_relief_pct` 不只是"没生效"，它的 UI 帮助文案还**明确宣称**它会从止盈阈值里扣点、且不低于 20。一个写着会做事、实际不做事、还解释了怎么做的旋钮，比没有这个旋钮更危险 —— 这正是 D34 推翻「假选项」时用的同一条理由。

### 实施欠账 · 新增组（第 6 轮裁定之后，2026-11-21）

以上 9 条是**旧层的补欠**。下面是 [14 册](14-guardian-escalation.md) 批的**新层**，与前 9 条不同：它不改任何既有行为，是 R1–R7 七个全新迭代。裁定已全部完成（**D58–D73 共 16 条全取推荐、零偏离；＋ 2026-11-22 第九轮 D74–D79 六条，五条取推荐、一条明确偏离 D75、零跳过 ；＋ 第十轮 D80–D83 四条，三取推荐、一条明确偏离 D83、零跳过；＋ 第十一轮 D84–D94 十一条，十取推荐、一条明确偏离 D88、零跳过 ⇒ 共 44 条**；D66 为 R1 交付后补裁定，D67–D73 为第八轮 R7 裁定，D74–D79 为第九轮 R7 VIX 裁定），**R1 已交付并经 D66 修订、R2 已交付并验证（均 2026-11-21）、R3 已交付并验证（2026-11-22）**。**D1–D101 / 102 个节点零待决**；R4 已交付并验证（2026-11-22，`C-20261122-6`，§17 契约／§18 交付记录）；R7 已裁定、契约冻结，实现仍待 R4；**R5 已交付并验证（2026-11-22，`C-20261122-10`，14 册 §19 契约／§21 交付记录）、零迁移、§1／§6 边界零修订**；**R6 已交付并验证（2026-11-24，`C-20261124-1`，14 册 §22 契约／§23 交付记录）、零迁移、零运行时核心改动、§1 原文不动、§6 仅 D100 已裁定窄 carve-out**。**另：14 册 §16 VIX 预警视角补充企划已于第九轮裁定（D74–D79，`C-20261122-3`）—— 四个只读维度登记进 §13.9，§1／§6 边界零修订、零代码、零迁移；「新增行情源／用 IBKR 建」的意图由 D79 排到独立「R7 数据源」裁定轮（尚未开工）。** 按依赖排序：

| 迭代 | 待做 | 依赖 | 验收 |
| --- | --- | --- | --- |
| ~~**R1**~~ | ✅ **已交付 2026-11-21**（`C-20261121-3`）：`athena_risk/guardian.py` 纯函数，51 例单测、全量 229/229、5 仓位手核与 §3 面板示例一致、变异测试通过。**同日经 D66 修订**（`C-20261121-4`）：删除 stop_line 死分支、加 `pending_action` 镜像，单测数见 §9。详见 [14](14-guardian-escalation.md) §9 | — | 已验收 |
| ~~**R2**~~ | ✅ **已交付 2026-11-21**（`C-20261121-5`）：`guardian_alerts` 表（迁移 `053`）＋ `/guard` 五色板 ＋ Resolve / Skip+reason / auto-clear 三态；`guardian_view.py` 快照构造（`pending_action` 由 `today_signals()` ∩ pending 草案门控，批准草案即 auto-clear，不碰 `drafts.decide()`）。R2 单测 60/60、全量 291/291、真实 Postgres 迁移与 GET/POST 集成验证、两轮变异测试通过。契约见 [14](14-guardian-escalation.md) §11，交付记录 §12 | R1 | 已验收 |
| ~~**R3**~~ | ✅ **已交付 2026-11-22**（`C-20261122-1`）：`guardian_schedule.py` 纯 ET／DST 锚定（`ZoneInfo("America/New_York")`，不用 `slots.py` 的硬编码切日）＋ `guardian_runner.py` daemon 线程 ＋ `054_guardian_runs.sql` append-only grade 表（唯一键幂等）＋ `/guard` 只读「Scheduled runs」卡。**A/B 在 EDT 落 20:30/21:35 HKT、EST 落 21:30/22:35 HKT**（D60 案例逐格一致）；**Run C 12:30 ET 只派生不执行**，预留给 R7（D71）。工作日触发、无假日历（诚实留白）。契约见 [14](14-guardian-escalation.md) §14，交付记录 §15 | R2 | 跨 DST 边界两种偏移都落在正确 HKT 墙上时钟 |
| ~~**R4**~~ | ✅ **已交付 2026-11-22**（`C-20261122-6`）：Telegram 每 5 分钟逐条催办（每条 inline Resolve，`guardres` → `gv.resolve`）＋ dead-man 进程内可观测（失败行／5 分钟心跳／重启后补报）＋ 重复 live 行自检；**唯一性下沉 R2 state 层**（`guardian_alerts_live` 部分唯一索引 ＋ `WHERE NOT EXISTS`），不建内存去重表、零新迁移。R4 单测 63/63、全量 425/425、六组变异测试、真实 Postgres 19/19。契约见 [14](14-guardian-escalation.md) §17，交付记录 §18 | R3 | 手机点 Resolve 停催；杀掉 orchestrator 的「guardian is down」按 **D80 口径校正**归 R6 外部 watchdog（§4 验收栏已记，不改写 D65 原文） |
| **R5** | 触发线（`NVDA < 118` / `VIX > 38` / `MRVL > 145`…）作为一等告警源，复用同一 store 与催办路径 —— 早前「每日执行卡 A/B/C」里的选项 C。**✅ 已交付并验证 2026-11-22（`C-20261122-10`）：14 册 §19 已裁定（D84–D90）、§20 架构拆分（D91–D94）、交付记录 §21；零迁移、§1／§6 边界零修订** | R4 | Settings 设一条，paper 穿越后一个轮询间隔内告警 |
| **R6** | ✅ **已交付 2026-11-24**（`C-20261124-1`）：`deploy/macos/` stdlib-only 出站看门狗 ＋ 4 张 launchd plist ＋ runbook ＋ 38 单测；零迁移、零运行时核心改动。**第十二轮已裁定 D95–D101（§22 契约）**：专用常开 Mac mini（D64）；**出站 dead-man 打卡**由机箱外服务在 10 分钟静默后经既有 Telegram 通道告警（D95／D96／D97）；`launchd` 管 Postgres＋orchestrator＋可选 cloudflared（D98；IB Gateway 2FA 为一次性人工留白）；脚本落 `deploy/macos/` stdlib-only（D99）；§6 显式窄 carve-out（D100）；`IB_CLIENT_ID` env 分离（D101） | R4（可与 R3–R5 并行） | 断电测试：杀机收到心跳告警；重启后 Postgres／orchestrator／cloudflared 无需 shell 自恢复（Gateway 2FA 除外） |
| **R7** | ✅ **已交付 2026-11-24**（`C-20261124-4`，14 册 §25）：`055_regime_labels` 落地（迁移 50→51）、Run C 独立 daemon（`next_run(runs=("C",))`、R3 `EXECUTED_RUNS` 不动）、`market_bars source='ib-vix'` 手动同步对既有读者惰性、`/settings` VIX 卡 ＋ `Sync VIX Data`、`/portfolio-analysis` 午間 Regime 兄弟卡、`agents` 仅真实 label 注入；98 单测、17/17 变异、真实 Postgres 端到端。**✅ 已裁定 2026-11-21**（`C-20261121-7`，D67–D73）；✅ **落地前契约第十三轮已裁定 D102–D108（§24，`C-20261124-2`／`-3`）**：午間 12:30 ET **Run C**；股 × 10Y收益率 × 金 × VIX 水位 × 量能 ＋ 消息标签的**联合矩阵** → 封闭 `label` 词表 ＋ 定性 `close_bias`（非价格预测）；append-only `regime_labels`（`evidence` 可重放）；**组合级存一次、注入 `agents.py` 上下文**，只读注解、不改门控；扩 `/portfolio-analysis` 现有卡。5 个输入中 4.5 个无生产者 ⇒ 缺省 `unknown`、**就地标注固定原因**（D73）、不臆造。七条裁定见 [14](14-guardian-escalation.md) §13.6。**✅ 第九轮已裁定（2026-11-22，D74–D79，`C-20261122-3`）**：14 册 §16 VIX 预警视角（5 条规则、5/5 输入无生产者）改写成**四个只读维度**并登记进 §13.9；Q2 偏离推荐要「新增行情源／用 IBKR 建」⇒ 由拆出的 Q6 → D79 排到独立「R7 数据源」裁定轮，**本批次 §6 零修订**、四维度暂 `unknown` ＋ 就地原因；D76 剥动作、D77 不推送、D78 不作验收 | R4（R3 已交付；并与 R5 的静态触发线划界） | 每条命中留 `evidence`、标签可由存下输入重放；5 个工作案例逐格校准，11/13 第 6 例仅未核实校准、**不作验收**；**⚠️ 第十四轮 D109（2026-11-24，`C-20261124-5`，14 册 §26）**：研究确认无 provider 能给 12:30 ET 盘中 10Y ⇒ **退役全部 10Y 逻辑**（明确偏离推荐）：删三行 10Y 规则、`LABELS` 7→4、维度 4→3、`VIX hits n/3`；§13.4／§13.5／§13.9／§25 四处显式修订；**零迁移、§1／§6 零修订、不接 feed** |

> **2026-11-22 R4 契约说明（第十轮裁定后回填）**：14 册 §17 的 R4 实现契约已 **✅ 裁定（Q1–Q4 → D80–D83）**，三条取推荐、一条明确偏离（Q4／D83）。§11 分册索引与 §12 号段注记已同步；**D1–D83 / 84 个节点零待决**。`055` 仍为 R7 `regime_labels` 预留号段、裁定零新迁移。见 `C-20261122-4`（契约）／`C-20261122-5`（裁定）；**R4 已交付并验证，见 §18 / `C-20261122-6`**。

> **排期提醒**：R1→R4 是脊柱（逐层依赖），R5 吃 R4 的催办路径，R6 是基础设施可并行。但 **R4 跑在一台会掉线的机器上等于虚假的安全感** —— R6 不应落后太远。本组与前 9 条互不阻塞，可独立开工。**R3 已交付（ET 锚定调度／Run C 派生已就位）；R7 已裁定（D67–D73）但实现仍依赖 R4（推送通道），不可越过脊柱单独开工；且需与 R5 的 `VIX > 38` 静态触发线划清语义（[14](14-guardian-escalation.md) §13.7）。**14 册 §16 的 VIX 预警视角企划已于第九轮裁定（D74–D79）：四个只读维度登记进 §13.9，不越过脊柱、本批次不新增数据源；「R7 数据源」须另起裁定轮显式修订 §6 后才可建生产者（D79）。**14 册 §17 的 R4 实现契约已于第十轮裁定（D80–D83）：dead-man 只做进程内可观测 ＋ 重启后补报，「死亡期间实时告警」归 R6（D80，§4 验收栏已记口径校正）；唯一性下沉到 R2 state 层（D83）。R4 实现不越过脊柱、零新迁移，已交付并验证（§18 / `C-20261122-6`）。**14 册 §19 的 R5 实现契约已于第十一轮裁定（D84–D90）：R5 v1 只接既有真源标的，`VIX > 38` 记已知留白；processor 机制与 VIX ticker 按 D91 拆到「R7 数据源」裁定轮，该轮须先显式修订 §6；D92–D94 为其预裁定输入（14 册 §20）；本批次零代码、零迁移、§1／§6 零修订，R5 不越过脊柱。**

> **2026-11-23 R6 裁定说明（第十二轮裁定后回填）**：14 册 §22 已 **✅ 裁定 D95–D101**，七条全取推荐、零偏离、零跳过。累计 **D1–D101 / 102 个节点零待决**（44 条裁定：41 取推荐、3 偏离）。**本计划首次真实边界修订（D100）**：§6 追加一条 R6 专用分句（允许出站 dead-man 打卡；告警仍走既有 Telegram 通道、不新增通知通道、隧道行为不变），原文三条分句与 §1 保持原文；按 §13.7 显式裁定、不在实现里顺手改。**零代码、零迁移**：`055` 仍归 R7 `regime_labels`、不建 `056`。§4 R6 验收栏按 D95／D98 以注记追加（断电告警由机箱外服务兑现、Gateway 2FA 记留白），不改历史原文；00 册本节 R6 行「exec-ib 为进程」按实测口径校正、不改 D64。裁定轮零代码（`C-20261123-2`）；实现与交付记录另起 14 册 §23。
>
> **2026-11-23 R6 启动说明（裁定前回填，历史记录）**：[14 册](14-guardian-escalation.md) **§22 落地前契约 ⚠️ 待裁定 Q1–Q7、未编号**（`C-20261123-1`）。本轮为**只读调研 ＋ 契约合并**，零代码、零迁移、不提交。实测结论：R4 心跳在本机 Postgres、发送端在同进程、两个 HTTP server 绑 `127.0.0.1`、唯一公网入口是随机 URL 的 quick tunnel 且无 health 路由 ⇒ §4 R6「断电测试：杀机收到心跳告警」在**单机内不可达**，须由机箱外的观察者或出站 dead-man 打卡承接（D80 在机器级的重演）。按依赖排序 R1–R5 已交付，R6 可并行但不应落后太远；**R7 契约仍冻结**，「R7 数据源」轮（D79）未开工。

---

## 7. 追溯矩阵（评审问题 → 步骤）

| 评审条目 | 问题摘要 | 解决于 |
| --- | --- | --- |
| §3.1 | 什么都开不出来（两处独立原因） | 6 + 7 |
| §3.2 | CC 无持股硬门，可裸卖 | **2** |
| §3.3 | 冲突规则禁掉轮动排列 | **2** |
| §3.4 | IV 代理语义反相、粒度退化 | **4（去伪）** + **4b①采集／4b②消费（真 IV）** + 9（可见性） |
| §3.5 | "52 周"轨道实为约 69 根 | 1 + 4 |
| §3.6 | 六月式 dip 不可表达 | 4 + 6 |
| §3.7 | 排列非一等公民、无批量风险 | 2 + 6 |
| §3.8 | quiet 与 broken 同色 | 3 |
| §3.9 | 无效调用多、审计噪声大 | 3 |
| §3.10 | 配置层堵死 Long | 7 |
| §3.11 | 数据源分歧 / 单到期 / 文档漂移 | 1 / 5 / 7 |
| **新增** | 跨标的资金分配完全缺失；I2 只做 ticket 内汇总；71% 的 watchlist 同属 `AI_NARRATIVE` 而无人可见 | 8 |
| **新增** | `strangle_otm_pct = 10` 是硬切而非中心带，七个标的的候选阶梯**全部落在 10% 之外**（`NVDA` 最浅 put −10.59%，与现价之间为空）；实务口径（30–45 DTE ≈ 28 delta）要求 `AAPL` ~5%、`MRVL` 7–10%，即**带宽必须随波动率变化** | 5（D37/D38） |
| Q1 | 提示词信息不足（CSP 无趋势质量、Call 无成本、Consolidator 无资金） | 4、5、6 |
| Q4 | 可加的指标 | 4 |

---

## 8. 里程碑

| 里程碑 | 含义 | 完成条件 |
| --- | --- | --- |
| **M0 看得对、说得清** | 系统对"价格"与"发生了什么"不再自欺 | 步 1 + 步 3 完成，且能证明：① 同一标的在全库只有一套日线口径；② 审计能区分**五类**结果（`drafted` / `quiet` / `no_data` / `invalid` / `observed`） |
| **M1 开得安全** | 任何开仓路径都坐在不变量之后 | 步 2 完成，G3 的四个负面用例全部通过 |
| **M2 挑得好** | 标的与落点由数字决定，而非模型直觉 | 步 4 + 步 5 完成，每条提案都能引用至少一个计算值 |
| **M3 走得起轮动** | 目标达成 | 步 6 已落地。步 7 的配置已落地，`paper` 档已可选。G1 与 G2 尚未在 `paper` 档上端到端通过。步 9 仍负责波动率卡与反相证据页 |
| **M4 赌注看得见、兜得住**（非关键路径） | 跨标的视角补齐 | 步 8 完成：I4 跨 ticket 配给生效（A1/A2）、I5 桶上限可约束、I6 指派后可承受；面板能一屏回答"现在赌几个因子" |

---

## 9. 明确不做（本套计划边界）

- **不写实现**。本套文档只到"方案 + 决策 + 修改逻辑"，不含可合并的代码。
- **不引入新策略产品**。仍是单一 NFR 策略，Long / CSP / CC 是它的腿。
- **不放开自动下单**。`all_orders` + 人工 Approve 不变。
- **不接新数据源**，**唯一例外是步 4b①**（为取真 IV 而采集 ATM 链 mid 到 `chain_marks`）。该例外**不在关键路径，但已裁定提前启动** —— 因为它的瓶颈是 20 个交易日**日历静默期**而非工时，且只写自己的表、对下游零影响。**只提前采集，不提前消费**（消费端仍排步 5 之后）。其余仍只扩展既有 IB 拉取窗口以满足 D3 的历史长度。
- **不动 fanit 同步**、不动云端部署。
- **不重建 Engine A 的相位机**。P1–P5 保留为上下文，只删它的开仓分支（D10）。
- **不做组合优化**。不实现均值-方差、最大 Sharpe、风险平价、Black–Litterman，也不估期望收益或 31×31 协方差。组合视角只以**约束**（I4/I5/I6）与**只读诊断**（步 8 的面板）两种形态存在；理由见 [08](08-portfolio-diagnostics.md) §3.3。
- **不伪造 IV**。步 4 期间 `estimated_iv()` 恒返回 `None`；任何以 `credit` 比值为基础的"IV"（含跨式近似）都属禁止项，因为它只能表达 `1/price`。

---

## 10. 全局风险与回滚

| 风险 | 说明 | 对策 |
| --- | --- | --- |
| 顺序被打乱 | 先做状态机、后修数据口径 → 状态机建在错误的价格上 | 依赖图为准；步 6 的门槛是 1/2/3 全绿 |
| 回滚需要连带回滚 | 若某步同时改了 schema 与逻辑 | 每步一次迁移、一次逻辑变更，**可单独回滚**；迁移一律向后兼容（加列/加枚举，不删列） |
| 验收靠"看起来对" | 没有可执行判据 | 每步分册的「验收标准」必须是可运行的命令或 SQL |
| 未知 tag 静默携带 | 新增指标后，未注册的 tag 会被带入审计与 prompt | 步 4 的 tag 注册表要求未知 tag 记 warning 并留痕 |
| 决策悬空 | 决策点未拍板导致 spec 分叉 | 第 6 节的 **D1–D39** 逐条裁定后，才进入对应步的开发。**步 1–7 的已裁定项已随代码落地**（D1–D3、D5–D12 中已列各项、D8、D9、D16–D18、D23–D26、D28、D36、D37、D38；D15 取了 63 而非 252）。**4b① 采集已落地，4b② 未做。** **D39 已落地**（`/risk` 页 `Volatility reading` 卡，`pages.py:2548` 定义、`:2868` 挂载）。D27 的夹具已落地，多日影子对照仍是操作步骤。其余待决 |
| **日历门被工时思维掩盖** | 步 4b① 的 20 个交易日静默期既不能加班压缩、也不能回填，一旦排到关键路径末端，`IV_RICH` 就会在整套改造完成后才开始计时 | 把它从关键路径拉出来挂到步 1 之后（本册 §3 的"日历门轨道"）；采集段**无下游读取方**，因此提前启动零风险 |
| **反相被"假修复"掩盖** | 最危险的失败模式：有人用一个恰好也是 `∝1/S` 的公式（如跨式近似）宣称修好了反相，而 `iv_rank` 逐位不变 | 步 4 的 A2（`phases.py` grep 零命中）、A3（**缩放不变性**检验）；步 9 的 A7③（套跨式近似后 `sanity` **仍须为 ⚠**）；以及步 9 §3.4 第 6 条禁止假旋钮 |
| **"假设"被当成"测量"** | 步 5 的 `iv_rv_multiple` 是操作者知识，一旦被下游（prompt / `IV_RICH` / 界面）当作 IV，整条 D4a 的诚实性就没了 | 04 册 §3.1.6 三条硬约束（不得称 IV、不得用于 `IV_RICH`、必须在 Settings 标注 assumption）；05 册 D37/D38 与 A15；09 册 A12 |

---

## 11. 分册索引

| 文档 | 内容 |
| --- | --- |
| [01-price-single-source.md](01-price-single-source.md) | 价格与 bar 单一口径（含 6 套口径清单、seed 污染取证、唯一真源定义） |
| [02-safety-invariants.md](02-safety-invariants.md) | 持股覆盖硬门、ticket 批量风险、状态感知冲突规则 |
| [03-audit-discernibility.md](03-audit-discernibility.md) | 回复 schema 校验＋重试、四态审计、预过滤 |
| [04-indicator-tags.md](04-indicator-tags.md) | **D4a：IV 反相去伪**（含恒等变换证伪）、新增指标、词汇表统一、结构化 tags。**4b① 采集已落地**（只追加 `chain_marks`）。**4b② 消费**留步 5 之后，未实施 |
| [05-screener-metrics.md](05-screener-metrics.md) | 每条 listed line 的指标计算与 top-N 筛选；**D37/D38：行权价带从固定 10% 改为按波动率缩放的 delta 目标**（含操作者实务口径的复现验证） |
| [06-wheel-state-machine.md](06-wheel-state-machine.md) | 轮动状态机、合法迁移表、ticket、LLM 角色收缩。**已落地（2026-10-11）**，见该册 §0 |
| [07-enablement-acceptance.md](07-enablement-acceptance.md) | slot 语义、Long 可达、`paper` 档、D36 换轴。**已落地（2026-10-11）**，见该册 §0。多日影子对照仍是操作步骤 |
| [08-portfolio-diagnostics.md](08-portfolio-diagnostics.md) | cycle 级配给 I4、因子桶上限 I5、指派暴露 I6、只读 `/book`。**已落地（2026-10-11）**。EF/CML/切点不进核心逻辑 |
| [09-risk-control-ui.md](09-risk-control-ui.md) | **D4a 反相证据页**（`sanity` 列）、**`band_gap` 证据列**、`Volatility reading` 卡片（D39）。`paper` 档与十项身份判定已在步 7 落地 |
| [10-implementation-gaps.md](10-implementation-gaps.md) | 落地后缺口复核（已关闭） |
| [11-draft-reasoning-counsel.md](11-draft-reasoning-counsel.md) | **D40–D44**：全部 pending 草案 Reason 加深（explain + counsel）；ManageExplainer；ATM/ITM/OTM。**D45**：Telegram Approve-page URL 回归。**已落地（2026-10-15）、已追认（2026-11-05，D42 附修正）** |
| [12-germany-equity-ifx.md](12-germany-equity-ifx.md) | **D46–D50**：Germany / Xetra 股票（`market=de`，IBIS/EUR）；IFX。无欧期权。**已落地（2026-10-16）、已追认（2026-11-05，无附修正）** |
| [13-portfolio-advisor.md](13-portfolio-advisor.md) | **D51–D57**：组合顾问。股票与空头期权的 CLOSE / TRIM 草案；IB 报价 + Yahoo 标题 + Fed / 财报。**已落地（2026-10-16）、已追认（2026-11-05，D52 换篮子、D54 删假旋钮）**；**2026-11-24 D110 取代 D52 篮子为 `SPY, QQQ, IWM, EEM, SMH, NVDA`（§3）** |
| [14-guardian-escalation.md](14-guardian-escalation.md) | **2026-11-24 D111／§31：VIX 以独立 `data_symbols` 复用 read-only IB 自动历史，新行写 `ib-daily`，legacy `ib-vix` 只读兼容；`/guard` 与 `/portfolio-analysis` 固定 UI 全英文并统一共享表格／footnote 排版。**<br><br>**D58–D83**：风险监测层与任务告知。五档分级（盈利/健康/平衡/危险/暴雷）、`/guard` 面板、定时巡检、Telegram 每 5 分钟催办直到点已解决、专用常开 Mac mini；**D66** 定 stop line 处置（不臆造、镜像顾问、价格线归 R5）；**D67–D73** 定 R7 午間 Regime Label（只读注解、降級 `unknown`、组合级注入 `agents.py`、扩 `/portfolio-analysis`、单次 12:30 ET、可重放 `evidence`、缺失原因就地标注）。**已裁定（2026-11-21 十六条全取推荐、零偏离；＋ 2026-11-22 第九轮 D74–D79 六条，五取推荐、一条明确偏离 D75、零跳过 ；＋ 2026-11-22 第十轮 D80–D83 四条，三取推荐、一条明确偏离 D83、零跳过；＋ 第十一轮 D84–D94 十一条，十取推荐、一条明确偏离 D88、零跳过 ⇒ D1–D101 / 102 个节点零待决）；R1 conformance core 已交付并经 D66 修订（同日）；R2 已交付并验证（§11 契约／§12 交付记录）；R3 已交付并验证（2026-11-22，§14 契约／§15 交付记录）；R4 已交付并验证（2026-11-22，§17 契约／§18 交付记录）；R5 已交付并验证（§19 契约／§21 交付记录）；R6 已交付并验证（2026-11-24，§22 契约／§23 交付记录）、✅ 已裁定 D95–D101；R7 已裁定（§13），落地前契约 ✅ 第十三轮已裁定 D102–D108（§24）；**§16 R7 VIX 预警视角补充企划 ✅ 已裁定（D74–D79，`C-20261122-3`），四个只读维度登记进 §13.9、§1／§6 边界零修订、零代码零迁移**；**§17 R4 实现契约 ✅ 已裁定（D80–D83）、零迁移、`055` 不被占用；§18 交付记录 ✅ 已回填**；**§19 R5 实现契约 ✅ 已裁定（D84–D90）、§20 架构拆分 ✅ 已裁定（D91–D94）、§21 R5 交付记录 ✅ 已回填；零迁移、§1／§6 边界零修订、`055` 不动**；**§22 R6 落地前契约 ✅ 第十二轮已裁定 D95–D101（2026-11-23，`C-20261123-1`／`-2`）；§6 首次显式窄修订（D100）**；**§26 第十四轮 D109 ✅ 已裁定（2026-11-24，`C-20261124-5`）：退役全部 10Y 逻辑、显式修订 §13.4／§13.5／§13.9／§25；零迁移、§1／§6 零修订**；**§27 /settings 三列布局调整 ✅ 已交付并验证（2026-11-24，`C-20261124-6`）：Trigger lines 左列／VIX data 中列、两卡 POST form 不嵌套、零新裁定、零迁移、§1／§6 零修订**；**§28 VIX data 卡片文案一致性 ✅ 已交付并验证（2026-11-24，`C-20261124-7`）：零 CJK、派生值右下独立块、否决表格加列、零新裁定、零迁移、§1／§6 零修订**；**§29 Trigger lines 控件布局 ✅ 已交付并验证（2026-11-24，`C-20261124-8`）：图标删除、三输入单行、按钮间距、零新裁定、零迁移、§1／§6 零修订** |

| [15-athena-v2-iris.md](15-athena-v2-iris.md) | **V2-P1 已交付并验证（§18，`C-20261125-1`）；V2-Q Round A 已裁定 8 条（§19，`C-20261125-2`）；V2-P2／P3 落地前契约 §20 已批准（§21，`C-20261125-4`，§20.8 五条逐项裁定 5／5，其中 `published_day` 由 America/New_York 显式窄修订为 UTC 日界）；获批 ≠ 授权实现，P2／P3 仍须各自独立实现批次；**V2-Q1–Q15 共 15 条已全部裁定完毕（§22 Round B，`C-20261125-5`，Q14 `eval-v1` 先验冻结）；操作者指令按固定顺序实施 P2 → P3 → P4 → P5 → P6 → P7，P5 数据不足则 no-go 且不自动进入 P6；**V2-P2 已独立实现并交付（§23，`C-20261125-6`）：`056_strategy_events.sql` 窄表、post-commit 幂等 emit、独立 `/api/iris/events` SSE、cursor replay→live、60s reconciler、真值动画；全量 879/879、27/27 mutation traps、真实 PG apply + rollback、wheel 52 迁移；**V2-P3 第一批（§6.3 N1 additive + N2 dual-write）已独立交付（§24，`C-20261125-7`）：`057` 建新闻三表、UTC 日界 identity v1、解析入口 tz→UTC 校验、三处 writer + DSH + dismiss 双写、一对多 dismiss 拒绝、三表入 `backup.py TABLES`，全量 919/919；**V2-P3 第二批（N1 backfill + §6.3 六项对账）已独立交付（§25，`C-20261125-8`）：`news_backfill.py` 幂等回填 2,529 legacy rows → 1,873 articles / 2,529 associations / 2,529 map，`news_reconcile.py` 六项全 PASS、unexplained=0、`blocks_n3=False`（NVDA `news_score` 差异机械归因为 tie 顺序、16 组 collision 抽样审查为转载/追踪尾巴），全量 959/959、40/40 mutation traps、wheel 含两新模块；N3 canonical read cutover（21 处 reader + 持久回填）与 N4 legacy retirement 仍是独立批次，P4–P7 待续**。** **状态推进：V2-P3 第三批（N3 canonical read model）已独立交付（§27，`C-20261125-9`）：`news_read.py` 以 `WITH news_events AS (...)` CTE 把 `057` 三表投影为 legacy 九列，17 处 reader 全部包装且 SQL 主体逐字节不变，R1 保留 ET 日界、R2 只对 canonical `news_score` 加 tie-break；**DARK LAUNCH `SOURCE = LEGACY`**（§26.2 持久回填与运行期 N2 收敛未满足、live canonical 仍 `0/0/0`，直接切会让 reader 读到空表），零行为变化、零持久写入；真实 PG **17/17 逐处 parity `diffs=0`**、六项 `unexplained=0 / blocks_n3=False`、全量 1006/1006、19/19 mutation traps、wheel 含 `news_read.py` 且 53 迁移；**N3 真正激活（持久 backfill ＋ `SOURCE = CANONICAL` ＋ 运行期收敛确认）须操作者单独 go/no-go**；N4 另需裁定；P4–P7 待续**。** **状态推进：V2-P4 已独立实现并交付（§28 契约 R1–R7，`C-20261125-10`；§29 交付，`C-20261125-11`）：四个 pure 模块（确定性 NYSE/ET 会话日历、六类缺口 gap audit、ISO 周聚合、Strategy 3 shadow 子集）＋ Iris 只读接线，实现中修掉两个真实缺陷（SMA 占位 0 毒化 hill 计数、`weekly_bar_count` look-ahead）；全量 1056/1056、27/27 mutation traps、真实 PG 只读 dry-run、零迁移（仍 53）、零持久写入、零 drafts（`instrument_availability=deferred_p5`）；live `market_bars` 为空 ⇒ 诚实空态 gap/strategy3 `unknown`；**P5 = `eval-v1` 执行，真实历史数据可用性是硬门禁，不足则 `insufficient_evidence / no-go / 继续 shadow`**；P5–P7 待续**。** **状态推进：V2-P5 已执行并裁定（§30，`C-20261125-12`）：live 库零真实历史数据（`market_bars=0`、无 EARNINGS marks、无期权/IV 源）⇒ §22.4 最低证据量五项全不达标（52W 覆盖率 0%）⇒ **`insufficient_evidence / no-go / 继续 shadow`**（§22.5 预言的默认路径）；`eval-v1` 阈值零回改、holdout 未被构造；**P6 不自动启动**（仅 P5=go 进入）；P7 不受阻塞、待续**。** **状态推进：V2-P7 落地前契约已冻结（§31，`C-20261125-13`，W1–W7 死代码清理与文档收口口径）；P6 不启动（仅 P5=go 进入）**。** **状态推进：V2-P7 落地前契约已冻结（§31，`C-20261125-13`）并独立交付（§32，`C-20261125-14`）：6 个死函数 + 1 冗余调用共 150 行删除（含旧 Advisor 行动表残件与不可达别名包装），XSS 转义覆盖改写到 live `_draft_card`（覆盖增加），实现期纠正一处契约口径（`.advisor-reason` CSS 为 live 代码，保留）；全量 1055/1055、零迁移（仍 53）、零 news SQL 变更、退出条件四项 ✅；**固定顺序 `Q7–Q12/Q14 → P2 → P3 → P4 → P5 → (P6 跳过) → P7` 全部走完**；仍 open：N3 激活 go/no-go（操作者裁定）、N4、§30.5 五项数据批次。**状态推进（2026-11-26）：N3 已激活（§33，`C-20261126-1`）**——操作者 go 后持久回填（2,529 → 1,873 / 2,529 / 2,529，幂等）、六项门禁 `blocks_n3=False / unexplained=0`、17 站 parity `diffs=0`（两处 tie 选择非确定性经确定性 tie-break 证伪为数据分歧）、`SOURCE = CANONICAL` 单行切换、全量 1055/1055、`news_events` 零写入、备份留存；切回 = 单行 `SOURCE = LEGACY`；engine 重启后复跑六项门禁为登记确认动作（§33.6）；仍 open：N4、§30.5 五项数据批次。Athena v2 / Iris 现状证据与目标架构：日线 52 周口径、跨 symbol 新闻重复实测、NFR Wheel Opening / Portfolio Advisor Management / SMA Hill Retest 三类策略职责、真实事件驱动图、统一 drafts / approvals / orders、Strategy 3 shadow 契约与 `/orchestration` Trade 右列修正。册内 `V2-*` 不是全局 D 号，不预占迁移号。§17 只授权静态 Iris + Orchestration 独立双列的 P1 实现批次 |
| [16-athena-sma.md](16-athena-sma.md) | **已批准（2026-11-28，`C-20261128-1` 提案 + `C-20261128-2` 批准记录 §14）：D1–D8 全取推荐默认值 + 修正案 A1（库冷启动以扩充适合标的池为先，不降 50-Case 门槛）；授权 S0 简化先行，各阶段仍独立契约/实现/回滚；**§15 操作者分层宇宙（`C-20261128-3`）：Tier 1+2+3 ~70 只启动扫描、Tier 4 watch-only 至 100 完结 Case、Tier 5 可选 0.5×；§2.4 流动性改 $40M ADV、borrow<3%、earnings 5 日门**；**§16 S0 移除契约（`C-20261128-4`）＋ §17 S0a 交付（`C-20261128-5`）：Strategy 3 shadow 全移除，P4 plumbing 三模块保留，全量 1026/1026（−29）**；**§16.5 S0b 裁定 + §18 S0b 交付（`C-20261128-6`）：DSH / 新闻策略分析 / AI 新闻耦合移除，`dsh.py` 删除、`ai_client.py` 桥接、`ingest_url` 转确定性 CRUD，新闻页与 canonical read model 不变，全量 1030/1030（+4）**；**§16.6 S0c 裁定 + §19 S0c 交付（`C-20261128-7`）：wheel / options 策略引擎 14 模块全删、cycle 重写为 5 步 data/monitor、7 条策略路由裁撤、canonical news reader census 17→12、新增 17 个零策略门禁与 15 页 route smoke，全量 967/967（−63）**；**§16.7 S0d 裁定 + §20 S0d 交付（`C-20261128-8`）：read-time payload migration（`extra=ignore` + `_migrate_legacy_payload`），删 `StrategySettings` / `PredictionSettings` / `AdvisorSettings` / `TacticFlags` 与 4 个声明字段，`symbol_markets` / `guidance_symbols` 迁移，`RiskLimits` 与 `athena_risk` 不动，`NewsSettings` 5 旋钮退役，settings/risk/universe/Iris UI 裁剪，option-chain caching 移除，simulation replay 全套保留转 S0e debt，新增 42 个 payload 门禁，全量 1010/1010（+43），无迁移**；**§16.8 S0e 裁定 + §21 S0e 交付（`C-20261128-9`）：修好 §16.2 自身「Iris 无策略节点」门禁违例——删 5 个策略时代 Iris 节点与 11 条边（保留 15 节点/9 边），SSE/event 传输与 `GRAPH_VERSION` 逐字不动；8 张零写入 orphan 表 + 7 项代码债登记（零删表、零新迁移、`backup.TABLES` 不变），`news_read.py` 陈旧 17-reader 文案改为诚实 12-site；新增 22 个零策略验收门禁，全量 1032/1032（+22）；S1–S6 均未自动启动**；下一步 S1（**§22 已合并数据层契约 + §21.1 逐项债务处置，`C-20261129-1`，待操作者批准后实现；零代码零迁移零删表**）：Athena 单策略化简化方案——只保留周线 SMA20/SMA50 山丘回踩策略（`sma-weekly-v1` 契约草案：IDLE/WATCH/SETUP/TRIGGERED/IN_TRADE + RE_TEST/GRIND 子阶段 + SUCCESS/EXTENDED，无失败终态）；Case 库（IBKR 周线 2 年 + 日线 1 年）、**帧级逐日对齐相似匹配**（case-day N vs 库内前 N 帧、ATR/百分比归一化、ghost 未来帧虚线渲染）、预测扇形与 MAE 推导止损、风险敞口按本策略重切、三账户独立开关（默认仅账户 3）、AI 仅限 SMA20 入场口头建议；阶段序 S0 简化（先删非相关策略至零策略基座）→ S1 数据层 → S2 Case 引擎 → S3 每日 LiveScanner → S4 相似+预测+对比画布 → S5 风险+TradeRequest+审批 → S6 AI/周报；D1–D8 决策点待拍板；获批前零实现、零迁移、零删除；15 册 Strategy 3 frozen 子集与 `eval-v1` 在本册获批时被取代（历史 verbatim 保留）。 |

> **15 册边界**：该册是独立 v2 企划，不改写本册 §9「不引入新策略产品」等现行约束；在用户逐项裁定前，Athena 仍按单一 NFR opening strategy + Advisor management 的现行边界运行。15 册只登记计划，不新增全局决策节点，D1–D111 / 112 节点计数不变。

---

## 12. 迁移号登记（避免跨册冲突）

当前库内最后一个迁移是 `026_audit_simulated.sql`。本套计划预定的号段（**全部为加表/加列，`027` 除外**）：

| 号 | 内容 | 归属步 | 可逆 |
| --- | --- | --- | --- |
| `027` | `DELETE` `seed` 与 `pool-sync`；`symbol_facts.history_short` | 1 | **否**（删的是假数据；加列可留） |
| `028` | `iv_marks` 加 `method`；加 `moneyness_pct`（可空） | 4 | 是（加列） |
| `029` | `symbol_phases` 加 `indicators jsonb` | 4 | 是（加列） |
| `030` | `option_choices` 加 `bid / open_interest / volume / iv` | 5 | 是（可空加列） |
| `031` | 原稿预留：新建 `tickets` | 6 | **未使用。** 实际是 `038` |
| `032` | 原稿预留：`symbol_phases` 加 `state / leg_counts` | 6 | **未使用。** 实际是 `039` |
| `038` | 新建 `tickets`；`drafts` 加 `ticket_id / leg_index` | 6 | 是（加表/加列） |
| `039` | `symbol_phases` 加 `state / leg_counts` | 6 | 是（加列） |
| `040` | 已存设置的 `risk.min_iv_rank_new_short` 改名为 `min_rv_pctl_new_short` | 7 | 是（改键名，不改数值） |
| `033` | `decision_trails.outcome` 加 CHECK（含第五态 `observed`） | 3 / 7 | 是（可 drop 约束） |
| `034` | **可选**：`portfolio_marks` 每日组合快照（按桶分解） | 8 | 是（可空加表） |
| `035` | 新建 `chain_marks`（**时序** ATM 链 mid 快照：`symbol, ts, expiry, dte, k_call, k_put, moneyness_pct, mid_call, mid_put`） | **4b①** | 是（加表） |
| `036` | 新建 `rv_marks`（每日 `RV20`，`method` 默认 `close_log_252`，不回填） | **4** | 是（加表） |

> **`035` 的执行顺序已变更**：它原先挂在关键路径末端的步 4b，现随 D4b 裁定**提前到步 1 之后**执行 —— 唯一受日历约束的是这张表的**首行写入日期**，越早写越早攒够 20 个样本。注意它与 `029`（`symbol_phases.indicators`）之间**无依赖**：采集段只写 `chain_marks`，不读也不写 `indicators`。

> 开发时若发现号段被占用，**顺延**并在此表登记，不要插号。

> **`035` 与 `030` 的分工（防止将来合并错）**：`option_choices`（`030` 加列后）是**当前候选阶梯**——键为 `(symbol, expiry, right, strike)`，**没有时间维度**，用途是"给 agent 看的可选项"；`chain_marks` 是**观测时序**——每次 cycle 追加一行 ATM 快照，用途是"给 rank 提供 20 个同口径样本"。**两者不可互相替代**：`option_choices` 无历史 ⇒ 无法算 rank；这正是 `option_plans` 分子冻结的同一个病（[04](04-indicator-tags.md) §3.1.4）。

> **2026-11-21 核对**：本表开头「当前库内最后一个迁移是 `026`」为旧稿残留 —— 实际已 apply 到 `053_guardian_alerts.sql`（`C-20261121-5`）。`027`–`053` 的逐号补登记留作独立整理，本批次不做。
>
> **2026-11-22 号段修正（[14](14-guardian-escalation.md) §14.2）**：`054` 已归 **`054_guardian_runs.sql`**（R3，已落地、已 apply）。按「号段被占用则顺延、不插号」的既有纪律，**R7 的 `regime_labels` 顺延到 `055`**，仍为预留、未落地、未 apply。原注记「R7 自 `054` 起」作废；此修正只改号段登记，D67–D73 七条裁定与 §1／§6 边界均不变。
>
> **2026-11-22 §16 企划／裁定说明**：14 册 §16 的 VIX 预警视角为**纯企划 ＋ 第九轮裁定、零代码、不新增迁移**；`055` 仍为 R7 `regime_labels` 的预留号段，不因本企划顺延或占用。**第九轮 Q2（D75）确已明确表达「新增行情源／用 IBKR 建」的意图，但由 Q2 拆出的 Q6 → D79 裁定排到独立「R7 数据源」裁定轮** ⇒ 本批次 §6 零修订、`055` 未被占用。下一轮显式修订 §6 后，才单独登记 CBOE VIX 期限结构／真 IV 时序／10Y 收益率所需的 feed、entitlement 与迁移号（仍不得占用 `055`）。
>
> **2026-11-22 R4 契约说明（第十轮裁定后回填）**：14 册 §17 已 **✅ 裁定 D80–D83**，四条全落在既有接缝内 ⇒ **零新迁移**：心跳复用 `050 cycle_progress.updated_at`（只 touch `updated_at`、不改 `payload`）、dead-man 消费 `054 guardian_runs.status/detail`、**D83 唯一性复用 `053 guardian_alerts` ＋ `guardian_alerts_live` 部分唯一索引**（原「nag 去重状态放内存」按 D83 改写，不再建内存去重表）⇒ **不占用 `055`，R7 `regime_labels` 号段不变**。见 `C-20261122-4`（契约）／`C-20261122-5`（裁定）；**R4 已交付并验证，见 §18 / `C-20261122-6`**。
>
> **2026-11-22 R5 启动说明（裁定前回填）**：14 册 **§19 落地前契约 ⚠️ 待裁定（Q1–Q7、未编号）**。零代码、零迁移：预设配置落点为 `SettingsPayload` 的声明字段（复用 `001_settings_versions.payload jsonb`）、告警写入 `053 guardian_alerts` 的 `source='trigger'`（§11.4 已预留）、求值挂 R4 固定 300s nag daemon ⇒ **`055` 仍归 R7 `regime_labels`、`056` 也不建**。**VIX 无生产者（§13.3／§16.2 实测）与 D79「R7 数据源」独立裁定轮未开工，R5 不得越过它建 feed**；`VIX > 38` 例子的口径校正待 Q1 裁定后以注记追加、不改 §4 历史原文。见 `C-20261122-7`。
>
> **2026-11-22 R5 裁定说明（第十一轮裁定后回填）**：14 册 §19 已 **✅ 裁定 D84–D90**，架构拆分四问为 **D91–D94**（§20）。六条取推荐、一条手写偏离（D88，意图拆到未来轮、实现回到推荐）、零跳过；累计 **D1–D94 / 95 个节点零待决**。**零代码、零迁移**：配置复用 `001_settings_versions.payload jsonb` 的声明字段、告警写 `053 guardian_alerts` 的 `source='trigger'`、求值挂 R4 固定 300s nag daemon ⇒ **`055` 仍归 R7 `regime_labels`、`056` 也不建**。**§1／§6 零修订**：`VIX > 38` 按 D84 记已知留白并已以口径校正注记追加（不改 §4 原文）；processor 机制与 VIX ticker 按 D91 归「R7 数据源」独立裁定轮，该轮须先显式修订 §6，D92–D94 为其预裁定输入、不是 R5 实现指令。见 `C-20261122-8`。
>
> **2026-11-22 R5 交付说明（实现后回填）**：14 册 **§21 交付记录 ✅ 已回填**，R5 按已裁定 D84–D90 落地并验证（`C-20261122-10`）。**实测零迁移**：`apply_migrations()` 仍只应用 50 个（`001..054`），`055` 归 R7 `regime_labels`、`056` 不建；配置复用 `001 settings_versions.payload jsonb` 的声明字段、告警写 `053 guardian_alerts` 的 `source='trigger'`、求值挂 R4 固定 300s nag daemon。§6 D66 行后已补 D85 口径校正注记、**不改 D66 原文**，§1／§6 两条边界仍保持原文。VIX 无生产者（D84）与 processor／VIX ticker 拆分（D91）均维持已知留白；「R7 数据源」独立裁定轮仍未开工。

> **2026-11-23 R6 号段说明（第十二轮裁定后回填）**：D96 取 (a) 独立出站打卡、D99 取 (a) `deploy/macos/` stdlib-only、D97 去重状态放 `var/` ⇒ **零迁移**：`apply_migrations()` 仍只应用 50 个（`001..054`），`055` 仍冻结给 R7 `regime_labels`、不建 `056`，`force-include` 不动。R4 的 `050 cycle_progress.updated_at` 保持为进程内心跳、不被 R6 改写。见 `C-20261123-2`。
>
> **2026-11-24 R6 交付号段复核**：实测 `deploy/macos/` 零迁移 —— `apply_migrations()` 仍 50 个（`001..054`）、`055` 仍冻结给 R7 `regime_labels`、不建 `056`；去重状态落 `var/athena-watchdog-state.json`（`.gitignore` 已忽略 `var/`）；`uv.lock` 零变动、零新 workspace 包、零运行时核心改动。见 `C-20261124-1`。
>
> **2026-11-24 R7 契约复核说明**：R7 是本计划**第一个真正占用 `055`** 的批次（`regime_labels`，§13.5／§14.2）。本轮仅合并落地前契约、**`055` 仍未落地、迁移仍 50 个**；实现时须新增 `055_regime_labels.sql`、登记 `force-include`，并同步更新 `test_guardian_r3/r4/r5/r6` **四处**「`055` 不存在」断言（原写三处漏了 r3，实现时订正）。见 `C-20261124-2`。
>
> **2026-11-24 R7 裁定说明（第十三轮后回填）**：§24 已 **✅ 裁定 D102–D108**，七条全取推荐（Q1 附操作者追加 Settings 手动 `Sync VIX Data`）、零偏离、零跳过 ⇒ **D1–D108 / 109 个节点零待决**（51 条：48 取推荐、3 偏离）。**§6 第二次真实边界修订（D108）**：追加一条 R7 窄分句 —— 允许**手动、按需**同步 VIX／VIX9D／VIX3M／VIX1Y 到 `market_bars` 的 `'ib-vix'`；无自动 feed、无流式订阅、隧道不变；原文与 D100 分句不动。**§13.4 显式修订（D105）**：量能轴从必需轴移除并记永久缺口。**`055` 首次落地为 `regime_labels`**；VIX 落既有 `market_bars`、零 schema 变更。裁定轮零代码；实现与交付记录另起 14 册 §25。
>
> **2026-11-24 R7 交付号段复核**：R7 是本计划**首个真正占用 `055`** 的批次 —— 实测 `apply_migrations()` 由 **50 → 51**（`001..055`），`regime_labels` 已 apply；`uv build` 的 store wheel 内含 51 个迁移文件、`force-include` 逐文件登记生效。VIX 落既有 `market_bars` 的 `source='ib-vix'`（`source` 是 text，**零 schema 变更**），且 `pricing.daily_bars()` 只选 `ib-daily`／`ib-delayed` ⇒ 真实 Postgres 实测 `daily_bars("VIX") == []`，rails／RV20／52 周带对 VIX 行惰性。R3 的 `EXECUTED_RUNS=("A","B")` **一字未改**，Run C 由独立 daemon 以 `runs=("C",)` 认领。`uv.lock` 零变动、零新 workspace 包。见 `C-20261124-4`。
>
> **2026-11-23 R6 号段说明（裁定前回填，历史记录）**：14 册 §22 为**落地前契约、零代码、零迁移**。`apply_migrations()` 仍只应用 50 个（`001..054`）；**`055` 仍冻结给 R7 `regime_labels`、不建 `056`**。R6 的心跳复用既有 `050 cycle_progress.updated_at`，看门狗去重状态预期放 `var/` 本机小文件（`telegram.py:40` 先例），不新增表；若 Q5 裁定要用新表，须顺延 `056` 并逐文件登记 `force-include`。见 `C-20261123-1`。
>
> **2026-11-24 第十四轮 D109 退役说明（裁定后回填）**：14 册 **§26 已 ✅ 裁定 D109** —— 操作者问「10Y VIX 谁能提供？接不到可否删掉 unused/never reachable 的逻辑」，只读研究（§26.1）确认 FRED `DGS10` 16:15 ET 才发、`^TNX` 经 `index_history()` 只有 1-day EOD、CBOE TYVIX／VXTYN 已于 2020 退市 ⇒ **12:30 盘中 10Y 方向结构性不可得**。**手写答复选 (b)「退役全部 10Y 逻辑」，明确偏离推荐 (a)**，累计 **D1–D109 / 110 节点零待决（52 条：48 推荐、4 偏离）**。**四处显式修订**：§13.4 删三行（`ROWS` 5→2）、§13.5 词表 7→4、§13.9 维度 4→3 ＋ `n/3`、§25 关闭 10Y 相关留白。**零迁移**：`apply_migrations()` 仍 **51 个（001..055）**，`055_regime_labels.sql` 与 `force-include` 一字未改；`ib-vix`、Run C daemon、`EXECUTED_RUNS=("A","B")` 均不动。**§1／§6 零修订**：删逻辑不是加源，第三次 §6 carve-out 未发生，D100／D108 分句原文保留；「R7 数据源」轮（D79／D91–D94）仍未开工。旧 `regime_labels.inputs` 里的 `rates_10y`／`rates_divergence` 键**不回写、不删除**，只保证渲染层忽略。见 `C-20261124-5`。
>
> **2026-11-24 §27 /settings 布局说明（操作者指令，零裁定）**：14 册 §27 合并 `/settings` 三列布局实现口径 —— 主表单三列一字不改，`</form>` 之后新增第二个对齐三列带 `.settings-cols.settings-extras`，左列 `_trigger_lines_card()`、中列 `_vix_card()`、右列空占位；两卡各自独立 POST form 继续位于主表单之外（防嵌套 form 与 autosave `FormData` 污染）。**零新决策节点**：D1–D109 / 110 节点与 52 条裁定计数不变；**零迁移**（仍 51 个，`001..055`）、零 Settings 字段、零行情源、**§1／§6 零修订**。见 `C-20261124-6`。
>
> **2026-11-24 §28 VIX data 卡片文案说明（操作者指令，零裁定）**：`/settings` 的 `VIX data` 卡原有一行中文 `VIX 水位 · 斜率 · 期限`，与全卡／全页英文文案不一致，且 `水位` 误标使三个卡级派生结论看似重复表格 `Latest close`。14 册 §28 定口径：**删除中文行**，三值改英文 `State`／`Slope`／`Term` 并移入卡片右下 `.vix-derived` 独立块；**否决「表格加一列」**（卡级结论做成列会在 4 行重复 4 次）。表格仍 `Series | Latest close` 两列四行，POST form 与 `sync_vix` dispatch 不动。**零新决策节点**（D1–D109 / 110 节点、52 条裁定不变）、**零迁移**（仍 51）、零 Settings 字段、**§1／§6 零修订**。见 `C-20261124-7`。
>
> **2026-11-24 §30 Guidance 篮子修正（第十五轮 D110，取推荐案 A）**：操作者问现行 `QQQ, NVDA, SOXX, AVGO, GLD` 能否换更好的组合指引篮子，只读复核确认 ① `dir_conf = P(r>0)` 是单标的上涨概率，`GLD`／`TLT` 等避险标的上涨会被算术平均误读为 `strong`（**符号反转**）；② `forecast_marks` 只按 `settings.watchlist` 生产，篮子成员不在 watchlist 就永远无 mark；③ `SOXX` 不在 `UNIVERSE_SEED`。**裁定 D110 取代 D52 的 `QQQ, SPY, IWM, TLT, GLD, SOXX, NVDA`**，改 `SPY, QQQ, IWM, EEM, SMH, NVDA`（6 条独立 risk-on 轴、零对冲成分）。实现只动默认值、`UNIVERSE_SEED` 补 `IWM`／`EEM`、四处陈旧文案与活库设置；**不改 `advisor.py` 聚合、不扩活库 watchlist、不新建数据源**。**新增 1 个决策节点**（D1–D110 / 111 节点、53 条裁定）；零迁移（仍 51）、§1／§6 零修订。见 [14 册 §30](14-guardian-escalation.md) 与 `C-20261124-9`。
>
> **2026-11-24 §31 VIX data-only 历史与 English console（第十六轮 D111）**：操作者明确授权以 IBKR `IND / CBOE / USD`、`1 day / TRADES / useRTH=True` 为 VIX／VIX9D／VIX3M／VIX1Y 拉历史。裁定实现 D92 的独立 `data_symbols` 与 D93 的 `ib-daily` 落点，复用启动 backfill 与手动同步；取代 D108「无自动 feed」及 D104 对新行的 `ib-vix` 落点，legacy 数据保留并按日去重。§6 第三次显式窄 carve-out；零迁移、零 streaming、§1 零修订。备份实测 995＋84 全部可解析，活库 active `id=11` 与最新 smoke 的 37 名 universe 一致，故不 restore、不删数据、不改 tradable watchlist。两页 English-only 与 typography 为呈现修订，不另增决策节点。累计 **D1–D111 / 112 节点、54 条裁定（50 推荐、4 偏离）**。见 [14 册 §31](14-guardian-escalation.md)。
>
> **2026-11-24 §29 Trigger lines 控件布局说明（操作者指令，零裁定）**：`design/shared/console.css` 的 `.input { width:100% }` 使 `/settings` 的 `.trigger-add` 三个输入各占一行，且该 form 无任何 CSS ⇒ `Add line` 紧贴输入。14 册 §29 定口径：删除行的 `Remove` 文案按钮改用既有 `btn ghost icon-btn` ＋ 同一个 12×12 X SVG（保留 `aria-label`／`title` 与两个 hidden 字段）；`.trigger-add` 改 flex 单行（`gap:10px`／`margin-top:14px`／`flex-wrap:wrap`／`.input width:auto`）；只改 `console.py` 的 `_EXTRA_CSS`。`trigger_add`／`trigger_remove` dispatch、空态 `colspan=4`、§27／§28 卡片零改动。**零新决策节点**（D1–D109 / 110 节点、52 条裁定不变）、**零迁移**（仍 51）、零 Settings 字段、**§1／§6 零修订**。见 `C-20261124-8`。
