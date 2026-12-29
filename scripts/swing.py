"""上市后形态、同股时点和同龄对照。信号函数只接收截至当晚的收盘价。"""
from __future__ import annotations
import numpy as np
import pandas as pd
from domestic import END, require
from context_data import Context, get_context
from portfolio import _quote
from swing_book import simulate_swings
from swing_diagnostics import diagnose

TEST = "20250101"
NAMES = {
    "cash": "持币",
    "first": "首日后",
    "fixed5": "固定 T+5",
    "fixed10": "固定 T+10",
    "fixed20": "固定 T+20",
    "ma": "沿均线走强",
    "u": "U 形修复",
    "either": "两者先到",
    "institution": "先到且机构买榜",
    "industry": "先到且行业热",
    "concept": "先到且概念热",
    "style": "先到且次新热",
    "union": "先到且机构或行业",
    "both": "先到且机构和行业",
}
BASE = ["first", "fixed5", "fixed10", "fixed20", "ma", "u", "either"]


def shape(prices):
    x = np.asarray(prices, dtype=float)
    result = dict(
        ma5=np.nan,
        ma10=np.nan,
        ma=False,
        u=False,
        drop=np.nan,
        rebound=np.nan,
        bottom_age=np.nan,
        reason="等待满 10 个交易日",
        valid=True,
    )
    age = len(x) - 1
    if age < 10:
        return result
    if not np.isfinite(x[-11:]).all() or x[-11:].min() <= 0:
        result.update(valid=False, reason="连续有效收盘价不足，暂停观察")
        return result
    p = x[-1]
    m5 = float(x[-5:].mean())
    m10 = float(x[-10:].mean())
    rising5 = p > x[-6]
    rising10 = p > x[-11]
    ma = m5 - 1e-10 <= p <= 1.05 * m5 + 1e-10 and m5 > m10 + 1e-10 and rising5 and rising10
    why = (
        "沿均线走强"
        if ma
        else (
            "收盘仍低于 MA5"
            if p < m5
            else "偏离 MA5 超过 5%，不追"
            if p > 1.05 * m5
            else "等待 MA5 高于 MA10"
            if m5 <= m10
            else "等待两条均线同时抬升"
        )
    )
    result.update(ma5=m5, ma10=m10, ma=bool(ma), reason=why)
    if len(x) >= 20 and np.isfinite(x[-20:]).all() and x[-20:].min() > 0:
        left, mid, right = x[-20:-14], x[-14:-5], x[-5:]
        low = mid.min()
        fall = low / left.max() - 1
        rise = p / low - 1
        u = (
            left.min() > low
            and right.min() > low
            and fall <= -0.15 + 1e-12
            and rise >= 0.06 - 1e-12
            and p >= m10 - 1e-10
            and rising5
        )
        result.update(drop=fall, rebound=rise, u=bool(u), bottom_age=age - 13 + int(mid.argmin()))
        if u:
            result["reason"] = "均线与 U 形同时确认" if ma else "U 形回升确认"
    return result


def outcome(path, age, horizon):
    end = age + horizon
    part = path[age + 1 : end + 1]
    entry, _, why = _quote(part[0], True) if part else (None, None, "pending")
    if end >= len(path):
        status = "pending"
    else:
        sell, _, err = _quote(path[end], False)
        status = "buy_" + why if why else "sell_" + err if err else "ok"
    if status != "ok":
        return status, np.nan, np.nan, np.nan
    ratio = sell / entry
    prices = [_quote(b, False)[0] for b in part]
    worst = min(prices) / entry - 1 if None not in prices else np.nan
    return status, ratio * 0.999 / 1.001 - 1, ratio * 0.997 / 1.003 - 1, worst


def masks(df):
    a = df.inst.eq(1)
    b = df.industry_hot.eq(1)
    return dict(
        institution=a,
        industry=b,
        concept=df.concept_hot.eq(1),
        style=df.style_hot.eq(1),
        union=a | b,
        both=a & b,
    )


