"""Load a complete order-line snapshot into MySQL 8 and render its sales report."""

import argparse
import csv
import json
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from itertools import batched
from pathlib import Path

from check_order_lines import FIELDS, read_order_lines
from reconcile_month import SKUGroup, Totals, compare, read_controls, valid_month
from sales_report import render_report

ROOT = Path(__file__).resolve().parents[1]
REPORT_SQL = """
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;
SELECT JSON_ARRAY('monthly', month_start, market, currency, orders, units,
                  merchandise_subtotal, merchandise_mom_pct)
FROM v_monthly_sales
ORDER BY market, currency, month_start;
SELECT JSON_ARRAY('sku', month_start, market, currency, product_sku, orders,
                  units, merchandise_subtotal, merchandise_rank)
FROM v_monthly_sku_sales
ORDER BY market, currency, month_start, merchandise_rank, product_sku;
COMMIT;
"""


def run_mysql(args: argparse.Namespace, sql: str) -> str:
    command = ["mysql"]
    if args.option_file:
        command.append(f"--defaults-extra-file={args.option_file.resolve()}")
    if args.shared_memory_base_name:
        command.extend([
            "--protocol=MEMORY", f"--shared-memory-base-name={args.shared_memory_base_name}"
        ])
    else:
        command.extend(["--protocol=TCP", f"--host={args.host}", f"--port={args.port}"])
    command.extend([
        f"--user={args.user}", f"--database={args.database}", "--connect-timeout=10",
        "--default-character-set=utf8mb4", "--batch", "--raw", "--skip-column-names",
        "--binary-mode", "--skip-force",
    ])
    result = subprocess.run(
        command, input=sql, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"mysql exited with code {result.returncode}")
    return result.stdout


def sql_tuple(values: tuple[str, ...]) -> str:
    # Hex literals keep CSV text separate from SQL syntax on every platform.
    columns = [f"CONVERT(X'{value.encode('utf-8').hex()}' USING utf8mb4)" for value in values]
    return "(" + ", ".join(columns) + ")"


def inserts(table: str, columns: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> list[str]:
    statements = []
    for batch in batched(rows, 500):
        values = ",\n".join(sql_tuple(row) for row in batch)
        statements.append(f"INSERT INTO {table} ({', '.join(columns)}) VALUES\n{values};")
    return statements


def load_snapshot(args: argparse.Namespace) -> None:
    rows = list(read_order_lines(args.csv_path))
    statements = [
        "SET SESSION sql_mode = 'STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION';",
        "START TRANSACTION;",
        "UPDATE warehouse_snapshot SET loaded_at = CURRENT_TIMESTAMP(6) WHERE snapshot_id = 1;",
        "DELETE FROM fact_order_line;",
        "DELETE FROM dim_date;",
        "DELETE FROM dim_product;",
        "DELETE FROM dim_market;",
    ]
    dimensions = [
        ("dim_date", "date_key", "order_date"),
        ("dim_product", "product_sku", "product_sku"),
        ("dim_market", "country_code", "destination_country"),
    ]
    for table, column, field in dimensions:
        values = sorted({(row[field],) for row in rows})
        statements.extend(inserts(table, (column,), values))
    facts = (tuple(row[field] for field in FIELDS) for row in rows)
    statements.extend(inserts("fact_order_line", FIELDS, facts))
    statements.append("COMMIT;")

    schema = (ROOT / "sql" / "001_create_warehouse.sql").read_text(encoding="utf-8")
    views = (ROOT / "sql" / "002_sales_views.sql").read_text(encoding="utf-8")
    run_mysql(args, schema + "\n" + views)
    run_mysql(args, "\n".join(statements) + "\n")
    print(f"Loaded full snapshot of {len(rows):,} order lines.")


def write_report(args: argparse.Namespace) -> None:
    rows = [json.loads(line, parse_float=Decimal) for line in run_mysql(args, REPORT_SQL).splitlines()
            if line]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_report(rows, args.synthetic), encoding="utf-8")
    print(f"Wrote sales report to {args.output}")


