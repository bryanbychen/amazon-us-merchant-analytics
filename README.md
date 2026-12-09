# Cross-border Business Analytics & Data Warehouse

A sales analytics prototype for an Amazon US fashion-accessories seller. It answers two questions: how are orders and merchandise sales trending, and which SKUs account for the most sales? The demo uses synthetic order lines. Company exports, metric approval and pilot results are pending.

[Open the sample report](docs/demo.html) · [Source discovery and acceptance criteria](docs/source-discovery.md) · [企业取数说明与进度记录](docs/pilot-intake-zh.md)

## Architecture

```mermaid
flowchart LR
    source["Order-line CSV"] --> etl["Python validation and load"]
    etl --> warehouse["MySQL star schema"]
    warehouse --> views["Monthly sales and SKU views"]
    views --> report["Offline HTML report"]
```

The fact table has **one row per order line**, keyed by `(order_id, line_number)` for a single source. It joins to date, product and destination-market dimensions. Python validates the complete CSV before writing. MySQL replaces the whole snapshot in one InnoDB transaction. A control-row lock serializes writes, and the HTML export reads both views within a single consistent snapshot.

## Run the demo

Requirements: Python 3.14, a running MySQL 8.0 server, and the MySQL command-line client on `PATH`. The Python code uses the standard library. Create a dedicated empty database named `project_a_demo` and give the database account permissions on that schema, including table creation, view creation and replacement, and reads and writes. Store connection credentials in a private MySQL client option file with a `[client]` section, outside Git.

From the repository root:

```bash
python scripts/check_order_lines.py data/sample/demo_order_lines.csv
python scripts/warehouse.py --database project_a_demo --user analytics --option-file /path/to/client.cnf load data/sample/demo_order_lines.csv
python scripts/warehouse.py --database project_a_demo --user analytics --option-file /path/to/client.cnf report --output data/demo-report.html --synthetic
```

Open `data/demo-report.html` in a browser. Use `--host` and `--port` for a different TCP endpoint. On Windows, `--shared-memory-base-name NAME` selects local shared memory when the MySQL server was configured for that transport.

**Use a complete export for each load.** A successful load replaces all previously loaded orders and dimensions. Use a separate database for company data. Keep private inputs and generated reports out of Git. Only the named synthetic fixtures under `data/sample/` are tracked.

## Reconcile a closed month before loading

An operator supplies a control report for the same account, business dates, order statuses, destination and currency as the mapped order export. Enter one row per business month, destination country and currency using the header in [the synthetic control sheet](data/sample/demo_monthly_controls.csv). Take the reference figures from the operator's existing report. Recomputing both sides from the order file would only test internal arithmetic.

```bash
python scripts/reconcile_month.py data/sample/demo_order_lines.csv data/sample/demo_monthly_controls.csv --month 2026-10
```

The command runs locally with the Python standard library and never writes to the warehouse. It counts distinct orders, sums units and compares merchandise subtotals to the cent. Its CSV output includes the control, observed value, signed difference (order export minus control) and status. To save it, redirect stdout to a private file under `data/`. Omit `--month` to compare every group in either file. Input validation covers both complete files even when one month is selected.

Exit code `0` means all three metrics match in every compared group, `1` identifies differences or one-sided groups, and `2` indicates invalid input or a month absent from both files. A missing group has a blank difference and requires review, even if the other side records zero.

## Verify the loaded month and its SKU breakdown

After loading the complete snapshot, run the following command with the same database connection options as the loader.

```bash
python scripts/warehouse.py --database project_a_demo --user analytics --option-file /path/to/client.cnf verify --month 2026-11 --orders data/sample/demo_order_lines.csv --controls data/sample/demo_monthly_controls.csv
```

The command reads both sales views and writes a UTF-8 CSV to standard output. Each row shows the reference value, warehouse value, signed difference (warehouse minus reference) and status for one metric.

| Comparison | Reference | Question it answers |
| --- | --- | --- |
| Month, destination and currency | Operator's independently prepared monthly control | Does the warehouse reproduce the seller's reported orders, units and merchandise amount? |
| Same group, broken down by SKU | All matching lines in the mapped order export, aggregated separately in Python | Did the warehouse assign the orders, units and amounts to the same products as the export? |

An order appears once in each SKU group it contains. A multi-SKU order counts once in the monthly total. A SKU mapping error already present in the input requires a spot check against the original seller report. For company work, use the agreed account, time zone, order statuses and amount definition on both sides. Exit codes are `0` for a full match, `1` for differences or one-sided groups, and `2` for input or execution errors.

## Data contract and metrics

| Field | Meaning |
| --- | --- |
| `order_id`, `line_number` | Order identifier and positive line number unique within that order |
| `order_date` | Business date in `YYYY-MM-DD` |
| `product_sku` | Source SKU identifier |
| `destination_country`, `currency` | Uppercase two-letter destination and three-letter transaction currency codes |
| `quantity` | Positive integer units on the line |
| `line_subtotal` | Nonnegative merchandise amount with two decimals, before shipping, tax and refunds |

Lines for one order must share the same business date, destination and currency. The header is project-defined. Amazon and company source mappings, discounts, order status rules and time zone require confirmation. Market labels represent destination country.

| Metric | Calculation |
| --- | --- |
| Orders | Distinct order IDs in the month, market and currency. SKU-level counts can overlap across SKUs. |
| Units | Sum of line quantities. |
| Merchandise subtotal | Sum of line subtotals, grouped by currency. |
| Month-over-month change | Percentage change against the immediately preceding calendar month in the same market and currency. A missing or zero baseline yields a blank. |
| SKU rank | Dense rank by monthly merchandise subtotal within market and currency. Tied SKUs share a rank. |

## Verified demo results

The three-month fixture reconciled to **19 lines**, **14 orders**, **40 units** and **USD 1,669.50** in MySQL 8.0.43 using Python 3.14.9. The synthetic November example gives the necklace SKU USD 405.00 of merchandise sales. It ranks first for that month and illustrates how a category manager can identify the SKUs contributing most to the month's sales.

```bash
python -m unittest discover -s tests -v
```

On December 9, 2026, all 16 tests passed on Windows with Python 3.14.9 and a freshly initialized MySQL 8.0.43 instance. The full demo loaded the September–November fixture, generated the offline report and matched all 42 month-level and SKU-level checks. In a separate test, swapping two October SKUs preserved the USD 537.50 monthly total. The check reported USD −45.00 for earrings and USD +45.00 for bracelets.

For the full suite, set `PROJECT_A_TEST_DATABASE` to a disposable database named `project_a_test_*`, and provide `PROJECT_A_TEST_USER` and `PROJECT_A_TEST_OPTION_FILE` as needed. Optional connection settings are `PROJECT_A_TEST_HOST`, `PROJECT_A_TEST_PORT` and `PROJECT_A_TEST_SHARED_MEMORY`. The account needs permission to create a test trigger in that schema. The tests replace data in the designated test database.

## Known limits and next milestone

The prototype uses full replacement for small extracts and retains only the latest snapshot. The HTML report reads the MySQL sales views and works offline. Power BI and Docker packaging are planned for the portfolio release.

The next milestone is an authorized source export, followed by column mapping and reconciliation with the company's existing reports. Net sales and contribution margin require matched refunds, fees and cost data. Customer, inventory and cross-channel analysis depend on additional sources.
