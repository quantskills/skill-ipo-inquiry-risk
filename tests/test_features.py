import sys
from pathlib import Path
import unittest
import json
import tempfile
from datetime import datetime
from types import SimpleNamespace
import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from domestic import aggregate_bid, normalize, QualityError, Source, safe_call, sha
from ratings import distributions, dated_join, features, fit, evaluate_row
from run import date_arg, symbol_arg, unpack_checks
from reporting import ticket


def base_row(**kw):
    return SimpleNamespace(
        **dict(
            dict(
                issue="",
                dispersion=0.01,
                turnover=0.30,
                subscription=300,
                managers=100,
                support=0.75,
                first_open=10.0,
                first_close=11.0,
                issue_price=9.0,
            ),
            **kw,
        )
    )


MODEL = {
    "n": 3,
    "dispersion": [0.01, 0.03],
    "turnover": [0.3, 0.6],
    "subscription": [100, 200, 300],
    "managers": [10, 20, 100],
}


def tables():
    x = dict(symbol="600123.SH", date="20241210")
    return {
        "listing": pd.DataFrame([{**x, "name": "Example", "issue_price": 10.0, "board_type": "主板"}]),
        "first": pd.DataFrame([{**x, "open": 12.0, "close": 11.0, "turnover": 0.5}]),
        "bid": pd.DataFrame(
            [
                {
                    **x,
                    "date": "20241130",
                    "bid_rows": 20,
                    "valid_quotes": 20,
                    "managers": 20,
                    "medians": json.dumps(list(range(1, 21))),
                }
            ]
        ),
        "stat": pd.DataFrame(
            [
                dict(
                    **{**x, "date": "20241203"},
                    investor_type=k,
                    offline_apply_shares=a,
                    offline_issued_shares=b,
                    apply_ratio=r,
                    offline_place_ratio=rr,
                )
                for k, a, b, r, rr in [("1", 300, 1, 30, 10), ("2", 700, 9, 70, 90)]
            ]
        ),
    }


class TestRatings(unittest.TestCase):
    def test_product_median_and_mask(self):
        raw = pd.DataFrame(
            dict(
                symbol=["x"] * 7,
                date=["20241201"] * 7,
                investor_name=["A", "A", "A", "B", " B ", None, "D"],
                bid_price=[1, 1, 10, 3, 5, 30, 0],
            )
        )
        f = aggregate_bid(raw)
        self.assertEqual(json.loads(f.medians.iloc[0]), [1, 4])
        self.assertEqual(f.valid_quotes.iloc[0], 5)
        self.assertNotIn("investor_name", f)

    def test_subscription_and_iqr(self):
        r = features(tables()).iloc[0]
        self.assertAlmostEqual(r.subscription, 100)
        self.assertAlmostEqual(r.dispersion, 9.5 / 10.5)
        self.assertAlmostEqual(r.support, 0.55)

    def test_no_incomplete_or_duplicate_stat(self):
        t = tables()
        t["stat"] = t["stat"].iloc[:1]
        self.assertTrue(pd.isna(features(t).iloc[0].subscription))
        f = distributions(pd.concat([t["stat"], t["stat"]]))
        self.assertIn("重复", f.stat_issue.iloc[0])

    def test_asof_restatement(self):
        t = tables()
        t["bid"] = pd.concat([t["bid"], t["bid"].assign(date="20241211", managers=1000)])
        self.assertEqual(features(t).iloc[0].managers, 20)
        t["stat"]["date"] = "20241211"
        self.assertIn("缺少", features(t).iloc[0].issue)

    def test_lookback_90_days(self):
        t = tables()
        t["bid"]["date"] = "20240910"
        self.assertIn("缺少", features(t).iloc[0].issue)
        t["bid"]["date"] = "20240911"
        self.assertEqual(features(t).iloc[0].issue, "")

    def test_missing_and_wrong_scale(self):
        t = tables()
        t["first"]["turnover"] = 50.0
        self.assertIn("换手", features(t).iloc[0].issue)
        t["first"] = t["first"].iloc[:0]
        self.assertIn("首日", features(t).iloc[0].issue)
        t["listing"]["date"] = "20230101"
        self.assertIn("旧制度", features(t).iloc[0].issue)

    def test_boundary_and_heat(self):
        r = evaluate_row(base_row(), MODEL)
        self.assertEqual(r[0], "A")
        self.assertEqual(r[2:5], ["low", "low", 95])
        self.assertEqual(evaluate_row(base_row(turnover=0.601), MODEL)[0], "B")
        self.assertEqual(evaluate_row(base_row(turnover=0.61, dispersion=0.04), MODEL)[0], "C")
        self.assertEqual(evaluate_row(base_row(dispersion=0.03, turnover=0.6), MODEL)[0], "A")

    def test_break_and_intraday_veto(self):
        self.assertEqual(evaluate_row(base_row(first_open=9, first_close=8.99), MODEL)[0], "C")
        self.assertEqual(evaluate_row(base_row(first_close=9.0), MODEL)[0], "C")
        self.assertEqual(evaluate_row(base_row(first_close=9.01), MODEL)[0], "A")

    def test_excluded_not_low(self):
        r = evaluate_row(base_row(issue="无配售"), MODEL)
        self.assertEqual(r[0], "X")
        self.assertTrue(np.isnan(r[4]))

    def test_training_only(self):
        rows = pd.DataFrame([vars(base_row()) for _ in range(100)]).assign(date="20230101")
        late = rows.assign(date="20240102", managers=9000, dispersion=0.99)
        self.assertEqual(fit(rows), fit(pd.concat([rows, late])))
        with self.assertRaises(QualityError):
            fit(rows.iloc[1:])

    def test_cache_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = tables()["listing"]
            src = Source(tmp)
            src.api = SimpleNamespace(get_stock_ipo_listing=lambda **_: raw)
            src.ver = "1.0.7"
            src.get("listing", "20241201", "20241231")
            path = next(Path(tmp).rglob("*.csv.gz"))
            path.write_bytes(b"corrupt")
            with self.assertRaises(QualityError):
                Source(tmp, offline=True).get("listing", "20241201", "20241231")

    def test_dates_and_input(self):
        t = datetime(2026, 12, 28, 17)
        self.assertEqual(date_arg("", t), "20261227")
        self.assertEqual(symbol_arg("688815"), "688815.SH")
        with self.assertRaises(QualityError):
            date_arg("2026-12-28", t)
        with self.assertRaises(QualityError):
            symbol_arg("600123.SH; exit")
        with self.assertRaises(QualityError):
            unpack_checks({"input_sha256": "altered", "calls": []})

    def test_html_escape(self):
        h = ticket(
            dict(
                rating="X",
                name="<script>",
                reason="<a>",
                timing="—",
                date="20241011",
                symbol="600001.SH",
            ),
            0,
        )
        self.assertNotIn("<script>", h)

    def test_sdk_errors_are_scrubbed(self):
        def init_token():
            raise ValueError("sensitive_example 500009")

        with self.assertRaises(QualityError) as caught:
            safe_call(init_token)
        self.assertNotIn("sensitive_example", str(caught.exception))
        self.assertIn("500009", str(caught.exception))

    def test_unexpected_response(self):
        with self.assertRaises(QualityError):
            normalize("first", tables()["first"], "20240101", "20240401")
        with self.assertRaises(QualityError):
            normalize("stat", None, "20240101", "20240401")
