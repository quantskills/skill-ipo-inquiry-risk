import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from context_data import Context, group_strength, seat_history, recent_seats
from swing import shape, outcome, paired, evaluate


class ShapeTest(unittest.TestCase):
    def test_moving_averages(self):
        self.assertFalse(shape(range(80, 90))["ma"])
        self.assertTrue(shape(range(80, 91))["ma"])
        self.assertFalse(shape(list(range(80, 90)) + [115])["ma"])
        self.assertFalse(shape([None] + list(range(81, 91)))["valid"])
        self.assertFalse(shape([10] * 11)["ma"])

    def test_bottom_requires_time_and_recovery(self):
        x = [100, 96, 95, 94, 93, 92, 89, 88, 85, 82, 80, 81, 81, 81, 82, 83, 83, 84, 84, 85]
        self.assertTrue(shape(x)["u"])
        self.assertFalse(shape(x[:-1])["u"])
        self.assertFalse(shape(x[:-2] + [79, 85])["u"])
        self.assertFalse(shape(x[:-1] + [84])["u"])
        self.assertFalse(shape([80] + x[1:])["u"])
        self.assertFalse(shape([None] + x[1:])["u"])

    def test_paired_and_time(self):
        f = pd.DataFrame(
            [
                ["either", "X", "20250103", "20250201", 0.1],
                ["fixed10", "X", "20250103", "20250118", -0.1],
                ["either", "Y", "20250107", "20250203", None],
            ],
            columns=["policy", "symbol", "listing", "date", "net20"],
        )
        both, st = paired(f)
        self.assertEqual(len(both), 1)
        self.assertAlmostEqual(st[0]["delta"], 0.2)
        self.assertAlmostEqual(st[0]["low"], 0.2)
        self.assertEqual(st[0]["months"], 1)
        self.assertEqual(outcome([], 0, 5)[0], "pending")

    def test_future_does_not_move_signal(self):
        class Empty:
            def lookup(self, *_):
                return dict(inst=0, industry_hot=-1, concept_hot=-1, style_hot=-1)

        days = pd.bdate_range("2025-01-01", periods=65).strftime("%Y%m%d").tolist()
        c = pd.DataFrame(
            [
                dict(
                    symbol="X",
                    date=days[0],
                    name="Stock",
                    rating="C",
                    issue_price=30,
                    first_open=80,
                    first_gain=1.5,
                )
            ]
        )
        b = pd.DataFrame(
            [
                dict(
                    symbol="X",
                    date=d,
                    open=79 + k,
                    close=80 + k,
                    raw_open=79 + k,
                    raw_close=80 + k,
                    volume=200,
                    trade_status=0,
                    limit_up=0,
                    limit_down=0,
                )
                for k, d in enumerate(days)
            ]
        )
        short, w = evaluate(c, b.iloc[:11], days[:11], Empty())
        b.loc[11:, "close"] = 20.0
        long, v = evaluate(c, b, days, Empty(), "X")
        self.assertTrue(w[0]["new"])
        self.assertEqual(w[0]["first_signal"], days[10])
        self.assertEqual(v[0]["first_signal"], days[10])
        self.assertFalse(v[0]["new"])
        self.assertEqual(v[0]["action"], "窗口结束")
        self.assertTrue(short.net20.isna().all())
        self.assertLess(long[long.policy.eq("either")].net20.iloc[0], 0)


class DisclosureTest(unittest.TestCase):
    def test_duplicates_cumulative_and_missing(self):
        raw = pd.DataFrame(
            [
                ["X", "01", "GCC30", "01", "01", 10, 1, 0],
                ["X", "02", "CL000", "02", "02", 10, 1, 0],
                ["X", "02", "T0020", "02", "02", 10, 1, 1],
                ["X", "03", "CP000", "03", "03", np.nan, 0, 0],
            ],
            columns="symbol date type start_date end_date rows inst_buy inst_sell".split(),
        )
        obj = seat_history(raw)["X"]
        self.assertNotIn("01", obj)
        self.assertEqual(recent_seats(obj, ["01"])["seat_group"], "absent")
        self.assertEqual(recent_seats(obj, ["02"])["buy_days"], 1)
        self.assertEqual(recent_seats(obj, ["02"])["sell_days"], 1)
        self.assertEqual(recent_seats(obj, ["02", "03"])["inst"], -1)

    def test_heat_and_width(self):
        self.assertEqual(group_strength(np.array([1.0] * 9), 0, 10)[0], -1)
        self.assertEqual(group_strength(np.array([1.0] * 5 + [-0.01] * 5), 0, 10)[0], 0)
        self.assertEqual(group_strength(np.array([0.05] * 10), 0.02, 10)[0], 1)
        self.assertEqual(group_strength(np.array([0.05] * 10), 0.04, 10)[0], 0)

    def test_exclude_self_and_future_tags(self):
        dates = [f"2025010{i}" for i in range(1, 9)]
        codes = [str(i) for i in range(3002)]
        px = pd.DataFrame(0.0, index=dates, columns=codes)
        px.loc[:, codes[:11]] = 0.05
        px.loc[:, "0"] = 8.0
        raw = dict(
            market=px,
            seats=pd.DataFrame(
                columns="symbol date type start_date end_date rows inst_buy inst_sell".split()
            ),
            sector=pd.DataFrame(dict(symbol=codes[:11], l2_name="A", available=dates[6])),
            concept=pd.DataFrame(
                dict(symbol=codes[:11], concept="T", date=[dates[2]] + [dates[0]] * 10)
            ),
        )
        cards = pd.DataFrame(dict(symbol=codes[:11], date=dates[0], rating="B"))
        ctx = Context(raw, cards, dates)
        x = ctx.lookup("0", 5, 5)
        self.assertEqual(x["industry_hot"], -1)
        self.assertEqual(x["concept_hot"], -1)
        y = ctx.lookup("0", 7, 7)
        self.assertEqual(y["concept_hot"], 1)
        self.assertEqual(y["industry_hot"], 1)
        self.assertAlmostEqual(y["industry_ret"], 0.05)
        self.assertAlmostEqual(y["market5"], 0.5 / 3001)
        self.assertAlmostEqual(y["style_ret"], 0.05)


class DateTest(unittest.TestCase):
    def test_after_freeze_has_separate_data(self):
        class Empty:
            def lookup(self, *_):
                return dict(inst=0, industry_hot=-1, concept_hot=-1, style_hot=-1)

        days = pd.bdate_range("2026-12-21", periods=40).strftime("%Y%m%d").tolist()
        c = pd.DataFrame(
            [
                dict(
                    symbol="X",
                    date=days[0],
                    name="X",
                    rating="B",
                    issue_price=15,
                    first_open=60,
                    first_gain=3,
                )
            ]
        )
        b = pd.DataFrame(
            [
                dict(
                    symbol="X",
                    date=d,
                    open=79 + k,
                    close=80 + k,
                    raw_open=79 + k,
                    raw_close=80 + k,
                    volume=200,
                    trade_status=0,
                    limit_up=0,
                    limit_down=0,
                )
                for k, d in enumerate(days)
            ]
        )
        df, w = evaluate(c, b, days, Empty())
        self.assertTrue(df[df.policy.eq("first")].net20.isna().all())
        self.assertTrue(df[df.policy.eq("ma")].period.eq("future").all())
        self.assertTrue(df[df.policy.eq("ma")].net20.notna().all())
