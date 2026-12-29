"""国内公开交易信息、行业历史快照、带纳入日期的概念与全市场收益。"""
import pandas as pd
import numpy as np
from domestic import A_SHARE, START, chunks, require, ymd


def reduce_frame(key, f, a, b):
    if key == "sector":
        f = f.rename(columns={"stock_symbol": "symbol"})
    elif key == "concept":
        f = f.rename(columns={"concept_stock": "symbol"})
    for c in ("date", "in_date", "start_date", "end_date"):
        if c in f:
            f[c] = f[c].astype(str).str.replace("-", "", regex=False).str[:8]
    if "date" in f:
        require(f.date.str.fullmatch(r"\d{8}").all() and f.date.between(a, b).all(), key + " 日期异常")
    if key == "market":
        f = f[f.symbol.str.fullmatch(A_SHARE)].copy()
        for c in ["close", "trade_status"]:
            f[c] = pd.to_numeric(f[c], errors="coerce")
        usable = f.close.gt(0) & f.trade_status.eq(0)
        f["ret"] = f.close.where(usable)
        f = f[["date", "symbol", "ret"]]
    if key == "seats":
        inst = f.agency.fillna("").str.strip().eq("机构专用")
        f["inst_buy"] = (
            inst & f.side.eq("buy") & pd.to_numeric(f.b_value, errors="coerce").gt(0)
        ).astype(int)
        f["inst_sell"] = (
            inst & f.side.eq("sell") & pd.to_numeric(f.s_value, errors="coerce").gt(0)
        ).astype(int)
        f = f.groupby(["symbol", "date", "type"], as_index=False).agg(
            inst_buy=("inst_buy", "max"), inst_sell=("inst_sell", "max"), rows=("side", "size")
        )
    if key == "sector":
        f = f[
            f.symbol.str.fullmatch(A_SHARE) & f.in_date.le(b) & f.in_date.str.fullmatch(r"\d{8}")
        ].copy()
        f["date"] = b
    return f.sort_values(
        [i for i in ["date", "symbol", "type", "concept", "l2_name"] if i in f]
    ).reset_index(drop=True)


def get_context(src, cards, dates, update=True, parts=("market", "seats", "sector", "concept")):
    end = dates[-1]
    output = {}
    if "market" in parts:
        blocks = []
        for a, b in chunks(START, end, 1):
            span = [d for d in dates if a <= d <= b]
            if not span:
                continue
            left = dates[max(0, dates.index(span[0]) - 5)]
            f = src.get("market", left, b, force=update and b == end)
            # 此缓存版本沿用 ret 列名，列内保存有效收盘价。只在同批内计算五日涨幅。
            f = f.rename(columns={"ret": "valid_close"})
            counts = f.groupby("date").valid_close.count()
            require(
                set(counts.index) == {d for d in dates if left <= d <= b}
                and (counts >= 3200).all()
                and len(f) < 200000
                and src.calls[-1]["n_raw"] not in (50000, 100000, 200000),
                "全市场行情日期或横截面不完整",
            )
            require(not f.duplicated(["symbol", "date"]).any(), "全市场行情重复")
            px = f.pivot(index="date", columns="symbol", values="valid_close").sort_index()
            r = (px / px.shift(5) - 1).where(px.rolling(6).count().eq(6)).loc[span]
            require(r.median(axis=1).abs().dropna().lt(0.5).all(), "市场五日收益异常")
            blocks.append(r)
        output["market"] = pd.concat(blocks).sort_index()
    if "seats" in parts:
        rows = []
        for a, b in chunks(START, end, 12):
            syms = sorted(cards.loc[cards.date.between(a, b) & cards.rating.ne("X"), "symbol"].unique())
            last = min(end, ymd(pd.Timestamp(b) + pd.Timedelta(days=150)))
            for pos in range(0, len(syms), 125):
                names = syms[pos : pos + 125]
                pair = []
                for key in ["lists", "seats"]:
                    f = src.get(key, a, last, names, force=update and last == end)
                    require(f.symbol.isin(names).all() and src.calls[-1]["n_raw"] < 50000, "龙虎榜数据超范围")
                    pair.append(f)
                rows.append(
                    pair[0].merge(
                        pair[1], on=["symbol", "date", "type"], how="outer", validate="one_to_one"
                    )
                )
        output["seats"] = pd.concat([r for r in rows if len(r)] or rows, ignore_index=True)
    if "sector" in parts:
        frames = []
        # 固定每月前半月和全月的末交易日，按已走完的区间更新。新鲜度与历史复盘一致。
        for a, b in chunks(START, end, 1):
            for left, right in (
                (a, a[:6] + "15"),
                (a[:6] + "16", ymd(pd.Timestamp(a) + pd.offsets.MonthEnd(0))),
            ):
                span = [d for d in dates if left <= d <= right]
                if not span or right > end:
                    continue
                snap = span[-1]
                f = src.get("sector", snap, snap)
                f = f.dropna(subset=["l2_name"]).drop_duplicates(["symbol", "l2_name"])
                f = f[~f.symbol.duplicated(keep=False)].copy()
                f["available"] = right
                require(len(f) >= 3200, "行业历史快照不完整")
                frames.append(f)
        output["sector"] = pd.concat(frames, ignore_index=True)
    if "concept" in parts:
        f = src.get("concept", "19000101", end, force=update)
        require(len(f) > 1000 and len(f) not in (50000, 100000, 200000, 500000), "概念成分数据异常")
        output["concept"] = f
    return output


