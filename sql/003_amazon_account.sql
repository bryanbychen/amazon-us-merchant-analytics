-- Independent InnoDB snapshot for one US seller account. Money is signed USD cents.
CREATE TABLE IF NOT EXISTS amz_snapshot (
 id TINYINT PRIMARY KEY, revised TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
INSERT IGNORE INTO amz_snapshot (id) VALUES (1);
CREATE TABLE IF NOT EXISTS amz_day (day_key DATE PRIMARY KEY) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS amz_product (
 sku VARCHAR(128) COLLATE utf8mb4_bin PRIMARY KEY
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS amz_order_line (
 order_key VARCHAR(80) NOT NULL, item_key VARCHAR(80) NOT NULL, sku VARCHAR(128) NOT NULL,
 purchased DATE NOT NULL, channel VARCHAR(64) NOT NULL, item_status VARCHAR(40) NOT NULL,
 qty INT UNSIGNED NOT NULL,
 PRIMARY KEY(order_key,item_key,sku), INDEX ix_order_sku(order_key,sku),
 FOREIGN KEY (purchased) REFERENCES amz_day(day_key), FOREIGN KEY (sku) REFERENCES amz_product(sku)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
CREATE TABLE IF NOT EXISTS amz_posting (
 source_line INT PRIMARY KEY, posted DATE NOT NULL, kind VARCHAR(80) NOT NULL,
 order_key VARCHAR(80) NOT NULL, sku VARCHAR(128) NOT NULL, release_status VARCHAR(40) NOT NULL,
 fee_group VARCHAR(255) NOT NULL,
 sales BIGINT NOT NULL, sales_tax BIGINT NOT NULL, shipping BIGINT NOT NULL, shipping_tax BIGINT NOT NULL,
 gift BIGINT NOT NULL, gift_tax BIGINT NOT NULL, regulatory BIGINT NOT NULL, regulatory_tax BIGINT NOT NULL,
 promos BIGINT NOT NULL, promo_tax BIGINT NOT NULL, withheld BIGINT NOT NULL,
 selling_fee BIGINT NOT NULL, fba_fee BIGINT NOT NULL, other_fee BIGINT NOT NULL, other_amount BIGINT NOT NULL,
 total BIGINT NOT NULL, INDEX ix_post_key(order_key, sku, kind),
 FOREIGN KEY (posted) REFERENCES amz_day(day_key), FOREIGN KEY (sku) REFERENCES amz_product(sku)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE OR REPLACE VIEW amz_order_scope AS
 SELECT o.*, DATE_FORMAT(purchased,'%Y-%m') AS period FROM amz_order_line o
 UNION ALL SELECT o.*, 'ALL' FROM amz_order_line o;
CREATE OR REPLACE VIEW amz_post_scope AS
 SELECT p.*, DATE_FORMAT(posted,'%Y-%m') AS period FROM amz_posting p
 UNION ALL SELECT p.*, 'ALL' FROM amz_posting p;
CREATE OR REPLACE VIEW amz_sales AS
 SELECT period, COUNT(*) AS order_lines, COUNT(DISTINCT order_key) AS order_count,
 COUNT(DISTINCT CASE WHEN channel='Amazon.com' AND item_status='Shipped' THEN order_key END) AS shipped_orders,
 SUM(CASE WHEN channel='Amazon.com' AND item_status='Shipped' THEN qty ELSE 0 END) AS units
 FROM amz_order_scope GROUP BY period;
CREATE OR REPLACE VIEW amz_finance AS
 SELECT period, COUNT(*) AS ledger_lines, SUM(kind='Order') AS order_postings, SUM(kind='Refund') AS refund_postings,
 SUM(CASE WHEN kind='Order' THEN sales ELSE 0 END) AS gross,
 -SUM(CASE WHEN kind='Refund' THEN sales ELSE 0 END) AS refunded,
 -SUM(CASE WHEN kind='Service Fee' AND fee_group='Cost of Advertising' THEN total ELSE 0 END) AS ads,
 SUM(total) AS statement_total, SUM(release_status='Deferred') AS deferred
 FROM amz_post_scope GROUP BY period;
CREATE OR REPLACE VIEW amz_sku_score AS
 WITH metrics AS (
 SELECT period,sku,SUM(CASE WHEN item_status='Shipped' THEN qty ELSE 0 END) AS units,
 0 AS gross,0 AS refunded,0 AS refunds FROM amz_order_scope WHERE channel='Amazon.com' GROUP BY period,sku
 UNION ALL
 SELECT period,sku,0,SUM(CASE WHEN kind='Order' THEN sales ELSE 0 END),
 -SUM(CASE WHEN kind='Refund' THEN sales ELSE 0 END),SUM(kind='Refund') FROM amz_post_scope
 WHERE kind IN ('Order','Refund') AND sku<>'' GROUP BY period,sku
 ), grouped AS (
 SELECT period,sku,SUM(units) AS units,SUM(gross) AS gross,SUM(refunded) AS refunded,
 SUM(refunds) AS refunds FROM metrics GROUP BY period,sku)
 SELECT grouped.*,DENSE_RANK() OVER (PARTITION BY period ORDER BY units DESC) AS volume_rank
 FROM grouped;
CREATE OR REPLACE VIEW amz_fee_summary AS
 WITH charges AS (
 SELECT period,'Selling fees' AS category, -SUM(selling_fee) AS cost FROM amz_post_scope
 WHERE kind IN ('Order','Refund') GROUP BY period
 UNION ALL SELECT period,'FBA fulfillment fees',-SUM(fba_fee) FROM amz_post_scope
 WHERE kind IN ('Order','Refund') GROUP BY period
 UNION ALL SELECT period,'Other per-order transaction fees',-SUM(other_fee) FROM amz_post_scope
 WHERE kind IN ('Order','Refund') GROUP BY period
 UNION ALL SELECT period,fee_group,-SUM(total) FROM amz_post_scope
 WHERE kind IN ('Service Fee','FBA Transaction fees') GROUP BY period,fee_group)
 SELECT period,category,SUM(cost) AS cost FROM charges GROUP BY period,category HAVING SUM(cost)<>0;
CREATE OR REPLACE VIEW amz_match AS
 SELECT p.*, EXISTS (SELECT 1 FROM amz_order_line o WHERE o.order_key=p.order_key AND o.sku=p.sku
 AND o.order_key<>'' AND o.sku<>'') AS matched
 FROM amz_posting p WHERE p.kind IN ('Order','Refund');
CREATE OR REPLACE VIEW amz_open_shipment AS
 SELECT o.* FROM amz_order_line o WHERE channel='Amazon.com' AND item_status='Shipped'
 AND NOT EXISTS (SELECT 1 FROM amz_posting p WHERE p.kind='Order' AND p.order_key=o.order_key AND p.sku=o.sku);
