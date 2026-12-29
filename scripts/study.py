"""事件收益和固定规则留出检验。标签绝不进入评级器。"""
from __future__ import annotations
import numpy as np
import pandas as pd
from domestic import END, require
from portfolio import _quote, simulate

HORIZONS = (5, 20, 60)
LEVELS = ("low", "mid", "high")
FEE = 0.001


def event_panel(cards, daily, calendar, *, freeze=True):
    """自然交易日历定位，而非个股行号。未满、停牌、跌停分别标注。"""
    require(calendar == sorted(set(calendar)), "日历重复或乱序")
    pos = {day: i for i, day in enumerate(calendar)}
    prices = {(r.symbol, r.date): r for r in daily.itertuples(index=False)}
    rows = []
    for r in cards[cards.rating != "X"].itertuples(index=False):
        require(r.date in pos, "上市日期不在交易日历")
        start = pos[r.date]
        # 固定留出样本标签最晚截至登记日。新的发行进入 later。
        end = END if freeze and r.period == "holdout" else calendar[-1]
        path = [prices.get((r.symbol, d)) for d in calendar[start : start + 61] if d <= end]
        d0 = path[0]
        if d0 is not None:
            require(
                abs(d0.raw_open - r.first_open) < 0.011 and abs(d0.raw_close - r.first_close) < 0.011,
                r.symbol + " 首日与不复权日线冲突",
            )
        entry, _, buy_err = _quote(path[1], True) if len(path) > 1 else (None, None, "pending")
        closes = [_quote(bar, False)[0] for bar in path[1:]]
        for h in HORIZONS:
            row = dict(
                symbol=r.symbol,
                date=r.date,
                name=r.name,
                board=r.board_type,
                period=r.period,
                rating=r.rating,
                disp_group=r.disp_group,
                turn_group=r.turn_group,
                price_rule=bool(r.price_ok and r.turn_group != "high"),
                double=bool(r.first_gain >= 1),
                horizon=h,
                entry_day=calendar[start + 1] if len(path) > 1 else "",
                due="",
                status="pending",
                mark=np.nan,
                net=np.nan,
                win=np.nan,
                below_issue=np.nan,
                ever_below=np.nan,
                drift=np.nan,
                draw=np.nan,
            )
            if h < len(path):
                row["due"] = calendar[start + h]
                exit_price, _, sell_err = _quote(path[h], False)
                row["status"] = (
                    "entry_" + buy_err if buy_err else "exit_" + sell_err if sell_err else "ok"
                )
                if exit_price is not None:
                    row["below_issue"] = float(path[h].raw_close < r.issue_price)
                    if d0 is not None and d0.close > 0:
                        row["mark"] = exit_price / d0.close - 1
                if row["status"] == "ok":
                    row["net"] = exit_price * (1 - FEE) / (entry * (1 + FEE)) - 1
                    row["win"] = float(row["net"] > 0)
                if None not in closes[:h]:
                    row["ever_below"] = float(any(b.raw_close < r.issue_price for b in path[1 : h + 1]))
                    if row["status"] == "ok":
                        row["drift"] = float(
                            row["net"] <= -0.10 and np.mean(np.array(closes[:h]) < entry) >= 0.60
                        )
                        row["draw"] = min(min(closes[:h]) / entry - 1, 0)
            rows.append(row)
    return pd.DataFrame(rows)


def describe(g):
    n = g.net.dropna()
    mark = g.mark.dropna()
    out = dict(
        total=len(g),
        pending=int((g.status == "pending").sum()),
        blocked=int((~g.status.isin(["pending", "ok"])).sum()),
        mark_n=len(mark),
        mark_mean=mark.mean(),
        mark_win=(mark > 0).mean(),
        n=len(n),
        wins=int((n > 0).sum()),
        mean=n.mean(),
        median=n.median(),
        win=(n > 0).mean(),
        p10=n.quantile(0.10),
        loss10=(n <= -0.10).mean(),
        break_n=g.below_issue.count(),
        break_rate=g.below_issue.mean(),
        path_n=g.ever_below.count(),
        ever_break=g.ever_below.mean(),
        drift_n=g.drift.count(),
        drift=g.drift.mean(),
        avg_worst=g.draw.mean(),
    )
    return out


