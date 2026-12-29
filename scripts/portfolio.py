"""上市日收盘分组，次日开盘尝试一次，上市后第 20 个交易日收盘起退出。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

import pandas as pd


FIRST = "20240101"
POLICIES = ("all", "price", "rule")
FIELDS = "open close raw_open raw_close volume limit_up limit_down trade_status".split()
BOOK = (
    "date policy nav exposure drawdown positions cash open_nav stale_marks " "stale_opens fees holdings"
).split()
ORDERS = (
    "date policy symbol listing_date side status reason price raw_price "
    "units gross fee cash_after age net_return"
).split()


@dataclass
class Holding:
    listing_date: str
    listed: int
    units: float
    cost: float
    mark: float


def _positive(value):
    return isfinite(value) and value > 0


def _quote(row, buy):
    """成交量只作当日是否存在交易的检查。买入检查不引用收盘价。"""
    if row is None:
        return None, None, "missing"
    if row.trade_status != 0:
        return None, None, "suspended_or_unknown"
    if not _positive(row.volume):
        return None, None, "no_volume"
    price, raw = (row.open, row.raw_open) if buy else (row.close, row.raw_close)
    if not (_positive(price) and _positive(raw)):
        return None, None, "invalid_quote"
    if buy and _positive(row.limit_up) and raw >= row.limit_up - 1e-8:
        return price, raw, "limit_up"
    if not buy and _positive(row.limit_down) and raw <= row.limit_down + 1e-8:
        return price, raw, "limit_down"
    return price, raw, ""


def _signals(cards, days):
    schedule = defaultdict(list)
    if cards.empty:
        return schedule
    eligible = cards[cards.rating.isin(["A", "B", "C"]) & (cards.date >= FIRST)]
    eligible = eligible[eligible.date <= days[-1]]
    if eligible.symbol.duplicated().any():
        raise ValueError("同一股票有多张留出期上市卡")
    price_only = eligible.price_ok.eq(True).fillna(False) & eligible.turn_group.isin(["low", "mid"])
    price_names = set(eligible.loc[price_only, "symbol"])
    valid_dates = set(days)
    for card in eligible.sort_values("symbol").itertuples(index=False):
        if card.date not in valid_dates:
            raise ValueError(f"{card.symbol} 上市日不在交易日历内")
        policies = ["all"]
        if card.symbol in price_names:
            policies.append("price")
        if card.rating == "A":
            policies.append("rule")
        for policy in policies:
            schedule[policy, card.date].append(card.symbol)
    return schedule


def _bars(daily):
    if daily.empty:
        return {}
    frame = daily.loc[daily.date >= FIRST, ["date", "symbol"] + FIELDS].copy()
    if frame.duplicated(["date", "symbol"]).any():
        raise ValueError("行情存在重复股票交易日")
    for field in FIELDS:
        frame[field] = pd.to_numeric(frame[field], errors="coerce").astype(float)
    return {(row.date, row.symbol): row for row in frame.itertuples(index=False)}


def simulate(cards: pd.DataFrame, daily: pd.DataFrame, calendar: list[str], fee=0.001):
    """每票买入含费支出至多为当日开盘前净值的 10%，允许碎股，期末不强平。"""
    if not 0 <= fee < 1:
        raise ValueError("单边费率应在 [0,1) 内")
    if any(a >= b for a, b in zip(calendar, calendar[1:])):
        raise ValueError("交易日历必须严格递增")
    days = [day for day in calendar if day >= FIRST]
    schedule = _signals(cards, days) if days else {}
    bars = _bars(daily) if days else {}
    ledger, orders, stats = [], [], {}
    for policy in POLICIES:
        holds = {}
        cash = peak = nav = 1.0
        exposure_sum = total_fee = max_dd = 0.0
        buys = sells = blocked = skipped = stale_marks = stale_opens = 0
        for i, day in enumerate(days):
            # 使用昨天的收盘估值替代缺失开盘。开盘买入不预支当日收盘卖款。
            open_nav, missing_open = cash, 0
            for symbol, pos in holds.items():
                price, _, _ = _quote(bars.get((day, symbol)), True)
                if price is None:
                    missing_open += 1
                    price = pos.mark
                open_nav += pos.units * price
            day_fee = 0.0
            previous = days[i - 1] if i else None
            for symbol in schedule.get((policy, previous), []):
                price, raw, reason = _quote(bars.get((day, symbol)), True)
                units = gross = cost = 0.0
                if len(holds) >= 10 or cash < 1e-12:
                    skipped += 1
                    status, reason = "skipped", "capacity"
                elif reason:
                    blocked += 1
                    status = "blocked"
                else:
                    budget = min(cash, 0.10 * open_nav)
                    gross = budget / (1 + fee)
                    units, cost = gross / price, gross * fee
                    cash -= budget
                    holds[symbol] = Holding(previous, i - 1, units, budget, price)
                    buys += 1
                    day_fee += cost
                    status = "filled"
                orders.append(
                    (
                        day,
                        policy,
                        symbol,
                        previous,
                        "buy",
                        status,
                        reason,
                        price,
                        raw,
                        units,
                        gross,
                        cost,
                        cash,
                        1,
                        None,
                    )
                )

            missing_close = 0
            for symbol, pos in list(holds.items()):
                price, raw, reason = _quote(bars.get((day, symbol)), False)
                if price is None:
                    missing_close += 1
                else:
                    pos.mark = price
                age = i - pos.listed
                if age < 20:
                    continue
                units = gross = cost = 0.0
                net = None
                if reason:
                    blocked += 1
                    status = "blocked"
                else:
                    units = pos.units
                    gross = units * price
                    cost = gross * fee
                    cash += gross - cost
                    net = (gross - cost) / pos.cost - 1
                    day_fee += cost
                    del holds[symbol]
                    sells += 1
                    status = "filled"
                orders.append(
                    (
                        day,
                        policy,
                        symbol,
                        pos.listing_date,
                        "sell",
                        status,
                        reason,
                        price,
                        raw,
                        units,
                        gross,
                        cost,
                        cash,
                        age,
                        net,
                    )
                )

            value = sum(pos.mark * pos.units for pos in holds.values())
            nav = cash + value
            peak = max(peak, nav)
            dd = nav / peak - 1
            max_dd = min(max_dd, dd)
            exposure_sum += value / nav
            total_fee += day_fee
            stale_marks += missing_close
            stale_opens += missing_open
            ledger.append(
                (
                    day,
                    policy,
                    nav,
                    value / nav,
                    dd,
                    len(holds),
                    cash,
                    open_nav,
                    missing_close,
                    missing_open,
                    day_fee,
                    "|".join(sorted(holds)),
                )
            )
        stats[policy] = {
            "days": len(days),
            "return": nav - 1,
            "end_nav": nav,
            "max_drawdown": max_dd,
            "avg_exposure": exposure_sum / len(days) if days else 0.0,
            "fees": total_fee,
            "buys": buys,
            "sells": sells,
            "open_positions": len(holds),
            "blocked": blocked,
            "capacity_skips": skipped,
            "stale_marks": stale_marks,
            "stale_opens": stale_opens,
        }
    return pd.DataFrame(ledger, columns=BOOK), pd.DataFrame(orders, columns=ORDERS), stats
