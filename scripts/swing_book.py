"""形态确认日收盘发信号，次开买入，信号日后第 horizon 个交易日收盘起尝试卖出。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from numbers import Integral

import pandas as pd

from portfolio import BOOK, FIELDS, _quote


ORDER_COLUMNS = (
    "date policy symbol signal_date side status reason price raw_price "
    "units gross fee cash_after age net_return"
).split()


@dataclass
class Position:
    signal_index: int
    units: float
    cost: float
    mark: float


def _prepare(signals, daily, policies, days, first):
    upcoming = defaultdict(list)
    if not days or signals.empty or not policies:
        return upcoming, {}
    chosen = signals.loc[
        signals.policy.isin(policies) & signals.date.between(first, days[-1]),
        ["policy", "symbol", "date"],
    ]
    if chosen.duplicated(["policy", "symbol"]).any():
        raise ValueError("每个策略同一只股票只能发一次信号")
    if not chosen.date.isin(days).all():
        raise ValueError("确认日不在交易日历内")
    if chosen.symbol.isna().any():
        raise ValueError("缺少股票代码")
    for policy, symbol, day in chosen.sort_values("symbol").itertuples(index=False, name=None):
        upcoming[policy, day].append(symbol)

    if daily.empty or chosen.empty:
        return upcoming, {}
    rows = daily.loc[
        daily.symbol.isin(chosen.symbol) & daily.date.isin(days),
        ["date", "symbol"] + FIELDS,
    ].copy()
    if rows.duplicated(["date", "symbol"]).any():
        raise ValueError("行情存在重复股票交易日")
    for name in FIELDS:
        rows[name] = pd.to_numeric(rows[name], errors="coerce").astype(float)
    return upcoming, {(r.date, r.symbol): r for r in rows.itertuples(index=False)}


def _account(policy, days, upcoming, bars, fee, horizon, ledger, orders):
    positions = {}
    cash = peak = nav = 1.0
    max_dd = total_exposure = total_fees = 0.0
    buys = sells = blocked = skipped = stale_marks = stale_opens = 0
    for i, day in enumerate(days):
        # 所有同日委托共用买入前的开盘净值。收盘才能腾出的现金与仓位不能预支。
        open_nav, missing_open = cash, 0
        for symbol, pos in positions.items():
            price, _, _ = _quote(bars.get((day, symbol)), True)
            if price is None:
                price = pos.mark
                missing_open += 1
            open_nav += price * pos.units

        day_fees = 0.0
        prev = days[i - 1] if i else None
        for symbol in upcoming.get((policy, prev), ()):
            price, raw, reason = _quote(bars.get((day, symbol)), True)
            units = gross = cost = 0.0
            if len(positions) >= 10 or cash < 1e-12:
                skipped += 1
                status, reason = "skipped", "capacity"
            elif reason:
                blocked += 1
                status = "blocked"
            else:
                budget = min(cash, 0.10 * open_nav)
                gross = budget / (1 + fee)
                units, cost = gross / price, gross * fee
                positions[symbol] = Position(i - 1, units, budget, price)
                cash -= budget
                day_fees += cost
                buys += 1
                status = "filled"
            orders.append(
                (
                    day,
                    policy,
                    symbol,
                    prev,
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
        for symbol, pos in list(positions.items()):
            price, raw, reason = _quote(bars.get((day, symbol)), False)
            if price is None:
                missing_close += 1
            else:
                pos.mark = price
            age = i - pos.signal_index
            if age < horizon:
                continue
            units = gross = cost = 0.0
            net = None
            if reason:
                blocked += 1
                status = "blocked"
            else:
                units = pos.units
                gross = price * units
                cost = gross * fee
                cash += gross - cost
                day_fees += cost
                net = (gross - cost) / pos.cost - 1
                del positions[symbol]
                sells += 1
                status = "filled"
            orders.append(
                (
                    day,
                    policy,
                    symbol,
                    days[pos.signal_index],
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

        market_value = sum(pos.mark * pos.units for pos in positions.values())
        nav = cash + market_value
        exposure = market_value / nav
        peak = max(peak, nav)
        drawdown = nav / peak - 1
        max_dd = min(max_dd, drawdown)
        stale_marks += missing_close
        stale_opens += missing_open
        total_exposure += exposure
        total_fees += day_fees
        ledger.append(
            (
                day,
                policy,
                nav,
                exposure,
                drawdown,
                len(positions),
                cash,
                open_nav,
                missing_close,
                missing_open,
                day_fees,
                "|".join(sorted(positions)),
            )
        )
    return {
        "days": len(days),
        "nav": nav,
        "return": nav - 1,
        "max_drawdown": max_dd,
        "exposure": total_exposure / len(days) if days else 0.0,
        "fees": total_fees,
        "buys": buys,
        "sells": sells,
        "positions": len(positions),
        "blocked": blocked,
        "skipped": skipped,
        "stale_marks": stale_marks,
        "stale_opens": stale_opens,
    }


def simulate_swings(signals, daily, calendar, policies, first="20250101", fee=0.001, horizon=20):
    """按策略独立建账。first 起从空仓开始，只接收当日及之后确认的信号。

    单票含费预算为开盘净值的 10% 以内，可买碎股。未开仓不追单，受阻卖单逐日重试。
    nav 为期末净值，exposure 为含空仓日在内的平均收盘仓位，positions 为期末持仓数。
    """
    if not 0 <= fee < 1:
        raise ValueError("单边费率应在 [0,1) 内")
    if not isinstance(horizon, Integral) or horizon < 2:
        raise ValueError("买入当日不能卖出，horizon 必须是至少 2 的整数")
    if any(a >= b for a, b in zip(calendar, calendar[1:])):
        raise ValueError("交易日历必须严格递增")
    policies = [policies] if isinstance(policies, str) else list(policies)
    if len(set(policies)) != len(policies):
        raise ValueError("策略名称重复")
    days = [day for day in calendar if day >= first]
    schedule, bars = _prepare(signals, daily, policies, days, first)
    ledger, orders = [], []
    stats = {
        policy: _account(policy, days, schedule, bars, float(fee), horizon, ledger, orders)
        for policy in policies
    }
    return pd.DataFrame(ledger, columns=BOOK), pd.DataFrame(orders, columns=ORDER_COLUMNS), stats
