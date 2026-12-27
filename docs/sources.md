# Sources and data contracts

All data is synthetic. `source_simulator` replays the store day by day from a fixed seed, so two machines
produce the same customers, orders and defects. Names, e-mail addresses (`example.com`) and brands are
invented.

| Dataset | Interface | Strategy | Key | Behaviour worth handling |
| --- | --- | --- | --- | --- |
| `customers` | PostgreSQL | incremental | `customer_id` | overwritten in place; inconsistent casing |
| `products` | PostgreSQL | full snapshot | `product_id` | no timestamp, physical deletes |
| `orders` | PostgreSQL | incremental | `order_id` | status changes for up to three weeks |
| `order_items` | PostgreSQL | incremental | `order_item_id` | immutable |
| `payments` | REST | incremental, 48 h lookback | `payment_id` | about 3% published one day late |
| `campaigns` | REST | incremental, 48 h lookback | `campaign_code` | rarely changes |
| `campaign_spend` | REST | incremental, 48 h lookback | `campaign_code`, `spend_date` | previous day is restated |
| `inventory` | CSV | file drop | `snapshot_date`, `warehouse_code`, `sku` | corrections arrive as new revisions |
| `clickstream` | JSON Lines | file drop | `event_id` | duplicates, late events, missing timestamps |

The platform reads the store through `shop_reader`, a role limited to the `shop` schema. The API requires a
token, paginates by key and answers `503` when an outage is injected.

## Contracts

Each file in [`contracts/`](../contracts) states the owner, the interface, the loading strategy, the key and
every field with its type, nullability, allowed values and minimum. The same file configures the extraction
and validates each record.

| Situation | Reaction |
| --- | --- |
| Invalid record, share within `max_reject_ratio` | stored in `ops.rejected_record` with the reasons; the batch goes on |
| Too many invalid records | the batch fails and nothing is loaded; the rejected records are kept as evidence |
| New field in the source | loaded inside `payload`, listed in `ops.load_batch.unknown_fields` and logged |
| Required field removed | every record is invalid, so the batch fails |
| Snapshot empty or missing over `max_delete_ratio` of the records | the batch fails instead of deleting them |

Only file datasets tolerate rejections, up to 1%. Orders and payments tolerate none.