DAILY = frozenset("G0007 L0007 GC015 LC015 AP015 AP030 T0020 T0030 CL000 CP000".split())


def seat_history(seats):
    """只把双方同类型、同日的明细并入单日观察。缺配对时窗口内标未知。"""
    from collections import defaultdict

    out = defaultdict(dict)
    f = seats[seats.type.isin(DAILY)].copy()
    f["bad"] = ~(f.start_date.eq(f.date) & f.end_date.eq(f.date) & f.rows.gt(0))
    for r in (
        f.groupby(["symbol", "date"], sort=True)[["bad", "inst_buy", "inst_sell"]]
        .max()
        .reset_index()
        .itertuples()
    ):
        out[r.symbol][r.date] = (-1, -1) if r.bad else (int(r.inst_buy), int(r.inst_sell))
    return out


def recent_seats(history, days):
    seen = [(d, *history[d]) for d in days if d in history]
    bad = any(r[1] < 0 for r in seen)
    bought = [r[0] for r in seen if r[1] > 0]
    sold = [r[0] for r in seen if r[2] > 0]
    return dict(
        inst=-1 if bad else int(bool(bought)),
        listed_days=len(seen),
        buy_days=len(bought),
        sell_days=len(sold),
        last_buy=bought[-1] if bought else "",
        last_sell=sold[-1] if sold else "",
        seat_group="invalid" if bad else "buy" if bought else "other" if seen else "absent",
    )


def group_strength(xs, market, minimum):
    xs = xs[np.isfinite(xs)]
    n = xs.size
    if n < minimum or not np.isfinite(market):
        return -1, n, np.nan, np.nan, np.nan
    ret = float(xs.mean())
    width = float((xs > 0).mean())
    diff = ret - market
    return int(diff >= 0.02 and width >= 0.60), n, ret, diff, width


def strength_fields(key, strength):
    return dict(zip([key + "_" + s for s in ("hot", "n", "ret", "excess", "breadth")], strength))


