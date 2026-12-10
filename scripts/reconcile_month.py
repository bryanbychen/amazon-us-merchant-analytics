"""Compare validated order lines with an operator's monthly control totals before loading."""

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from check_order_lines import read_order_lines

KEY_FIELDS = ("month", "destination_country", "currency")
METRICS = ("orders", "units", "merchandise_subtotal")
REPORT_FIELDS = (*KEY_FIELDS, "metric", "control", "order_export", "difference", "status")
type Group = tuple[str, str, str]
type SKUGroup = tuple[str, str, str, str]


@dataclass
class Totals:
    orders: int = 0
    units: int = 0
    merchandise_subtotal: Decimal = Decimal("0.00")


def valid_month(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", value):
        raise ValueError("expected a business month in YYYY-MM format (years 1000–9999)")
    return value


def read_controls(path: Path) -> dict[Group, Totals]:
    controls = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if tuple(reader.fieldnames or ()) != (*KEY_FIELDS, *METRICS):
            raise ValueError(f"expected control header: {', '.join((*KEY_FIELDS, *METRICS))}")
        for row in reader:
            try:
                if None in row or any(not value for value in row.values()):
                    raise ValueError("expected one value per field")
                month, market, currency = (row[field] for field in KEY_FIELDS)
                key = (valid_month(month), market, currency)
                if not re.fullmatch("[A-Z]{2}", market) or not re.fullmatch("[A-Z]{3}", currency):
                    raise ValueError("expected uppercase country and currency codes")
                if key in controls:
                    raise ValueError(f"duplicate control group {key}")
                if not all(re.fullmatch(r"[0-9]+", row[field]) for field in ("orders", "units")):
                    raise ValueError("orders and units must be nonnegative whole numbers")
                if not re.fullmatch(r"[0-9]+\.[0-9]{2}", row["merchandise_subtotal"]):
                    raise ValueError("merchandise_subtotal must be nonnegative with two decimals")
                controls[key] = Totals(int(row["orders"]), int(row["units"]),
                                       Decimal(row["merchandise_subtotal"]))
            except ValueError as error:
                raise ValueError(f"control CSV line {reader.line_num}: {error}") from error
    if not controls:
        raise ValueError("expected at least one monthly control row")
    return controls


def order_totals(path: Path) -> dict[Group, Totals]:
    groups = defaultdict(Totals)
    seen_orders = set()
    for row in read_order_lines(path):
        key = (row["order_date"][:7], row["destination_country"], row["currency"])
        totals = groups[key]
        # The shared validator enforces a single date, country and currency per order.
        if row["order_id"] not in seen_orders:
            totals.orders += 1
            seen_orders.add(row["order_id"])
        totals.units += int(row["quantity"])
        totals.merchandise_subtotal += Decimal(row["line_subtotal"])
    return dict(groups)


def compare[K: (Group, SKUGroup)](
    actual: dict[K, Totals], controls: dict[K, Totals], month: str | None,
    *, missing_actual: str = "missing_orders", missing_reference: str = "missing_control",
):
    keys = sorted(key for key in actual.keys() | controls.keys() if month is None or key[0] == month)
    if not keys:
        raise ValueError(f"no order lines or controls for {month}")
    for key in keys:
        for metric in METRICS:
            observed = getattr(actual[key], metric) if key in actual else None
            expected = getattr(controls[key], metric) if key in controls else None
            difference = None
            if observed is None:
                status = missing_actual
            elif expected is None:
                status = missing_reference
            else:
                difference = observed - expected
                status = "match" if difference == 0 else "mismatch"
            yield (*key, metric, expected, observed, difference, status)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order_lines", type=Path, help="complete project-format order-line CSV")
    parser.add_argument("controls", type=Path, help="monthly totals from the operator's report")
    parser.add_argument("--month", help="limit the comparison to one YYYY-MM business month")
    args = parser.parse_args()
    try:
        month = valid_month(args.month) if args.month is not None else None
        rows = list(compare(order_totals(args.order_lines), read_controls(args.controls), month))
    except (ValueError, OSError, csv.Error) as error:
        print(f"Reconciliation input error: {error}", file=sys.stderr)
        return 2

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(REPORT_FIELDS)
    writer.writerows(rows)
    return int(any(row[-1] != "match" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
