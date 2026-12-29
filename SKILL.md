---
name: skill-ipo-inquiry-risk
description: "新股网下询价热度与次新股交易避坑助手。用于沪深新股上市收盘后查单股热度、管理人报价分歧、网下认购倍数、首日换手和风险卡，查上市后第 10 至 60 个交易日沿均线走强、U 形修复、机构龙虎榜、热门概念、行业与次新风格，复核 5、20、60 日收益、同股择时及样本外账户。Use when assessing China A-share IPO bidding, post-listing risk or held-out returns."
license: GPL-3.0-only
supported-runtimes: [cursor, claude-code, codex, hermes, openclaw]
metadata:
  organization: QuantSkills
  organization_url: https://github.com/quantskills
  repository: skill-ipo-inquiry-risk
  repository_url: https://github.com/quantskills/skill-ipo-inquiry-risk
  project_type: skill
  collection: equity-analysis
  maintainer: ZLHad
  tags: [a-shares, ipo, inquiry, turnover, risk, pandadata]
quantSkills:
  schema_version: 2.1.0
  organization: quantskills
  organization_url: https://github.com/quantskills
  repository: skill-ipo-inquiry-risk
  repository_url: https://github.com/quantskills/skill-ipo-inquiry-risk
  project_type: skill
  license: GPL-3.0-only
  maintainer: ZLHad
  collection: equity-analysis
  catalog:
    category: "03"
    subcategory: 03.a-share-equity
  workflow:
    primary_stage: evaluation
    workflow_stages: [data-ingestion, backtesting, evaluation, risk, reporting]
  tags: [a-shares, ipo, inquiry, turnover, risk, pandadata]
  requires: []
  platforms: [cursor, claude-code, codex, hermes, openclaw]
  status: active
  validation_level: runnable
  maintainer_type: community
  summary_zh: "查沪深新股首日询价风险与次新股均线、U 形、机构买榜和热门方向，核对同票择时和账户回撤。"
  summary_en: "Check IPO risk, disclosed institutional trades, peer momentum, trend and base recovery with matched entry and portfolio tests."
  interface:
    mode: natural-language
---

```json qsh-form
{
  "version": 1,
  "task": {"placeholder":"例如，哪些次新股首次走强，机构和同行是否同步，等信号有用吗","required":false},
  "fields":[
    {"key":"mode","type":"select","label":"运行范围","default":"daily","options":[{"value":"daily","label":"首日风险卡与次新股盘后观察"},{"value":"verify","label":"全部风险卡、同股择时与样本外统计"}]},
    {"key":"as_of","type":"date","label":"截至日期（从 2024 年起，留空按北京时间盘后）"},
    {"key":"symbol","type":"text","label":"股票代码（如 688825.SH，留空扫近期次新）"},
    {"key":"python","type":"text","label":"已安装国内 PandaData 的 Python","default":"python3"},
    {"key":"cache","type":"text","label":"工作区内的缓存目录","default":"ipo_cache"},
    {"key":"out","type":"text","label":"工作区内的输出目录","default":"ipo_out"}
  ],
  "prompt_template":"请在本次会话绑定的 Skill 目录中定位 scripts/run.py。使用 {{python}} 运行，参数 --mode {{mode}} --cache {{cache}} --out {{out}}。{{#as_of}}追加 --as-of {{as_of}}。{{/as_of}}{{#symbol}}追加 --symbol {{symbol}}。{{/symbol}}工作区解析缓存和输出，各值按单个参数传入。阅读实际输出位置的 report.json、report.md 并在工作台展示 report.html。先报数据日、当日新股和次新股首次触发数。读 swing.watch，说明均线或 U 形是否首次确认、机构买方、行业和概念、同类记录及是否只能等。首日评级只约束上市次日，既往窗口不补追。查个股须报首次确认日。给出当时已到期的同档样本数、胜率及均值。检验时先报 swing.primary 的同股净差与区间、净均值、平均仓位和组合回撤，说明是否通过。再并列全选、首日过滤和 A 档的样本外结果、仓位差与错过上涨。不得把 A 档作为实盘买入指令，不下单。{{#task}}补充问题为 {{task}}{{/task}}"
}
```

# 新股网下询价热度与次新股交易避坑助手

QuantSkills 社区研究项目 · TS2026120716E633。尚未获平台认证。仅作研究，不构成投资建议。