class Context:
    """按收盘日查当时已知的横截面。全市场与各方向都去掉目标股票。"""

    def __init__(self, raw, cards, dates):
        from bisect import bisect_right
        from collections import defaultdict

        self.dates = dates
        self.seats = seat_history(raw["seats"])
        grid = raw["market"].reindex(dates).sort_index(axis=1)
        self.codes = dict(zip(grid.columns, range(len(grid.columns))))
        self.values = grid.to_numpy(dtype=float)
        self.total = np.nansum(self.values, axis=1)
        self.count = np.isfinite(self.values).sum(axis=1)
        self.slices = {}
        self.concepts = defaultdict(list)
        self.members = {}
        self.ages = defaultdict(list)
        rated = cards[cards.rating.ne("X")]
        targets = set(rated.symbol)
        for av, g in raw["sector"].groupby("available"):
            idx = defaultdict(list)
            names = {}
            for code, sector in zip(g.symbol, g.l2_name):
                if code in self.codes:
                    idx[sector].append(self.codes[code])
                if code in targets:
                    names[code] = sector
            self.slices[av] = (names, {n: np.array(sorted(ix), dtype=int) for n, ix in idx.items()})
        avails = sorted(self.slices)
        self.anchor = {
            d: avails[bisect_right(avails, d) - 1] if avails and d >= avails[0] else "" for d in dates
        }
        mem = raw["concept"].dropna().groupby(["concept", "symbol"], as_index=False).date.min()
        for theme, g in mem.groupby("concept"):
            g = g[g.symbol.isin(self.codes)]
            chosen = g[g.symbol.isin(targets)]
            if chosen.empty:
                continue
            self.members[theme] = (
                g.symbol.map(self.codes).to_numpy(dtype=int),
                g.date.to_numpy(dtype=str),
            )
            for sym, day in zip(chosen.symbol, chosen.date):
                self.concepts[sym].append((theme, day))
        pos = {d: i for i, d in enumerate(dates)}
        for sym, day in zip(rated.symbol, rated.date):
            if sym in self.codes:
                for i in range(pos[day] + 5, min(pos[day] + 61, len(dates))):
                    self.ages[i].append(self.codes[sym])
        self.cache = {}

    def lookup(self, sym, i, age):
        if (sym, i) in self.cache:
            return self.cache[sym, i]
        d = self.dates[i]
        ix = self.codes.get(sym, -1)
        row = self.values[i]
        own = row[ix] if ix != -1 else np.nan
        n = self.count[i] - int(np.isfinite(own))
        bench = (self.total[i] - (own if np.isfinite(own) else 0)) / n if n >= 3000 else np.nan

        def group(indices, minimum=10):
            idx = np.asarray(indices, dtype=int)
            return group_strength(row[idx[idx != ix]], bench, minimum)

        day = self.anchor[d]
        names, members = self.slices.get(day, ({}, {}))
        sector = names.get(sym, "")
        sw = group(members.get(sector, []))
        pools = []
        if i >= 5:
            cutoff = self.dates[i - 4]
            for name, start in self.concepts[sym]:
                if start >= cutoff:
                    continue
                idx, inc = self.members[name]
                vals = group(idx[inc < cutoff])
                if vals[0] >= 0:
                    pools.append((name, vals))
        best = max(pools, key=lambda p: (p[1][3], p[0]), default=("", group([])))
        # 某个方向超额更高但宽度不足时，同时给出真正命中的热概念名称。
        hot_names = [x[0] for x in pools if x[1][0] == 1]
        ctx = recent_seats(self.seats.get(sym, {}), self.dates[max(i - age, i - 10) : i + 1])
        ctx.update(
            market5=bench,
            stock5=own,
            sector_asof=day,
            sector=sector,
            relative5=own - sw[2],
            concept=best[0],
            concept_count=len(pools),
            hot_names="、".join(hot_names),
            **strength_fields("industry", sw),
            **strength_fields("style", group(self.ages[i], 5)),
            **strength_fields("theme", best[1]),
        )
        ctx["concept_hot"] = int(bool(hot_names)) if pools else -1
        self.cache[sym, i] = ctx
        return ctx