def evaluate(cards, bars, dates, context, symbol=""):
    index = {d: i for i, d in enumerate(dates)}
    quotes = {(x.symbol, x.date): x for x in bars.itertuples(index=False)}
    rows, watch, age_controls = [], [], []
    cutoff = sum(d <= END for d in dates)
    for card in cards[cards.rating.ne("X")].sort_values(["date", "symbol"]).itertuples():
        sym = card.symbol
        start = index[card.date]
        age = len(dates) - 1 - start
        is_test = card.date >= TEST
        period = "future" if card.date > END else "test" if is_test else "explore"
        days = dates[start : start + 81]
        path = [quotes.get((sym, d)) for d in days]
        closes = [_quote(q, False)[0] for q in path]
        limit = min(61, len(days))
        signals = {"first": 0, "fixed5": 5, "fixed10": 10, "fixed20": 20}
        state = None
        frozen = path[: max(0, cutoff - start)]
        for k in range(10, limit):
            state = shape(closes[: k + 1])
            for policy in ("ma", "u"):
                if state[policy]:
                    signals.setdefault(policy, k)
                    signals.setdefault("either", k)
            if k + 20 < len(frozen):
                ret = outcome(frozen, k, 20)[1]
                if np.isfinite(ret):
                    age_controls.append((card.date[:4], k, ret))
        identity = dict(
            symbol=sym,
            name=card.name,
            listing=card.date,
            rating=card.rating,
            opening=card.first_open / card.issue_price - 1,
            first_gain=card.first_gain,
        )
        for policy, k in signals.items():
            if k >= limit:
                continue
            live = days[k] > END
            span = path if live else frozen
            i = k + start
            event = dict(
                **identity,
                date=days[k],
                age=k,
                policy=policy,
                period="future" if live else period,
                entry=days[k + 1] if k + 1 < len(span) else "",
                entry_open=path[k + 1].raw_open
                if k + 1 < len(span) and path[k + 1] is not None
                else np.nan,
                **context.lookup(sym, i, k),
            )
            for h in (5, 20):
                status, net, stress, worst = outcome(span, k, h)
                event.update(
                    {
                        f"due{h}": days[k + h] if k + h < len(span) else "",
                        f"status{h}": status,
                        f"net{h}": net,
                        f"stress{h}": stress,
                        f"worst{h}": worst,
                    }
                )
            rows.append(event)
        if (not symbol and age <= 60) or sym == symbol:
            k = min(age, 60)
            state = state or shape(closes[: k + 1])
            first = signals.get("either")
            new = first == age
            if age > 60:
                action = "窗口结束"
            elif not state["valid"]:
                action = "数据待核"
            elif new:
                action = "新触发，仅模拟"
            elif first is not None:
                action = "已触发，不补追"
            elif age < 10:
                action = "等待观察期"
            else:
                action = "继续等"
            last = path[k]
            scale = last.raw_close / last.close if last is not None and closes[k] else np.nan
            record = dict(
                **identity,
                age=age,
                date=days[k],
                action=action,
                new=new,
                first_signal=days[first] if first is not None else "",
                ma_date=days[signals["ma"]] if "ma" in signals else "",
                u_date=days[signals["u"]] if "u" in signals else "",
                raw_close=last.raw_close if last is not None else np.nan,
                **state,
                **context.lookup(sym, start + k, k),
            )
            for m in ("ma5", "ma10"):
                record[m] *= scale
            record["path"] = [
                dict(d=d, c=(closes[j] * scale if closes[j] else None))
                for j, d in enumerate(days[: k + 1])
            ]
            watch.append(record)
    df = pd.DataFrame(rows)
    controls = (
        pd.DataFrame(age_controls, columns=["year", "age", "net"])
        .groupby(["year", "age"])
        .net.agg(["size", "sum"])
    )
    df["year"] = df.listing.str[:4]
    df = df.join(controls, on=["year", "age"])
    good = (df.age >= 10) & df.net20.notna() & df["size"].gt(1)
    good = good & df.period.ne("future")
    df["peer_n"] = (df["size"] - 1).where(good)
    df["peer20"] = ((df["sum"] - df.net20) / df.peer_n).where(good)
    df = df.drop(columns=["size", "sum"])
    either = df[df.policy == "either"]
    df = pd.concat(
        [df] + [either[sel].assign(policy=name) for name, sel in masks(either).items()],
        ignore_index=True,
    )
    df = df.sort_values(["listing", "symbol", "policy"]).reset_index(drop=True)
    return df, sorted(
        watch, key=lambda r: (not r["new"], bool(r["first_signal"]), -r["age"], r["symbol"])
    )


