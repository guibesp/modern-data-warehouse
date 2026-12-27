#!/bin/sh
# Runs once, on an empty volume: one role and one database per responsibility.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v reader_password="$SHOP_READER_PASSWORD" \
  -v warehouse_password="$WAREHOUSE_PASSWORD" \
  -v airflow_password="$AIRFLOW_DB_PASSWORD" <<'SQL'
CREATE ROLE shop_reader LOGIN PASSWORD :'reader_password';
CREATE ROLE warehouse LOGIN PASSWORD :'warehouse_password';
CREATE ROLE airflow LOGIN PASSWORD :'airflow_password';
CREATE DATABASE shop;
CREATE DATABASE warehouse OWNER warehouse;
CREATE DATABASE airflow OWNER airflow;
SQL

# The platform may read the store schema, but never the tables behind the partner API.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname shop <<'SQL'
CREATE SCHEMA shop;
GRANT USAGE ON SCHEMA shop TO shop_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA shop GRANT SELECT ON TABLES TO shop_reader;
SQL
