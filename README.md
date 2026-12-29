# 新股网下询价热度与次新股交易避坑助手

[English](README.en.md) · [调用入口](SKILL.md) · [次新筛选清单](references/rules.md) · [首日方法](references/freeze.md) · [二次机会](references/swing_freeze.md) · [字段与风险](references/source_boundary.md)

QuantSkills 社区任务 TS2026120716E633，版本 2.0.0，社区项目。仓库名 skill-ipo-inquiry-risk，维护者 ZLHad。无需券商连接。不提供实盘交易或收益保证。


**新股开盘已经翻倍，接下来还值不值得跟踪？** 这个 Skill 每晚把首日追入风险、后续首次走强、行业与机构榜单分开列出。它会标明新触发、还需等和已过期，并保留不支持参与的历史结果。

[盘后名单](examples/daily/report.md) · [首日回避案例](examples/avoid/report.md) · [均线当晚](examples/signal/report.md) · [U 形当晚](examples/u/report.md) · [复现说明](EVIDENCE_INDEX.md) · [实测源码标签](https://github.com/quantskills/skill-ipo-inquiry-risk/tree/v2.0.0)

![同一只股票在固定等待、均线触发和首日追入时的不同结果](examples/screens/case.png)

## 晚买十天与等形态，是两个决策

2025 年起到 2026-12-29，148 只可评级新股全部高于发行价开盘，其中 130 只开盘已翻倍。把卖点都固定在上市后第 20 日，同样 143 只股票，次日开盘买入的平均净收益为 −10.21%，第 11 日开盘买入为 −0.52%，110 只改善。晚买少承担十天风险。改成各自持有 20 个交易日，同一批 143 只股票中晚买为 −0.05%。

| 确认后次开入场，持有至确认后第 20 日 | 盈利 / 有效 | 净均值 | 中位数 |
|---|---:|---:|---:|
| 固定等十天 | 56 / 144 | +0.75% | −2.32% |
| 均线走强 | 48 / 133 | −0.83% | −3.31% |
| U 形修复 | 29 / 89 | −3.19% | −6.03% |
| 两者中首先出现的信号 | 53 / 137 | −0.26% | −2.83% |
| 首次信号且同时有机构买榜、行业热 | 2 / 13 | −12.95% | −10.39% |

固定等十天那一行多出的股票是大普微，等十天后的 20 日净收益为 +115.17%。它在上市后第 20 日的卖点因停牌或状态不明而受阻，故没有进入共同卖点的比较。尽量看相同股票，并留意少数极端盈利对均值的贡献。

长鑫科技在第十天的半导体行业热，随后 20 日净收益 +14.85%，到均线确认才入场为 −5.23%。[粤芯半导体](examples/screens/u.png)则从首日 C 档走出 U 形，后来确认的 20 日净收益 +10.28%。首日风险与后续观察可以分开，不能用一张成功走势图代替全部样本。

[分组收益](examples/sample_out/swing_groups.csv) · [模拟账户及回撤](examples/sample_out/swing_accounts.csv) · [行业热按年拆分](examples/sample_out/swing_industry_by_year.csv) · [工作台报告](examples/sample_out/report.html)（下载后本地打开）

**每天收盘后看什么**　直接查当日，或输入股票代码回到指定日期。先读次新观察池，查看新触发、还需要等和旧信号。第 10 至 60 个交易日独立判断均线走强与 U 形修复，首次确认次日仅作一次模拟。展开每行可看当晚的走势、机构买卖榜、行业热度、概念和次新风格。第十天行业热单列观察。历史股票只回放，不补追。没有新股上市也有次新观察池。

**首日检查**　先看当天上市和窗口，其次看首日价格与回避原因，再看管理人报价分布和历史样本量。首收高于发行价与次日追入能否盈利是两个问题。热度高可以和风险高并存。A 只进模拟名单，B 不参与，C 回避追入，X 资料不足或范围外。

数据来源为国内 PandaData 的 IPO 名册、询价、配售、首日表现、交易日历、原价、前复权日线、龙虎榜、申万二级快照与概念纳入记录。交易假设为确认后次日开盘模拟买入，确认后第 20 个交易日收盘起卖出，买卖各计 10 bp。主要限制包括公告缺数、数据修订、固定分组随年份失去区分度，以及日线无法还原排队和真实滑点。

## 在 QuantStudio 中运行

在 [QuantSkills 组织的 QuantStudio](https://github.com/quantskills/QuantStudio) 工作台中，用本地技能创作或导入入口选择含 SKILL.md 的完整目录，保存为私有版本，在对应版本的新会话选择本技能。若用组合包，先解压，只选择源码目录。使用有网络权限的可写会话工作区。环境建议 Python 3.12。

在工作区创建环境，将 SKILL 指向已核实的安装目录。国内 SDK 有本地授权缓存，环境本身应处于工作区可写范围。仅使用已获授权的账号，在执行环境设置 PANDA_USERNAME 与 PANDA_PASSWORD，或让 PANDA_CREDENTIAL_FILE 指向含 DEFAULT_USERNAME、DEFAULT_PASSWORD 的本地配置，默认查找 ~/.pandadata/pandadata.env。不要上传配置、不要将凭据填入参数表单，也不要在聊天里粘贴。

```bash
SKILL="/path/to/skill-ipo-inquiry-risk"
python3.12 -m venv .python
.python/bin/python -m pip install -r "$SKILL/requirements.txt"
.python/bin/python -B "$SKILL/scripts/run.py" --mode daily --cache ipo_cache --out today
.python/bin/python -B "$SKILL/scripts/run.py" --mode daily --as-of 2026-12-25 --symbol 688815.SH --cache ipo_cache --out avoid
.python/bin/python -B "$SKILL/scripts/run.py" --mode daily --as-of 2024-01-10 --symbol 603325.SH --cache ipo_cache --out track
.python/bin/python -B "$SKILL/scripts/run.py" --mode verify --as-of 2026-12-29 --cache ipo_cache --out verify
```

表单选择盘后或验证，填写上面工作区的解释器绝对路径，可指定交易日期和证券代码。也可在绑定会话询问“回到 2026 年 12 月 25 日收盘，688815.SH 为什么不能只看网下倍数？”或“截至 2026 年 12 月 29 日，全选和只跟踪 A，交易了多少笔，少亏来自哪里？” 脚本不调语言模型。首次需读取多年期明细，自动分批，重复运行刷新尾部。日期最早 2024 年第一个交易日。默认北京时间 18 点前使用前一自然日及以前最近交易日。当天无新股时明确提示，列最近沪深样本供复盘。指定代码只筛选展示。

## 输出与复算

可以询问“回到 2026 年 8 月 18 日收盘，688825.SH 为什么触发？当时行业和榜单如何？”再把日期改到 12 月 29 日，对比买点和后续收益。

输出目录非空时自动另建同级目录，用终端打印的 out 定位。先看 report.html。无脚本的工作台预览可读折叠卡、矩阵和净值图。小屏较宽的表格可横向滑动。

|文件|用途|
|---|---|
|report.md、report.json、rules.md|会话摘要、结构化结果与可执行检查单。模型阈值见 model，卡片见 cards。|
|cards.csv|日用为本次查询范围，验证为名册全体。bid_date 与 stat_date 分别是公告日，window 是首日规则的唯一模拟入场日。prior 与 joint 为截至当晚到期的同档与同分歧换手格历史。|
|events.csv、groups.csv|每票每期限状态与分组。period 为 calibration、holdout、overall、later 或分年。overall 只含校准与留出，按上市年归属。axis 为 dispersion、turnover、joint、rating、first_gain 等。joint 顺序为分歧再换手。低、中、高分别为 low、mid、high。|
|收益和风险列|mark 为首收起算观察收益，net 为次开起算净收益，win 为正收益比例或单票标记，n 是可交易分母。break_rate 为到期破发，ever_break 为期间曾收盘破发，drift 为阴跌。mark_n、break_n、path_n、drift_n 分别对应各自分母。小数 0.1 表示 10%。空值不计入胜负。|
|decisions.csv、ledger.csv、orders.csv|机会筛选、逐日资金与逐笔成交。all 全选、price 只看首日、rule 只做 A。only_C_removed 仅作事件诊断。现金与持仓按初始净值 1 归一。|
|annual.csv、peers.csv、delayed.csv|分布变化、同月同板块配对与受阻退出，均为[首次看到结果后的补充诊断](references/diagnostics.md)。|
|watch.csv、swing_rules.md|每只观察股的状态和二次机会规则。age 从 0 计，过期股的 date 为最后观察截面。ten_ 为 T+10 当时值，ten_new 只标当天行业热研究候选。|
|swing_groups.csv、swing_case.csv|前者含路线、时点、分组和年份，explore 为 2022–2024，test 为 2025 年起至封存日。单股日用查询另存该股各基础时点。|
|swing_events.csv、swing_pairs.csv|验证模式下各路线逐票触发明细和同票反事实比较。date 是确认日，entry_open 为次开原价。due、net、stress、worst 按 5/20 标记到期日、净收益、加费收益、期间最差收盘相对买价涨跌。路径不全时 worst 留空。peer20 是同上市年同日龄其他有效样本收益。|
|swing_ledger.csv、swing_orders.csv、swing_accounts.csv|次新模拟账户。first、fixed5/10/20 为固定日龄，ma、u、either 为两形态及先到。institution、industry、concept、style、union、both 均在先到日过滤。cash 持币，early_heat 为事后诊断。|
|swing_missed.csv、swing_common_exit.csv、swing_industry_by_year.csv、swing_early_heat.csv|满窗未触发、共同卖点、行业热按上市年分解和 T+10 行业热事件。后三项在首次结果后追加。封存日以后的新确认另列 swing_forward.csv，不能当成开户实绩。|
|meta.json|本次 11 个国内接口的请求摘要、版本、批次、实时读取或缓存来源、数据指纹和结果哈希。|

保留自己的缓存可逐文件核对。下列回放读取原 meta.json 中的日期、模式、证券和输入指纹，不读取账号，不联网，不会覆盖原件。缺少其中任何所需的文件会失败。不同运行环境重算请比对版本、样本数和数值，供应商历史修订可能改变结果。

```bash
.python/bin/python -B "$SKILL/scripts/run.py" --replay verify/meta.json --cache ipo_cache --out replay
.python/bin/python -B -m unittest discover -s "$SKILL/tests" -v
```

`--offline` 使用本机对应请求的最新缓存，`--refresh` 显式重新取全量，不能同 `--replay` 混用。鉴权失败、输入异常、未来日期、额度不足时排查后再跑，不能把旧输出改名为当日信号。

## 新增研究的判断

2025 年起至 2026 年 12 月 29 日共 148 只。均线与 U 形取较早者，137 笔到期可交易，53 胜，净均值 −0.26%，同票比 T+10 固定等待差 0.88 个百分点，区间跨零。模拟组合收益 −17.25%，最大回撤 −53.89%。同期限均线走强 133 笔均值 −0.83%，U 形修复 89 笔 −3.19%。形态首次出现且近 11 日见机构买榜的 33 笔 8 胜，均值 −8.15%。该组和未见机构买榜的样本在波动等方面可能不同，不能据此认定机构导致下跌。

第十天行业热组 20 笔平均 +15.35%，上市年 2025 为 9 笔 −2.49%，2026 为 11 笔 +29.94%。中位数 +1.16%，去掉三笔最大收益后 +1.64%。更适合留作观察。首日对照、等十天、继续等两条形态需分开比较。方法与数据限制见[行业、榜单和题材说明](references/source_boundary.md)。完整账户和辅助诊断见报告，不能把观察条件当成实盘信号。

## 首次历史检验

2022–2023 年校准 436 只。2024-01-01 至 2026-12-29 留出 214 只，20 日到期可交易的 209 笔中有 37 笔盈利，均值 −12.12%。首日收盘翻倍组 170 笔中 30 笔盈利，均值 −12.78%。A 档 13 笔只有 1 笔盈利，均值 −24.25%，没有达到预先规定的 30 笔和 12 个月。C 档 73 笔均值 −9.12%，没有呈现预期的风险顺序。A 档只宜复核，不能解释成有效的实盘买点。

按资金约束回测，三本账户均亏损。A 档平均股票仓位仅 2.91%，全选为 49.16%。控制平均仓位后的事后参照也要一起看。校准期与留出期行情及报价制度可能不同，留出只是历史时间划分，实际成交能力和未来效果均未验证。完整统计以同批次报告为准。研究用途，不构成投资建议。

## 行业先热后，是否还要等形态

生成 verify 目录后，可在仓库根目录运行补充程序。仅用 Python 标准库，读取已经生成的 swing_events.csv，不联网。此项在看到历史结果后追加，不影响实测版触发逻辑。

```bash
python3 -B platform_evidence/recheck_timing.py verify
```

T+10 行业已热的 21 只里，20 只已到期，19 只两种方法都有结果。等形态后 7 只改善、11 只变差、1 只买入日相同。两组 20 日均值从 +16.51% 降为 +2.91%，剔除最早介入收益最高的 3 笔后均值差仅 −1.52 个百分点。2025 年与 2026 年方向相反。只有事后才知道谁会同时满足条件，不可把这 19 只当作当晚的初选名单。[配对与敏感性](platform_evidence/validation/industry_timing.json)

## 许可证与归属

GPL-3.0-only，见 [LICENSE](LICENSE)。连接与日志脱敏沿用同作者 skill-microcap-stampede 的片段，改为 IPO 数据调用、按公告时间对齐及匿名化缓存。PandaData SDK 与行情数据的使用权不随源码转授。仅提交授权范围内的研究产物。本项目尚未获平台认证。
