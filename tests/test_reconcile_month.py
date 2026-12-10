"""Exercise the pre-load check through its command-line entry point."""

import csv
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data/sample/demo_order_lines.csv"
CONTROLS = ROOT / "data/sample/demo_monthly_controls.csv"
ORDER_HEADER = DEMO.read_text(encoding="utf-8").splitlines()[0]
CONTROL_HEADER = CONTROLS.read_text(encoding="utf-8").splitlines()[0]


class ReconciliationCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def fixture(self, name, header, *rows):
        path = self.directory / name
        path.write_text("\n".join((header, *rows)) + "\n", encoding="utf-8-sig")
        return path

    def run_check(self, orders=DEMO, controls=CONTROLS, *options):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/reconcile_month.py"), orders, controls, *options],
            capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    def test_all_demo_months_reconcile(self):
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual(len(rows), 9)
        self.assertEqual({row["status"] for row in rows}, {"match"})
        october = {r["metric"]: r["order_export"] for r in rows if r["month"] == "2026-10"}
        self.assertEqual(october, {"orders": "4", "units": "12", "merchandise_subtotal": "537.50"})

    def test_one_cent_delta_is_localized_and_signed(self):
        controls = self.fixture("control.csv", CONTROL_HEADER, "2026-10,US,USD,4,12,537.51")
        result = self.run_check(DEMO, controls, "--month", "2026-10")
        self.assertEqual(result.returncode, 1, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual(len(rows), 3)
        differences = [(r["metric"], r["difference"]) for r in rows if r["status"] != "match"]
        self.assertEqual(differences, [("merchandise_subtotal", "-0.01")])

    def test_countries_currencies_and_missing_groups_stay_distinct(self):
        orders = self.fixture(
            "orders.csv", ORDER_HEADER,
            "A,1,2026-09-04,X,US,USD,1,0.00", "B,1,2026-09-04,X,CA,USD,1,1.00",
            "C,1,2026-09-04,X,CA,CAD,1,1.00",
        )
        controls = self.fixture(
            "control.csv", CONTROL_HEADER, "2026-09,US,USD,1,1,0.00",
            "2026-09,CA,USD,1,1,1.00", "2026-09,US,CAD,1,1,1.00",
        )
        result = self.run_check(orders, controls)
        self.assertEqual(result.returncode, 1, result.stderr)
        amounts = {(r["destination_country"], r["currency"]): (r["status"], r["difference"])
                   for r in csv.DictReader(io.StringIO(result.stdout)) if r["metric"] == "merchandise_subtotal"}
        self.assertEqual(amounts, {
            ("US", "USD"): ("match", "0.00"), ("CA", "USD"): ("match", "0.00"),
            ("US", "CAD"): ("missing_orders", ""), ("CA", "CAD"): ("missing_control", ""),
        })

    def test_duplicate_or_malformed_control_fails_before_reporting(self):
        line = "2026-10,US,USD,4,12,537.50"
        for rows in [(line, line), (line.replace("537.50", "537.5"),),
                     (line.replace("US,USD", "US"),), (line.replace("2026-10", "2026-13"),), ()]:
            with self.subTest(rows=rows):
                controls = self.fixture("control.csv", CONTROL_HEADER, *rows)
                result = self.run_check(DEMO, controls)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("control", result.stderr)

    def test_unknown_month_cannot_pass_an_empty_comparison(self):
        result = self.run_check(DEMO, CONTROLS, "--month", "2026-01")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no order lines or controls", result.stderr)

    def test_invalid_order_export_reuses_existing_validator(self):
        line = "A,1,2026-09-04,X,US,USD,1,0.00"
        orders = self.fixture("orders.csv", ORDER_HEADER, line, line)
        result = self.run_check(orders, CONTROLS)
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate order line", result.stderr)
        self.assertEqual(result.stdout, "")
