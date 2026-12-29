import json
from pathlib import Path
import sys
import unittest

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from portfolio import simulate


DAYS = pd.bdate_range("2024-01-02", periods=25).strftime("%Y%m%d").tolist()


def card(symbol="X", day=0, rating="A", price_ok=True, turn_group="mid"):
    return dict(symbol=symbol, date=DAYS[day], rating=rating, price_ok=price_ok, turn_group=turn_group)


def bar(day, symbol="X", **changes):
    data = dict(
        symbol=symbol,
        date=DAYS[day],
        open=10,
        close=10,
        volume=500,
        raw_open=20,
        raw_close=20,
        limit_up=0,
        limit_down=None,
        trade_status=0,
    )
    return {**data, **changes}


def replay(cards, rows, end=20, fee=0):
    return simulate(pd.DataFrame(cards), pd.DataFrame(rows), DAYS[: end + 1], fee)


class PortfolioTest(unittest.TestCase):
    def test_policy_filters_and_holdout(self):
        cards = [
            card("A"),
            card("B", rating="B"),
            card("C", rating="C", price_ok=False),
            card("D", rating="B", turn_group="high"),
            card("E", rating="NA"),
            {**card("F"), "date": "20231229"},
        ]
        ledger, _, stats = simulate(
            pd.DataFrame(cards), pd.DataFrame([bar(1, s) for s in "ABCDEF"]), ["20231229"] + DAYS[:2]
        )
        self.assertEqual(len(ledger), 6)
        self.assertEqual([stats[p]["buys"] for p in ("all", "price", "rule")], [4, 2, 1])
        json.dumps(stats, allow_nan=False)

    def test_cost_and_next_open_exit_at_twenty(self):
        bars = [bar(0, close=1)] + [bar(d, close=8) for d in range(1, 20)] + [bar(20, close=12)]
        ledger, orders, stats = replay([card()], bars, fee=0.001)
        all_book = ledger[ledger.policy == "all"]
        gross = 0.1 / 1.001
        self.assertEqual(all_book.nav.iloc[0], 1.0)
        self.assertAlmostEqual(all_book.nav.iloc[1], 0.9 + gross * 0.8)
        self.assertAlmostEqual(stats["all"]["max_drawdown"], 0.9 + gross * 0.8 - 1)
        self.assertAlmostEqual(stats["all"]["end_nav"], 0.9 + gross * 1.2 * 0.999)
        self.assertAlmostEqual(stats["all"]["fees"], gross * 2.2 * 0.001)
        filled = orders[orders.policy == "all"]
        self.assertEqual(filled.date.tolist(), [DAYS[1], DAYS[20]])
        self.assertAlmostEqual(filled.net_return.iloc[1], 1.2 * 0.999 / 1.001 - 1)

    def test_unbuyable_no_retry(self):
        cards = [card(s) for s in "ABCDE"]
        bars = [
            bar(1, "A", limit_up=20),
            bar(1, "B", volume=0),
            bar(1, "C", trade_status=1),
            bar(1, "D", open=None),
        ]
        _, orders, stats = replay(cards, bars + [bar(2, s) for s in "ABCDE"])
        self.assertEqual(stats["rule"]["blocked"], 5)
        self.assertEqual(stats["rule"]["buys"], 0)
        self.assertEqual(
            orders[orders.policy == "rule"].reason.tolist(),
            ["limit_up", "no_volume", "suspended_or_unknown", "invalid_quote", "missing"],
        )

    def test_delayed_sell_and_stale_marks(self):
        bars = [bar(d) for d in range(1, 20)]
        bars += [
            bar(20, close=9, raw_close=18, limit_down=18),
            bar(22, close=1, trade_status=1),
            bar(23, close=7),
        ]
        ledger, orders, stats = replay([card()], bars, end=23)
        policy = ledger[ledger.policy == "rule"]
        self.assertEqual(stats["rule"]["stale_marks"], 2)
        self.assertEqual(stats["rule"]["stale_opens"], 2)
        self.assertEqual(stats["rule"]["blocked"], 3)
        self.assertAlmostEqual(policy.nav.iloc[20], 0.99)
        self.assertAlmostEqual(policy.nav.iloc[22], 0.99)
        self.assertAlmostEqual(policy.nav.iloc[23], 0.97)
        self.assertEqual(orders[orders.policy == "rule"].age.tolist(), [1, 20, 21, 22, 23])

    def test_open_value_budget_no_financing(self):
        cards = [card("X"), card("Y", day=1)]
        bars = [bar(1, "X", close=8), bar(2, "X", open=5, close=12), bar(2, "Y", close=2)]
        ledger, orders, _ = replay(cards, bars, end=2)
        self.assertAlmostEqual(ledger.open_nav.iloc[-1], 0.95)
        self.assertAlmostEqual(orders.gross.iloc[-1], 0.095)
        self.assertAlmostEqual(ledger.cash.iloc[-1], 0.805)
        self.assertTrue((ledger.cash >= 0).all())

    def test_capacity_and_no_close_proceeds_at_open(self):
        names = [f"S{i:02}" for i in reversed(range(11))]
        cards = [card(s) for s in names] + [card("X", 19), card("Y", 20)]
        bars = [bar(d, s) for s in names for d in range(1, 21)] + [bar(20), bar(21, "Y")]
        ledger, orders, stats = replay(cards, bars, end=21)
        self.assertEqual(ledger.positions.max(), 10)
        self.assertTrue((ledger.cash >= 0).all())
        skipped = orders[(orders.status == "skipped") & (orders.policy == "price")]
        self.assertEqual(skipped.symbol.tolist(), ["S10", "X"])
        self.assertEqual(stats["price"]["capacity_skips"], 2)
        self.assertEqual(stats["price"]["sells"], 10)
        self.assertEqual(stats["price"]["open_positions"], 1)

    def test_cutoff_marks_open_trades_and_preserves_prefix(self):
        rows = [bar(1, close=None), bar(2, close=11), bar(3, close=12), bar(4, close=4)]
        early, orders, stats = replay([card()], rows, end=3)
        later, _, _ = replay([card(), card("Z", day=3)], rows + [bar(4, "Z")], end=4)
        pd.testing.assert_frame_equal(early, later[later.date <= DAYS[3]].reset_index(drop=True))
        self.assertTrue(orders.side.eq("buy").all())
        self.assertEqual(stats["rule"]["stale_marks"], 1)
        self.assertAlmostEqual(stats["rule"]["return"], 0.02)

    def test_empty_and_duplicate_guards(self):
        ledger, orders, stats = simulate(pd.DataFrame(), pd.DataFrame(), ["20231229"])
        self.assertTrue(ledger.empty and orders.empty)
        self.assertEqual(stats["all"]["days"], 0)
        with self.assertRaises(ValueError):
            replay([card(), card()], [bar(1)])
        with self.assertRaises(ValueError):
            replay([card()], [bar(1), bar(1)])
        with self.assertRaises(ValueError):
            simulate(pd.DataFrame(), pd.DataFrame(), DAYS[::-1])


if __name__ == "__main__":
    unittest.main()
