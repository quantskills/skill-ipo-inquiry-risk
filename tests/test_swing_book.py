import json
import sys
import unittest
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "swing_book.py").is_file() else HERE.parent / "scripts"))
from swing_book import simulate_swings
from portfolio import simulate


DAYS = pd.bdate_range("2025-01-02", periods=27).strftime("%Y%m%d").tolist()


def signal(i=0, symbol="X", policy="a"):
    return {"policy": policy, "symbol": symbol, "date": DAYS[i]}


def bar(i, symbol="X", **changes):
    return dict(
        dict(
            date=DAYS[i],
            symbol=symbol,
            open=10,
            close=10,
            raw_open=20,
            raw_close=20,
            limit_up=0,
            limit_down=None,
            volume=500,
            trade_status=0,
        ),
        **changes,
    )


def run_case(signals, daily, last=26, names=("a",), **kwargs):
    return simulate_swings(
        pd.DataFrame(signals), pd.DataFrame(daily), DAYS[: last + 1], names, **kwargs
    )


class SwingBookTest(unittest.TestCase):
    def test_parity_with_v1_for_identical_signals(self):
        rows = [bar(3, "X", limit_up=20)] + [bar(i, "Y", close=i + 4) for i in range(1, 20)]
        rows += [bar(20, "Y", raw_close=18, limit_down=18), bar(22, "Y", close=13)]
        signals = [signal(2), signal(0, "Y")]
        ledger, orders, stats = run_case(signals, rows)
        cards = pd.DataFrame(signals).assign(rating="A", price_ok=True, turn_group="mid")
        base, trades, ref = simulate(cards, pd.DataFrame(rows), DAYS)
        pd.testing.assert_frame_equal(ledger, base[base.policy == "all"].assign(policy="a"))
        pd.testing.assert_frame_equal(
            orders,
            trades[trades.policy == "all"]
            .assign(policy="a")
            .rename(columns={"listing_date": "signal_date"}),
        )
        rename = {
            "end_nav": "nav",
            "avg_exposure": "exposure",
            "capacity_skips": "skipped",
            "open_positions": "positions",
        }
        self.assertEqual(stats["a"], {rename.get(k, k): v for k, v in ref["all"].items()})
        json.dumps(stats, allow_nan=False)

    def test_distinct_dates_same_symbol_and_empty_policy(self):
        signals = [signal(2), signal(4, policy="b"), signal(1, policy="c")]
        rows = [bar(3, open=4), bar(4, close=8), bar(5, open=12), bar(6, close=6)]
        ledger, orders, stats = run_case(signals, rows, names=["a", "b", "空"], horizon=2, fee=0)
        self.assertEqual(orders.date.tolist(), [DAYS[i] for i in (3, 4, 5, 6)])
        self.assertAlmostEqual(stats["a"]["return"], 0.1)
        self.assertAlmostEqual(stats["b"]["return"], -0.05)
        self.assertEqual(stats["空"]["nav"], 1)
        self.assertEqual(stats["空"]["exposure"], 0)
        for p in stats:
            self.assertAlmostEqual(stats[p]["exposure"], ledger[ledger.policy == p].exposure.mean())

    def test_first_and_terminal_holds(self):
        signals = [signal(), signal(1, "Y"), signal(3, "Z")]
        rows = [bar(1), bar(2, "Y", close=None), bar(3, "Y", close=15)]
        ledger, orders, stats = run_case(signals, rows, last=3, first=DAYS[1], fee=0)
        self.assertEqual(ledger.date.tolist(), DAYS[1:4])
        self.assertEqual(orders.symbol.tolist(), ["Y"])
        self.assertEqual(stats["a"]["positions"], 1)
        self.assertEqual(stats["a"]["stale_marks"], 1)
        self.assertAlmostEqual(stats["a"]["nav"], 1.05)

    def test_costs_sell_deferral_and_stale(self):
        rows = [
            bar(1),
            bar(2, close=6, raw_close=12, limit_down=12),
            bar(4, trade_status=1),
            bar(5, close=12),
        ]
        ledger, orders, stats = run_case([signal()], rows, horizon=2, fee=0.001)
        self.assertEqual(
            orders.reason.tolist(), ["", "limit_down", "missing", "suspended_or_unknown", ""]
        )
        self.assertEqual(orders.age.tolist(), [1, 2, 3, 4, 5])
        self.assertEqual(stats["a"]["stale_marks"], 2)
        self.assertEqual(stats["a"]["stale_opens"], 2)
        self.assertEqual(stats["a"]["blocked"], 3)
        self.assertAlmostEqual(stats["a"]["max_drawdown"], 0.9 + 0.06 / 1.001 - 1)
        self.assertAlmostEqual(ledger.nav.iloc[2], ledger.nav.iloc[4])
        self.assertAlmostEqual(stats["a"]["fees"], 0.22 / 1.001 * 0.001)
        self.assertAlmostEqual(stats["a"]["nav"], 0.9 + 0.12 * 0.999 / 1.001)

    def test_no_retry_and_capacity(self):
        signals = [signal(symbol=s) for s in reversed("ABCDEFGHIJKLM")] + [signal(1, "N")]
        rows = [bar(1, "A", limit_up=20), bar(2, "A")]
        rows += [bar(i, s) for i in (1, 2) for s in "BCDEFGHIJKLMN"]
        ledger, orders, stats = run_case(signals, rows, last=2, horizon=2)
        self.assertEqual(orders[orders.status == "skipped"].symbol.tolist(), ["L", "M", "N"])
        self.assertEqual(stats["a"]["blocked"], 1)
        self.assertEqual(stats["a"]["buys"], 10)
        self.assertEqual(stats["a"]["sells"], 10)
        self.assertEqual(stats["a"]["skipped"], 3)
        self.assertTrue((ledger.cash >= 0).all())
        self.assertEqual(ledger.positions.max(), 10)

    def test_no_future_prices_and_open_sizing(self):
        signals = [signal(), signal(1, "Y")]
        rows = [bar(1, close=15), bar(2, open=5), bar(2, "Y")]
        short, short_orders, _ = run_case(signals, rows, last=2, fee=0)
        long, later_orders, _ = run_case(signals, rows + [bar(3, close=2)], fee=0)
        pd.testing.assert_frame_equal(short, long.iloc[:3])
        pd.testing.assert_frame_equal(short_orders, later_orders.iloc[:2])
        self.assertAlmostEqual(short.open_nav.iloc[-1], 0.95)
        self.assertAlmostEqual(short_orders.gross.iloc[-1], 0.095)

    def test_empty_and_invalid_inputs(self):
        ledger, orders, stats = run_case([], [], first="20260101")
        self.assertTrue(ledger.empty and orders.empty)
        self.assertEqual(stats["a"]["days"], 0)
        for options in (dict(horizon=1), dict(horizon=2.5), dict(fee=-1), dict(names=["a", "a"])):
            with self.assertRaises(ValueError):
                run_case([], [], **options)
        with self.assertRaises(ValueError):
            run_case([signal(), signal(1)], [])
        with self.assertRaises(ValueError):
            run_case([signal()], [bar(1), bar(1)])
        with self.assertRaises(ValueError):
            run_case([dict(signal(), date="20250104")], [])
        with self.assertRaises(ValueError):
            simulate_swings(pd.DataFrame(), pd.DataFrame(), DAYS[::-1], ["a"])


if __name__ == "__main__":
    unittest.main()
