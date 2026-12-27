-- Operational schema of the store ("shop" database).
CREATE SCHEMA IF NOT EXISTS shop;

CREATE TABLE IF NOT EXISTS shop.customers (
    customer_id   integer PRIMARY KEY,
    full_name     text NOT NULL,
    email         text NOT NULL,
    city          text NOT NULL,
    state         text NOT NULL,
    loyalty_tier  text NOT NULL,
    created_at    timestamptz NOT NULL,
    updated_at    timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS customers_updated_at_idx ON shop.customers (updated_at);

-- No updated_at and hard deletes: consumers can only track this table by reading all of it.
CREATE TABLE IF NOT EXISTS shop.products (
    product_id    integer PRIMARY KEY,
    sku           text NOT NULL UNIQUE,
    product_name  text NOT NULL,
    category      text NOT NULL,
    list_price    numeric(12, 2) NOT NULL,
    unit_cost     numeric(12, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS shop.orders (
    order_id      integer PRIMARY KEY,
    customer_id   integer NOT NULL REFERENCES shop.customers,
    session_id    text,
    sales_channel text NOT NULL,
    status        text NOT NULL,
    shipping_fee  numeric(12, 2) NOT NULL,
    placed_at     timestamptz NOT NULL,
    shipped_at    timestamptz,
    delivered_at  timestamptz,
    cancelled_at  timestamptz,
    updated_at    timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_updated_at_idx ON shop.orders (updated_at);

CREATE TABLE IF NOT EXISTS shop.order_items (
    order_item_id   integer PRIMARY KEY,
    order_id        integer NOT NULL REFERENCES shop.orders,
    line_number     integer NOT NULL,
    product_id      integer NOT NULL,
    quantity        integer NOT NULL,
    unit_price      numeric(12, 2) NOT NULL,
    discount_amount numeric(12, 2) NOT NULL,
    updated_at      timestamptz NOT NULL,
    UNIQUE (order_id, line_number)
);
CREATE INDEX IF NOT EXISTS order_items_updated_at_idx ON shop.order_items (updated_at);

-- State behind the partner REST API. The platform never reads this schema directly.
CREATE SCHEMA IF NOT EXISTS partner;

CREATE TABLE IF NOT EXISTS partner.payments (
    payment_id   text PRIMARY KEY,
    order_id     integer NOT NULL,
    attempt      integer NOT NULL,
    method       text NOT NULL,
    status       text NOT NULL,
    amount_cents bigint NOT NULL,
    created_at   timestamptz NOT NULL,
    updated_at   timestamptz NOT NULL,
    visible_at   timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS payments_updated_at_idx ON partner.payments (updated_at, payment_id);

CREATE TABLE IF NOT EXISTS partner.campaigns (
    campaign_code      text PRIMARY KEY,
    campaign_name      text NOT NULL,
    channel            text NOT NULL,
    starts_on          date NOT NULL,
    ends_on            date,
    daily_budget_cents bigint NOT NULL,
    updated_at         timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS partner.campaign_spend (
    campaign_code text NOT NULL,
    spend_date    date NOT NULL,
    impressions   integer NOT NULL,
    clicks        integer NOT NULL,
    spend_cents   bigint NOT NULL,
    updated_at    timestamptz NOT NULL,
    PRIMARY KEY (campaign_code, spend_date)
);

CREATE TABLE IF NOT EXISTS partner.simulation (
    only_row   boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    seed       integer NOT NULL,
    start_day  date NOT NULL,
    last_day   date NOT NULL
);
