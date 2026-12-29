"""上市当晚评级。只读名册、询价、配售、首日表现和当日及以前的数据。"""
from __future__ import annotations
import json
import numpy as np
import pandas as pd
from domestic import A_SHARE, SPLIT, END, require

LABEL = {"A": "可跟踪关注", "B": "仅观察", "C": "坚决回避", "X": "不评级"}
LEVEL = {"low": "低", "mid": "中", "high": "高", "na": "缺失"}


def distributions(stats):
    columns = ["symbol", "date", "classes", "subscription", "stat_issue"]
    rows = []
    for (code, day), g in stats.groupby(["symbol", "date"]):
        reason = ""
        if g.investor_type.isna().any() or not g.investor_type.is_unique:
            reason = "配售类别缺失或重复"
        elif not (
            g[["offline_apply_shares", "offline_issued_shares"]].gt(0).all().all()
            and g.offline_apply_shares.ge(g.offline_issued_shares).all()
        ):
            reason = "配售股数异常"
        elif g[["apply_ratio", "offline_place_ratio"]].isna().any().any() or any(
            abs(g[c].sum() - 100) > 0.5 for c in ["apply_ratio", "offline_place_ratio"]
        ):
            reason = "配售分类占比不全"
        multiple = (
            g.offline_apply_shares.sum() / g.offline_issued_shares.sum() if not reason else np.nan
        )
        rows.append([code, day, len(g), multiple, reason])
    return pd.DataFrame(rows, columns=columns)


def dated_join(listings, notices, field):
    """键为股票与公告日。不能先取全表最后日期再过滤，会误删早期公告。"""
    require(not notices.duplicated(["symbol", "date"]).any(), field + " 同日重复")
    left = listings.assign(_date=pd.to_datetime(listings.date, format="%Y%m%d")).sort_values("_date")
    right = notices.rename(columns={"date": field}).copy()
    right["_pub"] = pd.to_datetime(right[field], format="%Y%m%d")
    out = pd.merge_asof(
        left,
        right.sort_values("_pub"),
        left_on="_date",
        right_on="_pub",
        by="symbol",
        direction="backward",
        tolerance=pd.Timedelta(days=90),
    )
    return out.drop(columns=["_date", "_pub"])


def features(t):
    x = t["listing"].merge(
        t["first"].rename(columns={"open": "first_open", "close": "first_close"}),
        how="left",
        on=["symbol", "date"],
        validate="one_to_one",
    )
    x = dated_join(dated_join(x, t["bid"], "bid_date"), distributions(t["stat"]), "stat_date")
    require(x.symbol.is_unique, "名册中同一代码出现多次，请检查重新上市与重复记录")
    bid = []
    for r in x.itertuples():
        prices = (
            np.asarray(json.loads(r.medians), dtype=float)
            if isinstance(r.medians, str)
            else np.array([])
        )
        if len(prices):
            require(
                len(prices) == r.managers and (prices > 0).all() and np.isfinite(prices).all(), "询价汇总损坏"
            )
            q1, q2, q3 = np.quantile(prices, [0.25, 0.5, 0.75])
            bid.append([q1, q2, q3, (q3 - q1) / q2, np.mean(prices >= r.issue_price)])
        else:
            bid.append([np.nan] * 5)
    x[["q25", "q50", "q75", "dispersion", "support"]] = bid
    x = x.drop(columns="medians")
    x["first_gain"] = x.first_close / x.issue_price.where(x.issue_price > 0) - 1
    x["intraday"] = x.first_close / x.first_open.where(x.first_open > 0) - 1
    x["price_ok"] = (x.first_close >= x.issue_price) & (x.first_close * 10 > x.first_open * 9 + 1e-8)
    x["period"] = np.select([x.date < SPLIT, x.date <= END], ["calibration", "holdout"], "later")
    x["issue"] = ""
    # 按一条主因形成互斥漏斗，原始缺项另有字段供追溯。
    checks = [
        (~x.symbol.str.fullmatch(A_SHARE), "非沪深 A 股"),
        (x.board_type.eq("主板") & x.date.lt("20230410"), "主板旧制度"),
        (~x.board_type.isin(["主板", "创业板", "科创板"]), "板块待核"),
        (~x.issue_price.gt(0), "发行价无效"),
        (
            ~(x.first_close.gt(0) & x.first_open.gt(0) & x.turnover.gt(0) & x.turnover.le(1)),
            "首日价或换手缺失异常",
        ),
        (x.bid_date.isna(), "缺少当时可用询价"),
        (~x.managers.ge(20), "有效管理人不足 20 家"),
        (x.stat_date.isna(), "缺少当时可用配售"),
        (~x.subscription.ge(1), x.stat_issue.fillna("配售数据异常")),
        (x.stat_date.fillna("").lt(x.bid_date.fillna("")), "公告先后异常"),
    ]
    for cond, reason in checks:
        x["issue"] = x.issue.mask(x.issue.eq("") & cond, reason)
    return x.sort_values(["date", "symbol"]).reset_index(drop=True)


def fit(x):
    base = x[x.issue.eq("") & x.date.lt(SPLIT)]
    require(len(base) >= 100, "校准样本不足 100 只，暂停评级")
    model = dict(n=len(base), through=base.date.max())
    for c in ["turnover", "dispersion"]:
        model[c] = np.quantile(base[c], [1 / 3, 2 / 3]).tolist()
    for c in ["subscription", "managers"]:
        model[c] = sorted(base[c].tolist())
    return model


def evaluate_row(row, m):
    if row.issue:
        return ["X", row.issue, "na", "na", np.nan, np.nan, np.nan]
    dg, tg = [
        ("low", "mid", "high")[np.searchsorted(m[k], getattr(row, k), side="left")]
        for k in ("dispersion", "turnover")
    ]
    pr, pm = [
        np.searchsorted(m[k], getattr(row, k), side="right") / m["n"]
        for k in ("subscription", "managers")
    ]
    score = 50 * pr + 30 * pm + 20 * row.support
    veto = []
    if row.first_close < row.issue_price:
        veto.append("首日收盘破发")
    if row.first_close * 10 <= row.first_open * 9 + 1e-8:
        veto.append("首日收盘较开盘跌至少 10%")
    if dg == tg == "high":
        veto.append("高分歧且高换手")
    if veto:
        rating, reason = "C", "、".join(veto)
    else:
        pause = [
            why
            for test, why in [(score < 50, "热度不足 50"), (dg == "high", "分歧高"), (tg == "high", "换手高")]
            if test
        ]
        rating, reason = ("B", "、".join(pause)) if pause else ("A", "热度达标、分歧与换手非高，首日价格通过")
    return [rating, reason, dg, tg, score, pr, pm]


def rate(x):
    model = fit(x)
    out = x.copy()
    cols = ["rating", "reason", "disp_group", "turn_group", "heat", "sub_rank", "manager_rank"]
    out[cols] = pd.DataFrame(
        [evaluate_row(r, model) for r in x.itertuples()], index=x.index, columns=cols
    )
    out["action"] = out.rating.map(LABEL)
    return out.drop(columns=["issue", "stat_issue"]), {
        k: v for k, v in model.items() if k not in ["subscription", "managers"]
    }
