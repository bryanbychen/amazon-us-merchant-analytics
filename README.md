# Cross-border Business Analytics & Data Warehouse

A monthly operating review for a fashion-accessories seller on Amazon US. The owner can see which variants carry shipment volume, which refunds deserve investigation, and how much the platform charged. Every period includes a reconciliation back to the order and payment exports.

![Synthetic merchant review](docs/account-demo.png)

**Try the portfolio demo.** Download [account-demo.html](docs/account-demo.html) and open it in a browser. Choose a month, search a SKU, sort by refund dollars, then expand the reconciliation details. The demo is self-contained and uses fictional orders and products. The operating interface is in Chinese for the store team.

## How the review works

| Stage | Implementation | Grain or output |
| --- | --- | --- |
| Extract | Python CSV and TSV readers | Multiple non-overlapping All Orders reports and one unified transaction statement from a single US account |
| Validate | Decimal-to-cent conversion, item identity checks, Pacific business dates | Every ledger row's fifteen monetary components must add to its posted total |
| Load | MySQL 8, InnoDB, full snapshot replacement | Separate order-line and posting facts share product and date dimensions |
| Analyze | SQL views, CTEs, window ranking, existence joins | Monthly and full-period units, refunds, fees and reconciliation exceptions |
| Deliver | One offline HTML file | Filterable SKU table, fee breakdown, original transaction line references and order-side exceptions |

One order and SKU can have multiple items or postings. Sales and refunds are aggregated at their respective grains before combining SKU totals. An existence check across the **entire loaded window** links postings to order keys. Membership across the window allows a February refund to match a January order.

## Reproduce the synthetic review

Requirements are Python 3.12+ with IANA time-zone data, MySQL Server 8.0, and the MySQL CLI on PATH. On Windows, install the timezone package with `python -m pip install tzdata`. Run commands from the repository root. Create a dedicated database and use a MySQL account with table/view DDL, read and write access in that database.

```sql
CREATE DATABASE merchant_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
```

Store credentials in a private MySQL client option file with a `[client]` section. Use a path outside the repository. Replace the file path and account name in these examples.

```sh
python scripts/amazon_review.py --database merchant_demo --user analytics --option-file /path/to/client.cnf --demo --output data/demo-review.html
```

The demo deterministically creates two source exports, builds the database, validates results, and writes the dashboard. Its control totals are **54 order lines, 57 Amazon.com shipped units, 61 postings, $731.00 posted merchandise sales, $117.00 refunded merchandise, and $186.00 advertising expense**.

## Refresh a private account

Create a separate dedicated database, for example `merchant_internal`. Use native tab-delimited order files and one USD statement that includes posted date, release status and the supported US fee columns. Each run replaces the complete `amz_*` data snapshot in the selected schema. Supply the full intended window on every refresh.

```sh
python scripts/amazon_review.py --database merchant_internal --user analytics --option-file /path/to/client.cnf --orders /private/orders-month1.txt /private/orders-month2.txt --statement /private/statement.csv --output /private/account-review.html
```

Account reports contain SKU and order identifiers. Keep exports, databases, reconciliation details and generated company reports in private locations. The source field allowlist excludes customer locations, postal codes, contact information and product-page URLs.

## Metric definitions

| Measure | Definition |
| --- | --- |
| Shipped units and orders | Sum item quantities where channel is Amazon.com and item status is Shipped. Count distinct qualifying orders. Group by Pacific purchase date. |
| Posted merchandise sales | Sum the product-sales component of Order postings. This excludes sales tax and shipping credits. |
| Refunded merchandise | Negate the product-sales component of Refund postings. Divide by posted merchandise sales to compare period amounts. Timing and unit counts differ from a cohort return rate. |
| Platform expense | Selling, fulfillment and other transaction fees on Order/Refund rows, net of refunds. Add separately invoiced service and FBA fees once per posting. |
| Advertising | Negate the total of Service Fee postings described as Cost of Advertising. The share of store sales gives a store-level spending measure. |
| Ledger scope | Both released and deferred transactions, by posted local date. Transfers, debt and adjustments retain their own transaction types. |
| Match coverage | Count Order and Refund postings separately. A match requires the same order ID and SKU somewhere in the order exports. The reverse check finds shipped item rows with no Order posting for their key. |

## Verification

The full suite passed on Python 3.14.9 and MySQL Community Server 8.0.43 (**23 tests**). Source controls and warehouse totals were also checked on private exports. Repeating the same private load produced byte-identical reports. Browser checks covered both initial renders, month selection, SKU search and updating the sort control. These checks establish technical delivery. Business adoption and financial impact still require a merchant review.

```sh
python -m unittest discover -s tests -v
```

For the integration tests, first create a disposable database named `project_a_test_*`. Set `PROJECT_A_TEST_DATABASE`, `PROJECT_A_TEST_USER` and `PROJECT_A_TEST_OPTION_FILE` in your environment. The tests replace data **in that disposable schema**. Optional settings are `PROJECT_A_TEST_HOST`, `PROJECT_A_TEST_PORT` and `PROJECT_A_TEST_SHARED_MEMORY`. Without the database setting the test runner reports the integration checks as skipped.

## Scope and handoff

V1 covers a single US-dollar seller account and a full snapshot that fits in memory. The ledger has one fact per source row, including economically similar entries. Quantity, cash settlement, and profitability require different measures. SKU contribution margin needs acquisition and inbound cost; SKU ad performance needs attributed spend and sales; reorder quantities need stock, lead time and demand assumptions. The current window cannot establish the cause of unmatched prior- or next-period activity.

- [Source extraction and checks](scripts/amazon_source.py) and [load and report entry point](scripts/amazon_review.py)
- [MySQL tables and analytical views](sql/003_amazon_account.sql)
- [Chinese handoff, interview questions and acceptance checks](docs/merchant-handoff-zh.md)
- [Earlier illustrative order-line prototype](docs/demo.html). Its separate `scripts/warehouse.py` entry point and the original CSV contract remain available for existing users.

