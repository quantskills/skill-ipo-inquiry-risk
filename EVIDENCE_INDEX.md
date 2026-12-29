# 复现证据 · 量枢院 TS2026120716E633

本地运行采用 [QuantSkills 组织的 QuantStudio v0.1.36](https://github.com/quantskills/QuantStudio/tree/51ead510d526644a2ee2d686f765a7d60b94b10b)、国内 PandaData 1.0.7 及 Python 3.12.2。工作台载入的 [v2.0.0 源码](https://github.com/quantskills/skill-ipo-inquiry-risk/tree/v2.0.0) 为 31 个文件。主分支另含社区声明、使用示例、校验工具和补充分析。实测版脚本与表单未改。

脚本通过本机官方工作台服务完成私有版本保存、会话绑定、表单渲染和原生命令执行。工作台文件接口逐件回读并比较摘要。历史批次复用官方缓存，每次实时取 11 至 13 批。此验证不包含对话模型自主操作、券商成交或平台审核。

| 历史截面 | 工作台结果 | 脱敏回执 | 回读文件数 |
|---|---|---|---:|
| 2026-12-29 全量 | [验证](examples/sample_out/report.md) | [全量](platform_evidence/quantstudio/verify/receipt.json) | 26 |
| 2026-12-29 日用 | [盘后扫描](examples/daily/report.md) | [盘后](platform_evidence/quantstudio/daily/receipt.json) | 9 |
| 2026-12-25 羲禾 | [发行热度与回避](examples/avoid/report.md) | [上市日](platform_evidence/quantstudio/avoid/receipt.json) | 10 |
| 2026-08-18 长鑫科技 | [首次均线走强](examples/signal/report.md) | [均线](platform_evidence/quantstudio/signal/receipt.json) | 10 |
| 2026-11-10 粤芯半导体 | [首次 U 形](examples/u/report.md) | [U 形](platform_evidence/quantstudio/u/receipt.json) | 10 |
| 2026-12-29 长鑫科技 | [窗口结束复盘](examples/case/report.md) | [结果](platform_evidence/quantstudio/case/receipt.json) | 10 |

[表单截图](examples/screens/form.png) · [当日案例](examples/screens/signal.png) · [手机页面](examples/screens/mobile.png) · [账户与时点](examples/screens/routes.png)。表单图是复开同一版本后的参数演示。实际执行和回读以回执为准。

## 检查哪些主张

- [首日登记](references/freeze.md)与[真实分组](examples/sample_out/groups.csv)覆盖上市后 5、20、60 个交易日、机构分歧、首日换手及风险档。热度是需求强弱，A 档没有达到有效性门槛。
- [次新研究登记](references/swing_freeze.md)给出形态、时点、交易费用与资金上限。[时间外复核](examples/sample_out/swing_groups.csv)和[账户](examples/sample_out/swing_accounts.csv)保留负结果。复用既有股票，时间外检验不等于全新盲测。
- [交叉检查](platform_evidence/validation/compare.json)核对 1,950 条首日事件、555 个分组、5,178 条后续路线与分层记录、六次截面和现金约束。多条路线可对应同一股票。[二次机会独立复核](platform_evidence/validation/recalculated_swing.json)覆盖 2,335 条时点记录，[同行热度独立复核](platform_evidence/validation/recalculated_heat.json)覆盖 146 条第十日事件。
- [数据口径](references/source_boundary.md)说明榜单、概念、行业快照与时序边界。[同票补充比较](platform_evidence/validation/industry_timing.json)由其[单独脚本](platform_evidence/recheck_timing.py)读取验证结果生成，属于事后研究。用自己的 verify 目录重跑时只需传入目录路径。
- 公开仓库只放脱敏回执、汇总表和少量结果示例。完整复现包括询价、价格和行业成员等获授权数据，须按 [README](README.md) 在自有环境重新取数。历史修订可能影响结果。请勿上传账号、缓存和原始授权数据。

## 离线检查

在包含标签的 Git 克隆中运行，第一条命令以 Python 标准库核对实测标签、六个回执与公开结果的字节摘要。第二条命令需要安装项目依赖，检查规则和边界。

```bash
python3 -B platform_evidence/check_public.py
python3 -B -m unittest discover -s tests -v
```

## 交付包

任务页用合并文件 `TS2026120716E633_新股网下询价与次新股交易避坑助手_v2.0.0.zip`，附实测源码、可离线筛选 650 只股票的交互复盘、完整结果和复现脚本。以下为该归档的 SHA-256，仓库的自动下载源码 ZIP 与该文件用途不同。

```text
b518a365ced55688b67c5afca1804e3a0309862d836f22cc638f0855a9ed45de
```

仅供研究，不构成交易建议。
