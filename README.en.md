# China IPO inquiry heat and aftermarket risk

Community research project for TS2026120716E633. See [SKILL.md](SKILL.md) for the QuantStudio form, [Chinese setup](README.md), [fixed protocol](references/freeze.md) and [coverage](references/source_boundary.md). GPL-3.0-only applies to the code. Data rights are separate.

Load the directory as a private local Skill in QuantStudio and bind its version to a session. Use Python 3.12 with requirements.txt in the writable session workspace. Supply domestic PandaData authorization only through the environment or a local config file. Never put credentials in a chat or archive.

```bash
python3 -B scripts/run.py --mode daily --as-of 2026-12-25 --symbol 688815.SH --cache ipo_cache --out card
python3 -B scripts/run.py --mode verify --as-of 2026-12-29 --cache ipo_cache --out verify
python3 -B scripts/run.py --replay verify/meta.json --cache ipo_cache --out replay
```

Read report.html or report.md. A is a simulation watchlist, B is observation only, C flags a reason to avoid chasing, and X means out of scope or missing data. The price at issue is not an entry price. The primary test enters at the next open, applies 10 bp per side and exits at the twentieth subsequent exchange close. Cohorts include five and sixty sessions. Blocked exits are separated and retried in the portfolio ledger. Missing history and immature observations never count as zero returns.

The 2024–2026 historical holdout did not validate A as an attractive entry group. Only one of thirteen eligible A trades was positive at twenty sessions, short of the required sample size. Lower portfolio losses came with substantially less exposure. Neither model quality nor fills are guaranteed. Research only, no brokerage access, no investment advice or official endorsement.


## Version 2

After the tenth session, monitor the first moving-average trend or U-shaped recovery through session 60. Review disclosed institutional buy and sell appearances, five-session strength of other stocks in the same industry or concept, and the recent IPO cohort. See [protocol](references/swing_freeze.md). No daily disclosure means unknown institutional activity. Concept removals are unavailable. Late listings and new confirmations after 2026-12-29 stay separate from the fixed historical comparison.

In the reused 2025–2026 listing sample, the earlier pattern had 53 positive trades out of 137, a mean net return of −0.26% and a paired difference of −0.88 percentage points versus waiting ten sessions. Industry strength at session ten is an observation tag only. Results vary substantially by year. See watch.csv and report.html, or select verify to inspect swing_events.csv and the separate portfolio ledgers.

See [verified outputs](EVIDENCE_INDEX.md) and [the tested source tag](https://github.com/quantskills/skill-ipo-inquiry-risk/tree/v2.0.0). The supplementary within-industry comparison is a retrospective diagnostic, separate from the tested entry rules.
