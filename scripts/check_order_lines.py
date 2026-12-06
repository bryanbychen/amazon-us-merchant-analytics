"""Validate the illustrative order export and print reconciliation totals."""

import argparse
import csv
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

FIELDS = (
    "order_id",
    "line_number",
    "order_date",
    "product_sku",
    "destination_country",
    "currency",
    "quantity",
    "line_subtotal",
)
MAX_INTEGER = 2_147_483_647


def positive_integer(text: str, field: str) -> int:
    if not re.fullmatch(r"[0-9]{1,10}", text):
        raise ValueError(f"{field} must be a positive integer")
    number = int(text)
    if not 1 <= number <= MAX_INTEGER:
        raise ValueError(f"{field} is outside the supported integer range")
    return number


def validate_order_line(row: dict[str, str]) -> tuple[tuple[str, int], str, Decimal]:
    if None in row or any(value is None or not value.strip() for value in row.values()):
        raise ValueError("expected exactly one nonempty value for each column")

    for field in ("order_id", "product_sku"):
        if len(row[field]) > 64 or row[field] != row[field].strip():
            raise ValueError(f"{field} must be at most 64 characters without surrounding spaces")
        if any(ord(character) < 32 or ord(character) == 127 for character in row[field]):
            raise ValueError(f"{field} must not contain control characters")

    order_date = row["order_date"]
    if date.fromisoformat(order_date).isoformat() != order_date:
        raise ValueError("order_date must use YYYY-MM-DD")
    if order_date < "1000-01-01":
        raise ValueError("order_date is outside the supported MySQL date range")
    if not re.fullmatch(r"[A-Z]{2}", row["destination_country"]):
        raise ValueError("destination_country must be two uppercase letters")
    if not re.fullmatch(r"[A-Z]{3}", row["currency"]):
        raise ValueError("currency must be three uppercase letters")
    if not re.fullmatch(r"[0-9]{1,12}\.[0-9]{2}", row["line_subtotal"]):
        raise ValueError("line_subtotal must be nonnegative with two decimal places")

    line_number = positive_integer(row["line_number"], "line_number")
    positive_integer(row["quantity"], "quantity")
    return (row["order_id"], line_number), row["currency"], Decimal(row["line_subtotal"])


def read_order_lines(path: Path) -> Iterator[dict[str, str]]:
    keys: set[tuple[str, int]] = set()
    order_contexts: dict[str, tuple[str, str, str]] = {}

    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source, strict=True)
        if tuple(rows.fieldnames or ()) != FIELDS:
            raise ValueError(f"expected header: {', '.join(FIELDS)}")

        for row in rows:
            try:
                key, currency, _ = validate_order_line(row)
                if key in keys:
                    raise ValueError(f"duplicate order line {key!r}")
                order_context = (row["order_date"], row["destination_country"], currency)
                if order_contexts.setdefault(row["order_id"], order_context) != order_context:
                    raise ValueError("lines of one order must share date, market and currency")
            except ValueError as error:
                raise ValueError(f"CSV line {rows.line_num}: {error}") from error
            keys.add(key)
            yield row

    if not keys:
        raise ValueError("expected at least one order line")


def summarize(path: Path) -> tuple[int, int, dict[str, Decimal]]:
    line_count = 0
    order_ids: set[str] = set()
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for row in read_order_lines(path):
        line_count += 1
        order_ids.add(row["order_id"])
        totals[row["currency"]] += Decimal(row["line_subtotal"])
    return line_count, len(order_ids), dict(totals)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path, help="path to an order-line CSV")
    args = parser.parse_args()

    try:
        line_count, order_count, totals = summarize(args.csv_path)
    except (OSError, ValueError, csv.Error) as error:
        print(f"Input check failed: {error}", file=sys.stderr)
        return 1

    print(f"Order lines: {line_count}")
    print(f"Distinct orders: {order_count}")
    for currency, total in sorted(totals.items()):
        print(f"Merchandise subtotal ({currency}): {total:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