def describe(f):
    result = dict(signals=len(f))
    for h in (5, 20):
        x = f[f"net{h}"].dropna()
        result.update(
            {
                f"n{h}": len(x),
                f"wins{h}": int(x.gt(0).sum()),
                f"win{h}": x.gt(0).mean(),
                f"mean{h}": x.mean(),
                f"median{h}": x.median(),
                f"worst{h}": f[f"worst{h}"].mean(),
                f"stress{h}": f[f"stress{h}"].mean(),
                f"pending{h}": int(f[f"status{h}"].eq("pending").sum()),
                f"blocked{h}": int((~f[f"status{h}"].isin(["ok", "pending"])).sum()),
            }
        )
    result["peer_n"] = int(f.peer20.notna().sum())
    result["peer_delta"] = (f.net20 - f.peer20).mean()
    return result


def summaries(events):
    rows = []
    for period, panel in events.groupby("period"):
        for key in list(NAMES)[1:]:
            f = panel[panel.policy.eq(key)]
            rows.append(dict(period=period, policy=key, group="all", value="all", **describe(f)))
            if key not in BASE:
                continue
            for name, group in f.groupby("year"):
                rows.append(
                    dict(period=period, policy=key, group="year", value=name, **describe(group))
                )
            if key not in ("either", "fixed10", "ma", "u"):
                continue
            for col in (
                "seat_group",
                "industry_hot",
                "concept_hot",
                "style_hot",
                "rating",
                "double",
                "buy_only",
                "relative",
            ):
                groups = f.assign(
                    double=(f.first_gain >= 1).astype(int),
                    buy_only=np.where(
                        f.inst.eq(1) & f.sell_days.eq(0),
                        "buy_only",
                        np.where(f.inst.eq(1), "two_sides", "other"),
                    ),
                    relative=np.where(
                        f.relative5.isna(), "unknown", np.where(f.relative5 > 0, "ahead", "behind")
                    ),
                )
                for val, group in groups.groupby(col):
                    rows.append(
                        dict(period=period, policy=key, group=col, value=str(val), **describe(group))
                    )
    return pd.DataFrame(rows)


def paired(test):
    data = []
    for policy in ("either", "ma", "u"):
        a = test[test.policy.eq(policy)].set_index("symbol")
        for control in ("fixed10", "first", "fixed20"):
            b = test[test.policy.eq(control)].set_index("symbol")
            both = a[["listing", "date", "net20"]].join(b[["date", "net20"]], rsuffix="_base").dropna()
            both["delta"] = both.net20 - both.net20_base
            data.append(both.assign(policy=policy, control=control).reset_index())
    pairs = pd.concat(data, ignore_index=True)
    stats = []
    for (policy, control), g in pairs.groupby(["policy", "control"]):
        months = g.groupby(g.listing.str[:6]).delta.agg(["sum", "size"])
        rng = np.random.default_rng(716634)
        blocks = months.to_numpy()[rng.integers(len(months), size=(2000, len(months)))].sum(axis=1)
        low, high = np.quantile(blocks[:, 0] / blocks[:, 1], [0.025, 0.975])
        stats.append(
            dict(
                policy=policy,
                control=control,
                n=len(g),
                months=len(months),
                mean=g.net20.mean(),
                baseline=g.net20_base.mean(),
                delta=g.delta.mean(),
                low=low,
                high=high,
                better=int(g.delta.gt(0).sum()),
                equal=int(g.delta.eq(0).sum()),
            )
        )
    return pairs, stats


