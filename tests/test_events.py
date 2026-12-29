from pathlib import Path
import sys
import unittest
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from study import event_panel, prior_performance, paired, group_table, delayed_exit, comparisons

D = pd.bdate_range("2024-01-02", periods=62).strftime("%Y%m%d").tolist()


def stock():
    return pd.DataFrame(
        [
            dict(
                symbol="X",
                name="test",
                date=D[0],
                board_type="创业板",
                period="holdout",
                rating="A",
                first_open=10,
                first_close=12,
                issue_price=6,
                first_gain=1,
                price_ok=True,
                disp_group="low",
                turn_group="mid",
            )
        ]
    )


def quotes():
    return pd.DataFrame(
        [
            dict(
                symbol="X",
                date=d,
                open=5,
                close=6 if i == 0 else 4,
                raw_open=10,
                raw_close=12 if i == 0 else 8,
                volume=100,
                trade_status=0,
                limit_up=0,
                limit_down=0,
            )
            for i, d in enumerate(D)
        ]
    )


class TestEventStudy(unittest.TestCase):
    def test_two_price_bases(self):
        row = event_panel(stock(), quotes(), D).iloc[0]
        self.assertAlmostEqual(row.mark, 4 / 6 - 1)
        self.assertAlmostEqual(row.net, 4 * 0.999 / (5 * 1.001) - 1)
        self.assertEqual((row.drift, row.below_issue, row.double), (1, 0, True))
        self.assertEqual((row.entry_day, row.due), (D[1], D[5]))

    def test_not_mature(self):
        e = event_panel(stock(), quotes(), D[:6])
        self.assertEqual(e.status.tolist(), ["ok", "pending", "pending"])
        self.assertTrue(e.net.iloc[1:].isna().all())

    def test_exit_limit_and_delay(self):
        q = quotes()
        q.loc[20, "limit_down"] = 8.0
        q.loc[21, "trade_status"] = 1
        e = event_panel(stock(), q, D)
        self.assertEqual(e.iloc[1].status, "exit_limit_down")
        self.assertTrue(np.isnan(e.iloc[1].net))
        self.assertTrue(np.isfinite(e.iloc[1].mark))
        self.assertEqual(delayed_exit(e, q, D).iloc[0].sold, D[22])

    def test_no_replacement_after_suspension(self):
        q = quotes().drop(index=[1])
        e = event_panel(stock(), q, D)
        self.assertTrue(e.net.isna().all())
        self.assertEqual(e.due.tolist(), [D[i] for i in [5, 20, 60]])

    def test_open_limit_blocks(self):
        q = quotes()
        q.loc[1, "limit_up"] = 10.0
        e = event_panel(stock(), q, D)
        self.assertTrue((e.status == "entry_limit_up").all())
        self.assertTrue(e.net.isna().all())

    def test_incomplete_path_not_counted(self):
        e = event_panel(stock(), quotes().drop(index=[2]), D)
        self.assertTrue(e.drift.isna().all())
        self.assertTrue(e.net.notna().all())

    def test_frozen_and_updated_panels(self):
        days = pd.bdate_range("2026-12-24", periods=62).strftime("%Y%m%d").tolist()
        q = quotes().assign(date=days)
        c = stock().assign(date=days[0])
        self.assertTrue(event_panel(c, q, days).net.isna().all())
        self.assertEqual(event_panel(c, q, days, freeze=False).net.count(), 3)

    def test_only_matured_priors(self):
        e = event_panel(stock(), quotes(), D)
        c = pd.concat([stock().assign(date=D[i]) for i in (0, 4, 5, 19, 20, 60)], ignore_index=True)
        x = prior_performance(c, e)
        self.assertEqual(x.prior_n5.tolist(), [0, 0, 1, 1, 1, 1])
        self.assertEqual(x.joint_n20.tolist(), [0, 0, 0, 0, 1, 1])
        self.assertEqual(x.prior_n60.tolist(), [0, 0, 0, 0, 0, 1])

    def test_month_pairing_and_gate(self):
        sample = pd.DataFrame(
            dict(
                net=[0.1, -0.1, 0.2, 0],
                rating=["A", "B", "A", "C"],
                date=[D[0], D[0], D[30], D[30]],
                horizon=20,
                price_rule=True,
                win=[1, 0, 1, 0],
            )
        )
        r = paired(sample)
        self.assertAlmostEqual(r["delta"], 0.10)
        self.assertAlmostEqual(r["ci_high"], 0.10)
        self.assertEqual(r["months"], 2)
        self.assertIn("证据不足", comparisons(sample, {})["primary"]["label"])

    def test_no_successful_group(self):
        e = event_panel(stock(), quotes(), D[:1])
        self.assertEqual(paired(e)["reps"], 0)
        g = group_table(e)
        j = g[(g.period == "holdout") & (g.horizon == 20) & (g.axis == "joint")]
        self.assertEqual(len(j), 9)
        self.assertEqual(j.n.sum(), 0)
        self.assertEqual(j.pending.sum(), 1)
        self.assertTrue(j.win.isna().all())