def slices(d):
    yield "all", "all", d
    yield "price", "price", d[d.price_rule]
    yield "first_gain", "double", d[d.double]
    yield "first_gain", "under_double", d[~d.double]
    for level in "ABC":
        yield "rating", level, d[d.rating == level]
    for a in LEVELS:
        yield "dispersion", a, d[d.disp_group == a]
        yield "turnover", a, d[d.turn_group == a]
        for b in LEVELS:
            yield "joint", a + "-" + b, d[(d.disp_group == a) & (d.turn_group == b)]
    for board, g in d.groupby("board"):
        yield "board", board, g


def group_table(events):
    rows = []
    for p, part in list(events.groupby("period")) + [("overall", events[events.period != "later"])]:
        for h, d in part.groupby("horizon"):
            for axis, key, g in slices(d):
                rows.append(dict(period=p, horizon=int(h), axis=axis, group=key, **describe(g)))
    for (year, h), d in events.groupby([events.date.str[:4], "horizon"]):
        for axis, key, g in slices(d):
            if axis in ("all", "rating", "price", "first_gain", "dispersion", "turnover", "joint"):
                rows.append(dict(period=year, horizon=int(h), axis=axis, group=key, **describe(g)))
    return pd.DataFrame(rows)


def paired(d):
    """同月股票作为整体抽样。两组在同一次抽样中重算，分母允许不同。"""
    d = d.dropna(subset=["net"]).copy()
    d["a"] = d.net.where(d.rating == "A")
    cluster = d.groupby(d.date.str[:6])[["net", "a"]].agg(["sum", "count"]).to_numpy()
    eligible = d[d.rating == "A"]
    result = dict(
        n=len(eligible),
        months=int(eligible.date.str[:6].nunique()),
        control=len(d),
        delta=d.a.mean() - d.net.mean(),
        ci_low=np.nan,
        ci_high=np.nan,
        reps=0,
    )
    if not eligible.empty:
        rng = np.random.default_rng(716633)
        ids = rng.integers(len(cluster), size=(2000, len(cluster)))
        values = cluster[ids].sum(axis=1)
        sb, nb, sa, na = values[values[:, 3] > 0].T
        lo, hi = np.quantile(sa / na - sb / nb, [0.025, 0.975])
        result.update(ci_low=lo, ci_high=hi, reps=len(na))
    return result


def comparisons(oos, stats):
    valid = oos[(oos.horizon == 20) & oos.net.notna()].copy()
    changed = []
    for key, keep in [
        ("all", pd.Series(True, index=valid.index)),
        ("price", valid.price_rule),
        ("rule", valid.rating == "A"),
        ("only_C_removed", valid.rating != "C"),
    ]:
        left = valid[keep]
        missed = valid[~keep]
        changed.append(
            dict(
                policy=key,
                base=len(valid),
                kept=len(left),
                removed=len(missed),
                kept_mean=left.net.mean(),
                kept_win=left.win.mean(),
                excluded_mean=missed.net.mean(),
                avoided_losses=int((missed.net < 0).sum()),
                avoided_loss10=int((missed.net <= -0.1).sum()),
                missed_wins=int((missed.net > 0).sum()),
                missed_win10=int((missed.net >= 0.1).sum()),
                fixed_budget=valid.net.where(keep, 0).mean(),
                delta_budget=-valid.net.where(~keep, 0).mean(),
            )
        )
    verdict = paired(valid)
    if verdict["n"] < 30 or verdict["months"] < 12:
        label = "证据不足，A 组未达到样本门槛"
    elif verdict["ci_high"] < 0:
        label = "样本反向，A 组明显落后"
    elif verdict["ci_low"] <= 0:
        label = "证据不足，收益差区间包含零"
    elif (
        stats["rule"]["return"] >= stats["all"]["return"]
        and stats["rule"]["max_drawdown"] >= stats["all"]["max_drawdown"]
    ):
        label = "留出样本支持主张，仍需前推"
    else:
        label = "未通过，账户收益或回撤不满足条件"
    verdict["label"] = label
    return dict(primary=verdict, vs_price=paired(valid[valid.price_rule]), opportunities=changed)


