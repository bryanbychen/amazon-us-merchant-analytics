# Amazon US Merchant Analytics

An operating dashboard and MySQL data warehouse for an Amazon US fashion-accessories seller. The dashboard helps a store owner see which variants drive shipment volume, which refunds to investigate, and where platform fees are concentrated. It also shows which transactions still need to be reconciled with the order report.

Created by Bryan Chen in collaboration with ChatGPT.

## Try the demo

Download [account-demo.html](docs/account-demo.html) and open it in a browser. Select a month, sort the SKU table by refund amount, and expand the reconciliation details to see the corresponding source rows. The standalone dashboard uses fictional data and has a Chinese interface for the store team.

![Synthetic dashboard showing monthly sales, refunds, advertising charges, and platform fees](docs/account-demo.png)

## What the dashboard answers

| Store question | What to look at |
| --- | --- |
| Which variants carry shipment volume? | Rank SKUs by shipped units, using the purchase date and the item-level shipment status. |
| Which refunds should I investigate first? | Sort by refunded merchandise value and review the number of refund postings alongside sales for the same period. |
| What did the platform charge? | Compare advertising, referral and other selling fees, fulfillment, and account-level charges by posted date. |
| Which records need follow-up? | Find sale and refund postings without a matching order and SKU, plus shipped items without a matching sale posting. |

Shipment volume follows the **purchase date** in US Pacific time. Sales, refunds, and fees follow the **platform posting date**. The dashboard matches records across the full import window, so a February refund can still match a January order.

## How it works

1. **Extract and validate.** Python reads the Seller Central All Orders TSV exports and one Unified Transaction CSV statement. It converts monetary values to integer cents and checks that all 15 monetary components add up to each row's posted total.
2. **Load the warehouse.** MySQL 8 stores order lines and transaction postings in two fact tables with shared date and product dimensions. Each refresh replaces the account snapshot in one transaction.
3. **Calculate and reconcile.** SQL views aggregate each source before combining SKU metrics. Common table expressions and window functions produce rankings. An existence check on order ID and SKU flags unmatched postings without multiplying transaction amounts when the same SKU appears more than once on an order.
4. **Export.** Python checks the MySQL summaries against independently calculated source totals and writes an offline HTML dashboard.

[Data model and SQL views](sql/003_amazon_account.sql) · [Import and reporting code](scripts/amazon_review.py) · [中文交付与面试讲解](docs/merchant-handoff-zh.md)

## Reproduce the demo

Use Python 3.12 or later, MySQL Server 8.0, and the `mysql` client on your PATH. Python needs IANA time-zone data. On Windows, install it with `python -m pip install tzdata`.

Create a dedicated database. Use a MySQL account that can create tables and views, replace views, and read and write data in that database.

```sql
CREATE DATABASE merchant_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
```

Put the account credentials in a private MySQL option file with a `[client]` section. Run this command from the repository root, substituting your account and option-file path.

```sh
python scripts/amazon_review.py --database merchant_demo --user analytics --option-file /path/to/client.cnf --demo --output data/demo-review.html
```

The demo generates the source reports and writes `data/demo-review.html`. The expected totals are **54 order lines, 57 shipped units, 61 postings, $731.00 in merchandise sales, $117.00 in merchandise refunds, and $186.00 in advertising charges**.

### Run with your own exports

Use a separate database and supply the entire reporting window on each refresh. The loader expects non-overlapping All Orders files and one USD transaction statement with posted dates and release statuses.

```sh
python scripts/amazon_review.py --database merchant_internal --user analytics --option-file /path/to/client.cnf --orders /private/orders-jan.txt /private/orders-feb.txt --statement /private/statement.csv --output /private/account-review.html
```

Keep company exports and generated internal dashboards outside the repository. This public repository uses synthetic examples and screenshots. The project was also checked against private merchant exports.

## Verification

**23 automated tests passed** on Python 3.14.9 and MySQL 8.0.43. The tests cover source validation, cent-level checks, repeated imports, and posting-to-order matches. The same private inputs produced byte-identical dashboard exports on repeat. Browser checks covered initial rendering, period selection, SKU search, and sorting.

```sh
python -m unittest discover -s tests -v
```

To run the integration tests, create a disposable `project_a_test_*` schema and set `PROJECT_A_TEST_DATABASE`, `PROJECT_A_TEST_USER`, and `PROJECT_A_TEST_OPTION_FILE` as needed. The tests replace data in that schema. Optional settings are `PROJECT_A_TEST_HOST`, `PROJECT_A_TEST_PORT`, and `PROJECT_A_TEST_SHARED_MEMORY`. The integration tests are skipped when `PROJECT_A_TEST_DATABASE` is unset.

## Scope

V1 covers one USD seller account and includes released and deferred transactions. Transfers, debt, and account adjustments appear as separate ledger entries. The refund percentage compares amounts posted in the same period. A customer return rate would require linking returned units to the original sales cohort. SKU margin requires product and inbound freight costs, and ad performance by SKU requires attributed ad sales and spend. Merchant acceptance and operating impact are pending.
