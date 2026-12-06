"""Render the SQL result sets as an offline HTML report."""

from collections import defaultdict
from decimal import Decimal
from html import escape

STYLE = """
:root { color-scheme: light; font-family: system-ui, sans-serif; color: #132b2b;
        background: #f2f6f4; }
body { margin: 0; }
main { max-width: 1080px; margin: auto; padding: clamp(20px, 5vw, 56px); }
header { border-bottom: 1px solid #a4bcb3; padding-bottom: 16px; }
h1 { font-size: clamp(1.8rem, 4vw, 3rem); letter-spacing: -.045em; margin: .25em 0; }
h2 { margin-top: 1.4em; }
h3 { margin-bottom: .6em; }
p { line-height: 1.5; }
section { background: white; border: 1px solid #d5e1dc; border-radius: 14px;
          margin-top: 24px; padding: clamp(14px, 3vw, 28px); }
section h2 { margin-top: 0; }
.metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
           gap: 14px; padding: 0; margin: 16px 0 24px; }
.metrics div { padding: 12px 16px; background: #eaf4ef; border-radius: 8px; }
dt { color: #34534b; font-size: .88rem; }
dd { font-size: 1.4rem; font-weight: 700; margin: 5px 0 0; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: right; padding: 9px 12px; border-bottom: 1px solid #e0ebe6; }
th:first-child, td:first-child { text-align: left; }
th { font-size: .82rem; }
.bar { display: inline-block; height: .55rem; min-width: 5rem; max-width: 10rem;
       width: 55%; margin-right: .5rem; vertical-align: middle; }
meter::-webkit-meter-optimum-value { background: #146855; }
meter::-moz-meter-bar { background: #146855; }
details { margin-top: 10px; }
summary { cursor: pointer; padding: 10px 0; font-weight: 650; }
footer { font-size: .88rem; color: #34534b; margin-top: 25px; }
"""


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    headings = "".join(f'<th scope="col">{header}</th>' for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f'<div class="scroll"><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>'


def render_market(market: str, currency: str, months: list, skus: dict) -> str:
    subtotal = sum((Decimal(row[3]) for row in months), Decimal(0))
    orders = sum(row[1] for row in months)
    units = sum(row[2] for row in months)
    max_subtotal = max(Decimal(row[3]) for row in months) or Decimal(1)
    monthly_rows = []
    sku_details = []
    for month, order_count, quantity, amount, mom in months:
        amount = Decimal(amount)
        percent = amount * 100 / max_subtotal
        month_label = escape(month[:7])
        bar = f'<meter class="bar" max="100" value="{percent:.2f}" aria-label="Share of peak month"></meter>'
        mom_display = "—" if mom is None else f"{mom:+.2f}%"
        monthly_rows.append((month_label, f"{order_count:,}", f"{quantity:,}", f"{bar} {amount:,.2f}", mom_display))
        sku_rows = [
            (str(rank), escape(sku), f"{orders:,}", f"{units:,}", f"{sku_amount:,.2f}")
            for sku, orders, units, sku_amount, rank in skus[market, currency, month]
        ]
        state = " open" if month == months[-1][0] else ""
        sku_details.append(
            f"<details{state}><summary>{month_label}</summary>"
            + table(("Rank", "SKU", "Orders", "Units", "Subtotal"), sku_rows) + "</details>"
        )

    safe_market = escape(market)
    safe_currency = escape(currency)
    trend = table(("Month", "Orders", "Units", "Subtotal", "MoM"), monthly_rows)
    return f"""
<section>
<h2>{safe_market} · {safe_currency}</h2>
<dl class="metrics">
<div><dt>Merchandise subtotal</dt><dd>{subtotal:,.2f}</dd></div>
<div><dt>Orders</dt><dd>{orders:,}</dd></div>
<div><dt>Units</dt><dd>{units:,}</dd></div>
</dl>
<h3>Monthly sales</h3>
{trend}
<h3>SKU performance by month</h3>
{"".join(sku_details)}
</section>"""


def render_report(rows: list, synthetic: bool) -> str:
    monthly = defaultdict(list)
    skus = defaultdict(list)
    for kind, month, market, currency, *values in rows:
        if kind == "monthly":
            monthly[market, currency].append((month, *values))
        else:
            skus[market, currency, month].append(values)
    sections = "".join(
        render_market(market, currency, months, skus)
        for (market, currency), months in monthly.items()
    )
    if not sections:
        sections = "<p>No order lines are available in this snapshot.</p>"
    subtitle = "Synthetic demo · Amazon US fashion accessories" if synthetic else "Order-line sales snapshot"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cross-border sales performance</title>
<style>{STYLE}</style>
</head>
<body><main>
<header><h1>Cross-border sales performance</h1><p>{subtitle}</p></header>
{sections}
<footer>
<p>Merchandise subtotals exclude shipping, taxes and refunds. MoM compares the preceding calendar month
in the same market and currency. An em dash indicates an unavailable or zero baseline.
One order may include several SKUs.</p>
</footer>
</main></body>
</html>
"""
