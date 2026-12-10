-- MySQL 8 schema. Apply to a dedicated project database selected by the caller.
-- The fact grain is one row per order line within the illustrative export.

CREATE TABLE IF NOT EXISTS dim_date (
    date_key DATE PRIMARY KEY
) ENGINE = InnoDB;

CREATE TABLE IF NOT EXISTS dim_product (
    product_sku VARCHAR(64) PRIMARY KEY
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_bin;

-- All snapshot writers update the same row before modifying warehouse tables.
CREATE TABLE IF NOT EXISTS warehouse_snapshot (
    snapshot_id TINYINT PRIMARY KEY CHECK (snapshot_id = 1),
    loaded_at TIMESTAMP(6) NULL
) ENGINE = InnoDB;

INSERT IGNORE INTO warehouse_snapshot (snapshot_id) VALUES (1);

CREATE TABLE IF NOT EXISTS dim_market (
    country_code CHAR(2) PRIMARY KEY
) ENGINE = InnoDB DEFAULT CHARSET = ascii COLLATE = ascii_bin;

CREATE TABLE IF NOT EXISTS fact_order_line (
    order_id VARCHAR(64) NOT NULL,
    line_number INT NOT NULL,
    order_date DATE NOT NULL,
    product_sku VARCHAR(64) NOT NULL,
    destination_country CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    currency CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    quantity INT NOT NULL,
    line_subtotal DECIMAL(14, 2) NOT NULL,
    PRIMARY KEY (order_id, line_number),
    FOREIGN KEY (order_date) REFERENCES dim_date (date_key),
    FOREIGN KEY (product_sku) REFERENCES dim_product (product_sku),
    FOREIGN KEY (destination_country) REFERENCES dim_market (country_code),
    CHECK (line_number > 0),
    CHECK (quantity > 0),
    CHECK (line_subtotal >= 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_bin;
