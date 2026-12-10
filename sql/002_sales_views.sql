-- Each group preserves market and transaction currency.
CREATE OR REPLACE VIEW v_monthly_sales AS
WITH monthly_sales AS (
    SELECT CAST(DATE_FORMAT(d.date_key, '%Y-%m-01') AS DATE) AS month_start,
           m.country_code AS market,
           f.currency,
           COUNT(DISTINCT f.order_id) AS orders,
           SUM(f.quantity) AS units,
           SUM(f.line_subtotal) AS merchandise_subtotal
    FROM fact_order_line AS f
    JOIN dim_date AS d ON f.order_date = d.date_key
    JOIN dim_market AS m ON f.destination_country = m.country_code
    GROUP BY month_start, m.country_code, f.currency
)
SELECT current_month.*,
       ROUND(100 * (current_month.merchandise_subtotal - prior.merchandise_subtotal)
             / NULLIF(prior.merchandise_subtotal, 0), 2) AS merchandise_mom_pct
FROM monthly_sales AS current_month
LEFT JOIN monthly_sales AS prior
    ON prior.month_start = DATE_SUB(current_month.month_start, INTERVAL 1 MONTH)
    AND prior.market = current_month.market
    AND prior.currency = current_month.currency;

CREATE OR REPLACE VIEW v_monthly_sku_sales AS
WITH sku_sales AS (
    SELECT CAST(DATE_FORMAT(f.order_date, '%Y-%m-01') AS DATE) AS month_start,
           f.destination_country AS market,
           f.currency,
           p.product_sku,
           COUNT(DISTINCT f.order_id) AS orders,
           SUM(f.quantity) AS units,
           SUM(f.line_subtotal) AS merchandise_subtotal
    FROM fact_order_line AS f
    JOIN dim_product AS p ON f.product_sku = p.product_sku
    GROUP BY month_start, f.destination_country, f.currency, p.product_sku
)
SELECT sku_sales.*,
       DENSE_RANK() OVER (
           PARTITION BY month_start, market, currency
           ORDER BY merchandise_subtotal DESC
       ) AS merchandise_rank
FROM sku_sales;
