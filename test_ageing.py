import json
import unittest
from pathlib import Path

import pandas as pd

from src.ageing import add_ageing, customer_summary
from src.cleaning import load_and_clean

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SAMPLE = ROOT / "data" / "ar_dummy_invoices_raw_1212.csv"


class AgeingTests(unittest.TestCase):
    def test_status_and_bucket_boundaries(self):
        as_of = pd.Timestamp("2026-12-08")
        frame = pd.DataFrame({
            "due_date": [as_of - pd.Timedelta(days=d) for d in (31, 30, 1, 0, -7, -8, 100)],
            "outstanding_amount": [10.0] * 6 + [0.0],
            "amount_paid": [0.0] * 7, "total_amount": [10.0] * 7, "currency": ["INR"] * 7,
        })
        result = add_ageing(frame, as_of, CONFIG)
        self.assertEqual(list(result["status"]),
                         ["Overdue"] * 3 + ["Due Soon"] * 2 + ["Not Yet Due", "Paid"])
        self.assertEqual(list(result["ageing_bucket"]),
                         ["31-60 days", "1-30 days", "1-30 days"] + ["Not overdue"] * 3 + [""])

    def test_totals_reconcile_on_sample(self):
        invoices, _, raw_rows = load_and_clean(SAMPLE, CONFIG)
        invoices = add_ageing(invoices, pd.Timestamp("2026-12-08"), CONFIG)
        customers = customer_summary(invoices, CONFIG)
        self.assertEqual(raw_rows, 1212)
        self.assertAlmostEqual(customers["outstanding"].sum(), invoices["outstanding_base"].sum(), 2)
        self.assertAlmostEqual(invoices["total_base"].sum(),
                               invoices["collected_base"].sum() + invoices["outstanding_base"].sum(), 1)
        self.assertTrue((invoices["outstanding_amount"] >= 0).all())


if __name__ == "__main__":
    unittest.main()
