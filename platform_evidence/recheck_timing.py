"""事后问答。读取 verify 目录，检验行业已热时再等形态的结果，禁止据此反推入场阈值。"""
import csv
import json
from pathlib import Path
import statistics as st
import sys


def analyze(rows):
    entries = {
        x["symbol"]: x
        for x in rows
        if x["policy"] == "fixed10" and x["industry_hot"] == "1" and x["period"] == "test"
    }
    signals = {x["symbol"]: x for x in rows if x["policy"] == "either" and x["period"] == "test"}
    pairs = []
    for k, a in entries.items():
        b = signals.get(k)
        if b and a["net20"] and b["net20"]:
            if not a["date"] <= b["date"]:
                raise ValueError("形态早于 T+10")
            pairs.append(
                dict(
                    year=a["year"],
                    early=float(a["net20"]),
                    late=float(b["net20"]),
                    same=a["date"] == b["date"],
                )
            )

    def comparison(g):
        if not g:
            return dict(n=0)
        x = [p["early"] for p in g]
        y = [p["late"] for p in g]
        diffs = [b - a for a, b in zip(x, y)]
        return dict(
            n=len(g),
            early=st.fmean(x),
            late=st.fmean(y),
            mean_difference=st.fmean(diffs),
            median_difference=st.median(diffs),
            improved=sum(t > 0 for t in diffs),
            same_date=sum(p["same"] for p in g),
            worsened=sum(t < 0 for t in diffs),
            avoided_loss=sum(a < 0 <= b for a, b in zip(x, y)),
            lost_profit=sum(a > 0 >= b for a, b in zip(x, y)),
        )

    group = sorted(pairs, key=lambda p: p["early"], reverse=True)
    return dict(
        t10_hot=len(entries),
        t10_valid=sum(bool(x["net20"]) for x in entries.values()),
        paired=comparison(pairs),
        different_dates=comparison([p for p in pairs if not p["same"]]),
        by_listing_year={
            yr: comparison([p for p in pairs if p["year"] == yr])
            for yr in sorted(set(p["year"] for p in pairs))
        },
        sensitivity_without_top3_early_returns=comparison(group[3:]),
    )


if __name__ == "__main__":
    target = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[1] / "quantstudio/verify"
    )
    with (target / "swing_events.csv").open(encoding="utf-8-sig") as fp:
        print(json.dumps(analyze(list(csv.DictReader(fp))), ensure_ascii=False, indent=2))
