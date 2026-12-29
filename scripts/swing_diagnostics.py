"""查看首次结果后追加。只拆解年际差异、尾部和共同卖点，不改形态及主检验。"""
import numpy as np
import pandas as pd
from portfolio import _quote


def diagnose(events, bars, dates):
    check = events[events.policy.eq("fixed10")].copy()
    slices = []
    for window in ["explore", "test"] + sorted(check.year.unique()):
        sub = check[check.period.eq(window) if window in ("explore", "test") else check.year.eq(window)]
        for flag in [1, 0, -1]:
            g = sub[sub.industry_hot.eq(flag)]
            x = g.net20.dropna().sort_values()
            slices.append(
                dict(
                    window=window,
                    hot=flag,
                    signals=len(g),
                    n=len(x),
                    wins=int(x.gt(0).sum()),
                    mean=x.mean(),
                    median=x.median(),
                    mean_without_best=x.iloc[:-1].mean(),
                    mean_without_top3=x.iloc[:-3].mean(),
                )
            )
    # 同票、同一卖点。日线受阻不事后替换可用日期。
    test = check.loc[check.period.eq("test")]
    a = events[events.policy.eq("first")].set_index("symbol")
    positions = {d: i for i, d in enumerate(dates)}
    symbols = set(test.symbol)
    px = {
        (x.symbol, x.date): x
        for x in bars[bars.symbol.isin(symbols) & bars.date.le(dates[-1])].itertuples(index=False)
    }
    rows = []
    for r in test.itertuples():
        t = positions[r.listing]
        if t + 20 >= len(dates):
            continue
        early = a.loc[r.symbol]
        op, _, err1 = _quote(px.get((r.symbol, dates[t + 11])), True)
        cp, _, err2 = _quote(px.get((r.symbol, dates[t + 20])), False)
        late = cp / op * 0.999 / 1.001 - 1 if not (err1 or err2) else np.nan
        rows.append(
            dict(
                symbol=r.symbol,
                listing=r.listing,
                due=dates[t + 20],
                first20=early.net20,
                late10=late,
                fixed10_net20=r.net20,
                same_exit_delta=late - early.net20,
                same_duration_delta=r.net20 - early.net20,
            )
        )
    pairs = pd.DataFrame(
        rows,
        columns="symbol listing due first20 late10 fixed10_net20 same_exit_delta same_duration_delta".split(),
    )
    summary = {}
    for key, col in [("same_exit", "late10"), ("same_duration", "fixed10_net20")]:
        joint = pairs[["first20", col]].dropna()
        summary[key] = dict(
            n=len(joint),
            first=joint.first20.mean(),
            wait=joint[col].mean(),
            better=int((joint[col] > joint.first20).sum()),
            delta=(joint[col] - joint.first20).mean(),
        )
    return dict(industry=slices, **summary), pairs