def verify_month(args: argparse.Namespace) -> int:
    month = valid_month(args.month)
    # An empty SKU denotes the monthly total. The order validator rejects empty SKUs.
    reference: dict[SKUGroup, Totals] = {
        (*key, ""): value for key, value in read_controls(args.controls).items() if key[0] == month
    }
    sku_totals = defaultdict(Totals)
    sku_orders = set()
    for row in read_order_lines(args.orders):
        if row["order_date"][:7] != month:
            continue
        key = (month, row["destination_country"], row["currency"], row["product_sku"])
        totals = sku_totals[key]
        order_key = (key, row["order_id"])
        if order_key not in sku_orders:
            totals.orders += 1
            sku_orders.add(order_key)
        totals.units += int(row["quantity"])
        totals.merchandise_subtotal += Decimal(row["line_subtotal"])
    reference.update(sku_totals)

    # valid_month restricts the interpolated value to an exact YYYY-MM literal.
    sql = f"""
        SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
        START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;
        SELECT JSON_ARRAY(market, currency, '', orders, units, CAST(merchandise_subtotal AS CHAR))
        FROM v_monthly_sales WHERE month_start = '{month}-01'
        UNION ALL
        SELECT JSON_ARRAY(market, currency, product_sku, orders, units, CAST(merchandise_subtotal AS CHAR))
        FROM v_monthly_sku_sales WHERE month_start = '{month}-01';
        COMMIT;
    """
    warehouse = {}
    for line in run_mysql(args, sql).split("\n"):
        if not line:
            continue
        market, currency, sku, orders, units, subtotal = json.loads(line, parse_float=Decimal)
        warehouse[(month, market, currency, sku)] = Totals(int(orders), int(units), Decimal(subtotal))

    results = list(compare(warehouse, reference, month, missing_actual="missing_warehouse",
                           missing_reference="missing_reference"))
    sys.stdout.reconfigure(encoding="utf-8")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("month", "destination_country", "currency", "product_sku", "reference_source",
                     "metric", "reference", "warehouse", "difference", "status"))
    for period, market, currency, sku, metric, expected, observed, delta, status in results:
        source = "order_export" if sku else "monthly_control"
        writer.writerow((period, market, currency, sku, source, metric, expected, observed, delta, status))
    return int(any(row[-1] != "match" for row in results))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, help="dedicated project database")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3306)
    parser.add_argument("--shared-memory-base-name", help="use MySQL shared memory on Windows")
    parser.add_argument("--user", default="analytics")
    parser.add_argument("--option-file", type=Path, help="MySQL client option file for credentials")
    commands = parser.add_subparsers(dest="command", required=True)
    load_cmd = commands.add_parser("load", help="replace the warehouse with a complete snapshot")
    load_cmd.add_argument("csv_path", type=Path)
    report_cmd = commands.add_parser("report", help="write a standalone HTML sales report")
    report_cmd.add_argument("--output", required=True, type=Path)
    report_cmd.add_argument("--synthetic", action="store_true", help="label the report as synthetic")
    verify_cmd = commands.add_parser("verify", help="check warehouse views against source totals")
    verify_cmd.add_argument("--month", required=True, help="closed business month in YYYY-MM format")
    verify_cmd.add_argument("--orders", required=True, type=Path, help="validated-format order-line export")
    verify_cmd.add_argument("--controls", required=True, type=Path, help="independent monthly control CSV")
    args = parser.parse_args()

    try:
        if args.command == "load":
            load_snapshot(args)
        elif args.command == "verify":
            return verify_month(args)
        else:
            write_report(args)
    except (OSError, ValueError, csv.Error, RuntimeError) as error:
        print(f"Warehouse {args.command} failed: {error}", file=sys.stderr)
        return 2 if args.command == "verify" else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
