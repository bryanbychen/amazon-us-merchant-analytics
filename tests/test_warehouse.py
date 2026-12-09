"""Regression tests for reconciliation and complete-snapshot replacement."""

import argparse
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_order_lines import FIELDS, summarize
from sales_report import render_report
from warehouse import REPORT_SQL, load_snapshot, run_mysql

FIXTURES = ROOT / "data" / "sample"
SMALL = FIXTURES / "order_lines.csv"
DEMO = FIXTURES / "demo_order_lines.csv"


def write_rows(path: Path, rows: list[tuple]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        writer.writerows(rows)
    return path


class InputChecks(unittest.TestCase):
    def test_existing_sample_keeps_control_totals(self):
        self.assertEqual(summarize(SMALL), (6, 4, {"USD": Decimal("537.50")}))

    def test_inconsistent_order_context_is_rejected(self):
        rows = [
            ("ORDER", 1, "2026-09-03", "SKU", "US", "USD", 1, "12.25"),
            ("ORDER", 2, "2026-09-03", "SKU", "US", "CAD", 1, "12.25"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rows(Path(tmp) / "inconsistent.csv", rows)
            with self.assertRaisesRegex(ValueError, "must share date, market and currency"):
                summarize(path)


@unittest.skipUnless(os.environ.get("PROJECT_A_TEST_DATABASE"), "requires a dedicated MySQL test database")
class MySQLWarehouse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = os.environ["PROJECT_A_TEST_DATABASE"]
        if not cls.db.startswith("project_a_test_"):
            raise ValueError("Integration tests require a database named project_a_test_*")

    def args(self, path=DEMO):
        option_file = os.environ.get("PROJECT_A_TEST_OPTION_FILE")
        return argparse.Namespace(
            database=self.db,
            host=os.environ.get("PROJECT_A_TEST_HOST", "127.0.0.1"),
            port=int(os.environ.get("PROJECT_A_TEST_PORT", "3306")),
            user=os.environ.get("PROJECT_A_TEST_USER", "analytics"),
            shared_memory_base_name=os.environ.get("PROJECT_A_TEST_SHARED_MEMORY"),
            option_file=Path(option_file) if option_file else None,
            csv_path=path,
        )

    def report_rows(self):
        return [json.loads(line, parse_float=Decimal)
                for line in run_mysql(self.args(), REPORT_SQL).splitlines()]

    def verify_cli(self, month="2026-10", orders=DEMO, controls=FIXTURES / "demo_monthly_controls.csv"):
        args = self.args()
        command = [sys.executable, str(ROOT / "scripts/warehouse.py"), "--database", args.database,
                   "--user", args.user, "--host", args.host, "--port", str(args.port)]
        if args.option_file:
            command.extend(["--option-file", str(args.option_file)])
        if args.shared_memory_base_name:
            command.extend(["--shared-memory-base-name", args.shared_memory_base_name])
        result = subprocess.run(
            [*command, "verify", "--month", month, "--orders", str(orders), "--controls", str(controls)],
            capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        return result, list(csv.DictReader(io.StringIO(result.stdout)))

    def test_verify_compares_month_and_each_sku_and_detects_empty_month(self):
        load_snapshot(self.args())
        result, rows = self.verify_cli("2026-11")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(rows), 15)
        self.assertTrue(all(row["status"] == "match" for row in rows))
        amounts = {r["product_sku"]: r["warehouse"] for r in rows if r["metric"] == "merchandise_subtotal"}
        self.assertEqual(amounts[""], "727.00")
        self.assertEqual(amounts["DEMO-NECKLACE"], "405.00")
        result, rows = self.verify_cli("2025-01")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(rows)

    def test_verify_localizes_misassigned_skus_despite_matching_monthly_totals(self):
        with SMALL.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        rows[0]["product_sku"], rows[1]["product_sku"] = rows[1]["product_sku"], rows[0]["product_sku"]
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rows(Path(tmp) / "swapped.csv", [tuple(r[f] for f in FIELDS) for r in rows])
            load_snapshot(self.args(path))
        result, compared = self.verify_cli()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(all(r["status"] == "match" for r in compared if not r["product_sku"]))
        amounts = {r["product_sku"]: r["difference"] for r in compared
                   if r["metric"] == "merchandise_subtotal" and r["status"] == "mismatch"}
        self.assertEqual(amounts, {"DEMO-EARRING": "-45.00", "DEMO-BRACELET": "45.00"})

    def test_verify_duplicate_sku_in_order_and_one_sided_groups(self):
        sample = [("A", i, "2026-10-05", "P", "US", "USD", 1, "5.00") for i in (1, 2)]
        sample.append(("B", 1, "2026-10-05", "Q", "US", "USD", 1, "0.00"))
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rows(Path(tmp) / "order.csv", sample)
            controls = Path(tmp) / "controls.csv"
            controls.write_text("month,destination_country,currency,orders,units,merchandise_subtotal\n"
                                "2026-10,US,USD,2,3,10.01\n", encoding="utf-8")
            load_snapshot(self.args(path))
            # The reference and the loaded snapshot disagree about the zero-value SKU.
            sample[-1] = ("B", 1, "2026-10-05", "R", "US", "USD", 1, "0.00")
            write_rows(path, sample)
            result, rows = self.verify_cli(orders=path, controls=controls)
        self.assertEqual(result.returncode, 1, result.stderr)
        index = {(r["product_sku"], r["metric"]): r for r in rows}
        self.assertEqual(index["P", "orders"]["warehouse"], "1")
        self.assertEqual(index["P", "orders"]["status"], "match")
        self.assertEqual(index["", "merchandise_subtotal"]["difference"], "-0.01")
        self.assertEqual(index["Q", "merchandise_subtotal"]["status"], "missing_reference")
        self.assertEqual(index["R", "merchandise_subtotal"]["status"], "missing_warehouse")
        self.assertEqual(index["R", "merchandise_subtotal"]["difference"], "")

    def test_reconcile_fact_and_views(self):
        load_snapshot(self.args())
        sql = """
        SELECT COUNT(*), COUNT(DISTINCT order_id), SUM(quantity), SUM(line_subtotal)
        FROM fact_order_line;
        """
        self.assertEqual(run_mysql(self.args(), sql).strip(), "19\t14\t40\t1669.50")
        rows = self.report_rows()
        october = next(row for row in rows if row[:2] == ["monthly", "2026-10-01"])
        self.assertEqual(october[4:], [4, 12, Decimal("537.50"), Decimal("32.72")])
        november = [row for row in rows if row[:2] == ["sku", "2026-11-01"]]
        self.assertEqual(november[0][4:], ["DEMO-NECKLACE", 3, 8, Decimal("405.00"), 1])
        self.assertIn("1,669.50", render_report(rows, synthetic=True))

    def test_rerun_and_smaller_snapshot_remove_stale_rows(self):
        load_snapshot(self.args())
        load_snapshot(self.args(SMALL))
        expected = self.report_rows()
        load_snapshot(self.args(SMALL))
        self.assertEqual(self.report_rows(), expected)
        sql = "SELECT COUNT(*), COUNT(DISTINCT order_date), SUM(line_subtotal) FROM fact_order_line;"
        self.assertEqual(run_mysql(self.args(), sql).strip(), "6\t4\t537.50")
        self.assertEqual(run_mysql(self.args(), "SELECT COUNT(*) FROM dim_product;").strip(), "3")

    def test_validation_and_database_error_preserve_snapshot(self):
        load_snapshot(self.args(SMALL))
        expected = self.report_rows()
        row = ("ORDER", 1, "2026-10-03", "SKU", "US", "USD", 1, "12.25")
        with tempfile.TemporaryDirectory() as tmp:
            path = write_rows(Path(tmp) / "duplicate.csv", [row, row])
            with self.assertRaisesRegex(ValueError, "duplicate order line"):
                load_snapshot(self.args(path))
        self.assertEqual(self.report_rows(), expected)

        trigger = """
        CREATE TRIGGER reject_test_insert BEFORE INSERT ON fact_order_line
        FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Test-driven rollback';
        """
        run_mysql(self.args(), trigger)
        try:
            with self.assertRaisesRegex(RuntimeError, "Test-driven rollback"):
                load_snapshot(self.args(DEMO))
            self.assertEqual(self.report_rows(), expected)
        finally:
            run_mysql(self.args(), "DROP TRIGGER IF EXISTS reject_test_insert;")

    def test_month_gaps_zero_baseline_ties_and_currency_separation(self):
        rows = [
            ("JAN", 1, "2026-01-01", "SKU", "US", "USD", 1, "0.00"),
            ("FEB", 1, "2026-02-01", "SKU", "US", "USD", 1, "12.00"),
            ("APR", 1, "2026-04-01", "饰品<&'尺", "US", "USD", 1, "10.00"),
            ("APR", 2, "2026-04-01", "SKU", "US", "USD", 1, "10.00"),
            ("APR-CAD", 1, "2026-04-01", "SKU", "US", "CAD", 1, "6.50"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            load_snapshot(self.args(write_rows(Path(tmp) / "edge.csv", rows)))
        output = self.report_rows()
        monthly = {(row[1], row[3]): row[4:] for row in output if row[0] == "monthly"}
        self.assertIsNone(monthly["2026-02-01", "USD"][-1])
        self.assertEqual(monthly["2026-04-01", "USD"], [1, 2, Decimal("20.00"), None])
        self.assertEqual(monthly["2026-04-01", "CAD"], [1, 1, Decimal("6.50"), None])
        ranks = [row[-1] for row in output if row[:4] == ["sku", "2026-04-01", "US", "USD"]]
        self.assertEqual(ranks, [1, 1])
        self.assertIn("饰品&lt;&amp;&#x27;尺", render_report(output, synthetic=True))

    def test_concurrent_writers_leave_one_complete_snapshot(self):
        load_snapshot(self.args())
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda path: load_snapshot(self.args(path)), [SMALL, DEMO]))
        sql = "SELECT COUNT(*), SUM(line_subtotal) FROM fact_order_line;"
        self.assertIn(run_mysql(self.args(), sql).strip(), {"6\t537.50", "19\t1669.50"})


if __name__ == "__main__":
    unittest.main()