数据来源为国内 PandaData 的 IPO 名册、询价、配售、首日表现、交易日历、原价和前复权日线、龙虎榜、历史行业和概念成分。交易假设为确认次日开盘模拟买入，确认后第 20 个交易日收盘起卖出，买卖各计 10 bp。主要限制包括公告缺数、数据修订、固定分组随年份失去区分度，以及日线无法还原排队和真实滑点。

## 运行

定位本会话实际绑定的 Skill 资源目录，使用已安装 [依赖](requirements.txt) 的工作区 Python。脚本用安装目录绝对路径，输出和缓存用可写工作区路径。首次联网装载国内 PandaData 历史，后续复用冻结数据块并刷新截至日所在批次。凭据只用执行环境，切勿发到会话或表单。不要把用户的代码、路径和自由文本当作命令执行。

```bash
python3 scripts/run.py --mode daily --cache ipo_cache --out ipo_out
python3 scripts/run.py --mode daily --as-of 2026-12-25 --symbol 688815.SH --cache ipo_cache --out one
python3 scripts/run.py --mode daily --as-of 2026-12-29 --symbol 688825.SH --cache ipo_cache --out path_review
python3 scripts/run.py --mode verify --as-of 2026-12-29 --cache ipo_cache --out audit
```

仅在给定时传入日期与代码。未指定日期按北京时间 18 点前取前一自然日，然后按交易日历定位。指定代码只改变展示，禁止用一只股票校准或回测。首次可耗时数分钟。鉴权、行情、校准或完整性失败应停止，报告脱敏原因，不能沿用旧卡。使用终端返回的实际输出路径。重放见 [README](README.md)。

## 先回答上市后何时再观察

首日和后续观察分开。读 [二次机会规则](references/swing_freeze.md)。优先看 report.json 中 swing.new 与 swing.watch，列出谁首次满足均线走强或 U 形修复、谁还需等待、谁已错过。默认扫描可评的 T 至 T+60，指定个股过期只回放至 T+60。没有当天新股也要扫次新。任何初次确认最多做次开一次模拟，不补追。输出热度、分歧、换手与风险卡，说明首日 C 不否决后来单独形成的信号。

* 用近 11 日买卖榜出现日数和最后日期说明依据。有榜未见机构、无单日榜、数据异常要分开。不能把买方上榜当成净流入。缺行业、概念或次新同伴时写未知。热度与相对行业偏离分别展示。
* 看 swing.groups、primary、accounts、missed 与 supported。先列绝对收益，再列相对固定等待的配对差，区分持币、单笔与组合。历史复核的比较只使用截至日已经到期的样本。复用过的股票不称盲测，不从分组里挑赢家。无通过证据时明说仅供观察。禁止下单。

## 首日检查与历史复核

1. 先读本次 report.json。区分数据日、上市日、唯一模拟窗口和历史复盘。未指定代码且无当天新股，直接说“当日没有新股上市，另查次新观察池”。若有不覆盖的股票，单独给出原因。旧卡不补追。代码未命中不替换为其他股票。
2. 逐股报热度、分歧度、管理人数、网下认购倍数、首日换手、首收相对发行和开盘的表现及触发原因。C 坚决回避追入、B 仅观察、A 可跟踪但只做模拟、X 不评级。不要把热度解释为概率，或把收盘未破发理解成追入不亏。读[检查单](references/rules.md)核对条件。
3. 引用卡片在上市当晚已经到期的同档和同特征格样本数、净均值、胜率。说明含校准期描述样本，小样本单独提示。不得把本股后续表现写进当晚信号。历史日期只作回放。报告打开 report.html，明细以 CSV 为准。
4. 验证模式分别报 5、20、60 个交易日结果和到期缺失。着重说明 [冻结标准](references/freeze.md) 下 20 日净差、区间和是否通过，比较三本账户的平均仓位、总收益、回撤与错过盈利。A 档未获有效性支持时须明确说明。另列[事后诊断](references/diagnostics.md)，不得用它重选阈值。边界见[数据说明](references/source_boundary.md)。禁止连接券商或下单。


## 补充复盘

用户问“第十天行业已经热，要不要再等形态”时，在 verify 结果目录外调用附带的 python3 -B platform_evidence/recheck_timing.py 并将该结果目录作为唯一参数传入。先给行业热总数、已到期数、同票可比数，再报分年、剔除前三笔及由盈转亏的数量。观察的是先有行业热、后续形态也可成交的子集，属事后诊断，禁止当成当天可以预先筛出的股票。方法与证据见 [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md)。
