# Cross-border Business Analytics & Data Warehouse

An analytics project for a cross-border seller of fashion accessories on the Amazon US marketplace. The goal is to turn order exports into a warehouse for tracking sales trends and SKU performance. Profitability analysis depends on access to linked costs, fees, and adjustments.

## Current status

This is the initial project scaffold. The repository includes synthetic order lines for the Amazon US scenario, a Python input check, and draft MySQL 8 warehouse DDL. The fixture uses a project-defined CSV header. Source mapping and metric definitions are provisional until the company export can be reviewed. The warehouse load, analytical queries, and Power BI report are planned. Docker Compose is planned for the portfolio release.

## Architecture

| Layer | Role | Status |
| --- | --- | --- |
| CSV | Illustrative order-line export | Included with synthetic data |
| Python | Check input structure and calculate control totals | Runnable |
| MySQL 8 | Store order lines with date, product, and destination dimensions | Draft DDL |
| SQL and Power BI | Calculate metrics and present operating trends | Planned |

The proposed fact grain is **one row per order line**, identified by `(order_id, line_number)` within the illustrative export. A multi-line order contributes multiple fact rows. Order counts must use distinct order IDs within the reporting slice. Cross-channel order identifiers will be reviewed before production loading.

## Run the input check

Run this command from the repository root with Python 3.10 or later. The script uses the Python standard library.

```bash
python scripts/check_order_lines.py data/sample/order_lines.csv
```

Expected output for the included file:

```text
Order lines: 6
Distinct orders: 4
Merchandise subtotal (USD): 537.50
```

## Illustrative data contract

| Field | Meaning |
| --- | --- |
| `order_id`, `line_number` | Order identifier and positive line number within the order |
| `order_date` | Order date in `YYYY-MM-DD` format |
| `product_sku` | Product identifier in the export |
| `destination_country` | Two uppercase letters for the destination, `US` in the included sample |
| `currency` | Three uppercase letters for the transaction currency, `USD` in the included sample |
| `quantity` | Positive whole number of units |
| `line_subtotal` | Illustrative merchandise subtotal for the line, in the order currency, before shipping, tax, and refunds |

Report currency totals separately until a verified exchange-rate policy is available. The checker validates the shape of country and currency codes. Confirmed code lists, monetary precision, discounts, cancellations, and refunds belong in the source-to-target mapping after the export review.

## Verification and next milestone

The included sample was checked with Python 3.14.9. A duplicate-line trial returned a nonzero exit status. The MySQL DDL is a design draft and awaits execution against a MySQL 8 server.

The next milestone is to load the synthetic orders into MySQL and reconcile a SQL summary of units and merchandise subtotals by SKU. The real export can then be mapped against the draft schema. Company data stays outside the repository unless approved for release. Paths under `data/` are ignored apart from the synthetic fixture listed below.

## Repository contents

- [`data/sample/order_lines.csv`](data/sample/order_lines.csv) — synthetic order lines.
- [`scripts/check_order_lines.py`](scripts/check_order_lines.py) — input check and per-currency control totals.
- [`sql/001_create_warehouse.sql`](sql/001_create_warehouse.sql) — draft order-line star schema.
