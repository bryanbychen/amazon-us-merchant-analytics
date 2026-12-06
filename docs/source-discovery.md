# Source discovery and V1 acceptance

## Business decisions to confirm

| Question | How the answer affects V1 |
| --- | --- |
| Which marketplaces and seller accounts are in scope? Is fulfillment FBA, FBM or mixed? | Confirms source keys, operating context and whether one seller account is enough for the first release. |
| Which decision does the operator need to make first? | Prioritizes sales trend and SKU ranking, margin analysis, or inventory coverage. |
| Which exports are available and for what time period? | Defines the fields we can reconcile, the months we can compare and the analyses we can support. |

The initial prototype assumes one Amazon US seller of fashion accessories and uses USD synthetic orders. Ask for the original column headers and 5–10 approved, de-identified sample rows, or a redacted header-only export as a first step.

## Source mapping to confirm

| Source | Minimum fields to verify | Analysis unlocked |
| --- | --- | --- |
| Order-line export | Order identifier, stable line identifier, date and time zone, status, SKU, quantity, merchandise subtotal, currency and destination country | Sales trends, order volume and SKU ranking |
| Refund and settlement reports | Transaction type and date, order or line join keys, refund amount, fees, currency and settlement identifiers | Reconciled refunds and platform costs |
| SKU cost file | SKU, unit cost, currency and effective date | Historical product-level cost of goods |
| Inventory snapshots | SKU, stock status, quantity, location and snapshot date | Stock position and availability over time |

Confirm whether order export subtotals include discounts, which order date drives reports, which statuses qualify and how partial cancellations appear. Confirm the reporting time zone and close-of-month policy before comparing with existing reports. Use a stable source line identifier where available. Row position in an export can change between downloads.

## Acceptance criteria

| Check | Evidence |
| --- | --- |
| Reproducible sales demo | A fresh database can load the synthetic fixture and generate the browser report from documented commands. |
| Valid file yields a consistent snapshot | Distinct order count, units and per-currency merchandise amounts reconcile between source and fact table. |
| Corrections and failure handling | Replaying the same export yields the same metric results. Invalid input or a database write failure preserves the prior completed snapshot. |
| Source mapping approved | The operator agrees to field definitions, reporting dates, qualifying statuses and the grain of the first real export. |
| Business report reconciled | Select one closed month and compare totals plus a sample of SKU results against the operator's source report. Document timing, scope and other explained differences. |
| Pilot evaluation | Have an operator reproduce an existing sales review with the report. Capture time, discrepancies and requested changes before reporting impact. |

Keep financial exports, direct customer identifiers and credentials out of the repository. Any portfolio evidence derived from company data requires authorization.