def examine(src, cards, bars, dates, symbol, mode):
    raw = get_context(src, cards, dates)
    ctx = Context(raw, cards, dates)
    events, watch = evaluate(cards, bars, dates, ctx, symbol)
    cohorts = summaries(events)
    test = events[events.period.eq("test")]
    pairs, comparison = paired(test)
    primary = next((p for p in comparison if p["policy"] == "either" and p["control"] == "fixed10"), {})
    cutoff = [d for d in dates if d <= END]
    supplements, common = diagnose(events[events.period.ne("future")], bars, cutoff)
    for item in watch:
        k = dates.index(item["listing"]) + 10
        snap = ctx.lookup(item["symbol"], k, 10) if k < len(dates) else {}
        item.update(
            ten_date=dates[k] if snap else "",
            ten_industry_hot=snap.get("industry_hot", -1),
            ten_sector=snap.get("sector", ""),
            ten_excess=snap.get("industry_excess"),
            ten_relative=snap.get("relative5"),
            ten_inst=snap.get("seat_group"),
            ten_new=(k == len(dates) - 1 and snap.get("industry_hot") == 1),
        )
    early = test[test.policy.eq("fixed10") & test.industry_hot.eq(1)].assign(policy="early_heat")
    combined = pd.concat([test, early], ignore_index=True)

    ledger, orders, stats = simulate_swings(combined, bars, cutoff, list(NAMES) + ["early_heat"])
    supplements["account"] = stats.pop("early_heat")
    a, b = stats["either"], stats["fixed10"]
    selection = cohorts[(cohorts.period == "test") & (cohorts.group == "all")]
    perf = selection[selection.policy.eq("either")]
    supported = bool(
        primary
        and primary["n"] >= 30
        and primary["months"] >= 12
        and primary["low"] > 0
        and perf.mean20.iloc[0] > 0
        and perf.stress20.iloc[0] > 0
        and a["return"] > 0
        and a["return"] > b["return"]
        and a["max_drawdown"] >= b["max_drawdown"]
    )
    fix = test[test.policy.eq("fixed10")].copy()
    fix["complete_window"] = fix.listing.isin(dates[: max(len(cutoff) - 60, 0)])
    fix["triggered"] = fix.symbol.isin(test.loc[test.policy.eq("either"), "symbol"])
    missed = fix[fix.complete_window & ~fix.triggered]
    peers = cohorts[
        (cohorts.period == "test")
        & cohorts.policy.isin(["either", "fixed10"])
        & cohorts.group.isin(
            [
                "seat_group",
                "industry_hot",
                "concept_hot",
                "style_hot",
                "year",
                "buy_only",
                "rating",
                "relative",
            ]
        )
    ]
    # 只给出在首次信号日以前已经到期的历史，逐股排除自身。
    for item in watch:
        asof = item["first_signal"] or item["date"]
        hist = events[
            events.policy.eq("either") & events.due20.le(asof) & events.symbol.ne(item["symbol"])
        ].net20.dropna()
        item.update(prior_n=len(hist), prior_wins=int(hist.gt(0).sum()), prior_mean=hist.mean())
    case = events[(events.symbol == symbol) & events.policy.isin(BASE)] if symbol else events.iloc[:0]
    opening = []
    for year, g in events[events.policy == "first"].groupby("year"):
        opening.append(
            dict(
                year=year,
                n=len(g),
                above=int(g.opening.gt(0).sum()),
                double=int(g.opening.ge(1).sum()),
                median=g.opening.median(),
            )
        )
    result = dict(
        start=TEST,
        end=cutoff[-1],
        n=int(test.policy.eq("first").sum()),
        opening=opening,
        watch=watch,
        posthoc=supplements,
        early_new=sum(r["ten_new"] for r in watch),
        new=sum(r["new"] for r in watch),
        cases=case.to_dict("records"),
        groups=selection.to_dict("records"),
        context=peers.to_dict("records"),
        pairs=comparison,
        primary=primary,
        supported=supported,
        accounts=stats,
        missed=dict(full=int(fix.complete_window.sum()), **describe(missed)),
        feeds=dict(
            seats=len(raw["seats"]),
            market_days=len(raw["market"]),
            industry_dates=len(ctx.slices),
            concept_rows=len(raw["concept"]),
            last_concept=raw["concept"].date.max(),
            sector_asof=ctx.anchor[dates[-1]],
        ),
    )
    fields = [
        "symbol",
        "name",
        "listing",
        "date",
        "age",
        "action",
        "reason",
        "new",
        "first_signal",
        "ma_date",
        "u_date",
        "ma5",
        "ma10",
        "raw_close",
        "sector",
        "inst",
        "buy_days",
        "sell_days",
        "industry_hot",
        "concept_hot",
        "style_hot",
    ]
    table = (
        pd.DataFrame([{k: v for k, v in row.items() if k != "path"} for row in watch])
        if watch
        else pd.DataFrame(columns=fields)
    )
    tables = dict(watch=table, swing_groups=cohorts)
    if mode == "verify":
        tables.update(
            swing_common_exit=common,
            swing_industry_by_year=pd.DataFrame(supplements["industry"]),
            swing_early_heat=early,
            swing_events=events,
            swing_pairs=pairs,
            swing_ledger=ledger,
            swing_orders=orders,
            swing_accounts=pd.DataFrame.from_dict(
                {**stats, "early_heat": supplements["account"]}, orient="index"
            )
            .rename_axis("policy")
            .reset_index(),
            swing_missed=missed,
        )
    elif symbol:
        tables.update(swing_case=case)
    if dates[-1] > END:
        tables["swing_forward"] = events[events.period.eq("future")]
    return result, tables