def accounts(cards, prices, cal, panel):
    days = [day for day in cal if day <= END]
    ledger, orders, stats = simulate(cards, prices, days)
    _, _, stress = simulate(cards, prices, days, fee=0.003)
    review = comparisons(panel[panel.period == "holdout"], stats)
    review.update(accounts=stats, stress=stress)
    return review, ledger, orders


def diagnostics(cards, panel, ledger, stats):
    years = []
    for y, c in cards[(cards.rating != "X") & (cards.date <= END)].groupby(cards.date.str[:4]):
        years.append(
            dict(
                year=y,
                n=len(c),
                dispersion=c.dispersion.median(),
                turnover=c.turnover.median(),
                low_disp=(c.disp_group == "low").mean(),
                high_turn=(c.turn_group == "high").mean(),
                A=int((c.rating == "A").sum()),
                main_A=int(((c.rating == "A") & (c.board_type == "主板")).sum()),
            )
        )
    d = panel[(panel.period == "holdout") & (panel.horizon == 20) & panel.net.notna()].copy()
    d["month"] = d.date.str[:6]
    peer = d[d.rating != "A"].groupby(["board", "month"]).net.agg(peer_mean="mean", peer_n="size")
    matched = d[d.rating == "A"][["symbol", "board", "month", "net"]].join(peer, on=["board", "month"])
    matched["delta"] = matched.net - matched.peer_mean
    base = stats["all"]["avg_exposure"]
    ratio = stats["rule"]["avg_exposure"] / base if base else np.nan
    nav = ledger[ledger.policy == "all"].nav.astype(float)
    ret = nav / nav.shift(1, fill_value=1) - 1
    scaled = (1 + ret * ratio).prod() - 1 if np.isfinite(ratio) else np.nan
    return (
        dict(
            annual=years,
            peer_n=int(matched.delta.count()),
            peer_diff=matched.delta.mean(),
            scale=ratio,
            matched_return=scaled,
        ),
        matched,
    )


def delayed_exit(panel, daily, calendar):
    by_day = {(r.symbol, r.date): r for r in daily.itertuples(index=False)}
    rows = []
    for r in panel[panel.status.str.startswith("exit_")].itertuples(index=False):
        entry = by_day[r.symbol, r.entry_day].open
        max_day = END if r.period == "holdout" else calendar[-1]
        row = dict(
            symbol=r.symbol,
            period=r.period,
            horizon=r.horizon,
            due=r.due,
            status=r.status,
            sold="",
            delay=np.nan,
            delayed_net=np.nan,
        )
        for i, day in enumerate(calendar[calendar.index(r.due) + 1 :], 1):
            if day > max_day:
                break
            price, _, err = _quote(by_day.get((r.symbol, day)), False)
            if not err:
                row.update(sold=day, delay=i, delayed_net=price * (1 - FEE) / (entry * (1 + FEE)) - 1)
                break
        rows.append(row)
    return pd.DataFrame(rows, columns="symbol period horizon due status sold delay delayed_net".split())


def prior_performance(cards, events):
    """历史卡只读取当晚已经成熟的同档样本。校准期自己不显示事后胜率。"""
    result = cards.copy()
    for h in HORIZONS:
        d = events[(events.horizon == h) & events.net.notna()].sort_values("due")
        for k, field in [("rating", "prior"), ("joint", "joint")]:
            key = d.rating if k == "rating" else d.disp_group + "-" + d.turn_group
            ref = result.rating if k == "rating" else result.disp_group + "-" + result.turn_group
            counts = np.zeros(len(result), dtype=int)
            wins = np.zeros(len(result), dtype=int)
            total = np.zeros(len(result))
            for group, g in d.groupby(key):
                mask = ref.eq(group) & result.period.ne("calibration")
                idx = np.searchsorted(
                    g.due.to_numpy(), result.loc[mask, "date"].to_numpy(), side="right"
                )
                counts[mask] = idx
                wins[mask] = np.r_[0, g.win.cumsum().to_numpy()][idx]
                total[mask] = np.r_[0, g.net.cumsum().to_numpy()][idx]
            result[f"{field}_n{h}"] = counts
            result[f"{field}_wins{h}"] = wins
            result[f"{field}_mean{h}"] = np.divide(
                total, counts, out=np.full(len(result), np.nan), where=counts > 0
            )
    return result
