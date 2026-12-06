# Cross-border Business Analytics & Data Warehouse

A sales analytics prototype for an Amazon US fashion-accessories seller. It answers two questions: how are orders and merchandise sales trending, and which SKUs account for the most sales? The demo uses synthetic order lines. Company exports, metric approval and pilot results are pending.

[Open the sample report](docs/demo.html) · [Source discovery and acceptance criteria](docs/source-discovery.md)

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

**Use a complete export for each load.** A successful load replaces all previously loaded orders and dimensions. Use a separate database for company data. Keep private inputs and generated reports out of Git. Files under `data/` are ignored, except for the two tracked synthetic fixtures.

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

Seven checks passed against the isolated MySQL instance. For all checks, set `PROJECT_A_TEST_DATABASE` to a disposable database named `project_a_test_*`, and provide `PROJECT_A_TEST_USER` and `PROJECT_A_TEST_OPTION_FILE` as needed. Optional connection settings are `PROJECT_A_TEST_HOST`, `PROJECT_A_TEST_PORT` and `PROJECT_A_TEST_SHARED_MEMORY`. The account needs permission to create a test trigger in that schema. The tests replace data in the designated test database. Without it, the CSV checks run and the MySQL checks are skipped.

## Known limits and next milestone

The prototype uses full replacement for small extracts and retains only the latest snapshot. The HTML report reads the MySQL sales views and works offline. Power BI and Docker packaging are planned for the portfolio release.

The next milestone is an authorized source export, followed by column mapping and reconciliation with the company's existing reports. Net sales and contribution margin require matched refunds, fees and cost data. Customer, inventory and cross-channel analysis depend on additional sources.
