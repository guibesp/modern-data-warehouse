# Data model

![Dimensional model](../publication/assets/dimensional-model.svg)

## Layers

| Schema | Content | Materialization |
| --- | --- | --- |
| `raw` | versions as received | written by ingestion |
| `staging` | types, units and names; one model per dataset; no names or e-mails | views, except the events table |
| `core` | dimensions and facts at the lowest useful grain | tables and incremental tables |
| `marts` | aggregates with enforced dbt contracts, the public interface | tables |

Column descriptions and tests live next to the models:
[staging](../dbt/models/staging/_staging.yml), [core](../dbt/models/core/_core.yml),
[marts](../dbt/models/marts/_marts.yml).

## Facts

| Fact | Grain | Type |
| --- | --- | --- |
| `fct_orders` | order | accumulating snapshot |
| `fct_order_items` | order line | transaction |
| `fct_payments` | payment attempt | accumulating snapshot |
| `fct_inventory_daily` | day, warehouse, SKU | periodic snapshot; quantities do not add up over time |
| `fct_sessions` | session | accumulating snapshot |
| `fct_campaign_daily` | campaign, day | periodic snapshot |

## Dimensions

`dim_customer` keeps history of city, state and loyalty tier, because sales by region should not move when a
customer does. `dim_product` keeps history of price and cost, because margin needs the cost valid at the sale.
`dim_campaign` is overwritten: no question in scope needs its history. `dim_date` uses the date as its key.

The first version of each record is valid since 1900, since earlier states were never observed. Facts without a
match point to the member `unknown` and are corrected when the dimension arrives. In `dim_campaign`, `none`
means a tracked visit without a campaign and `unknown` means the visit was not tracked.

## Business rules

| Rule | Definition |
| --- | --- |
| Business day | calendar day in `America/Sao_Paulo`; timestamps are stored in UTC |
| Net amount | quantity × price paid − discount, without shipping |
| Recognized revenue | net amount of orders with a standing captured payment. The payment provider decides, not the order status, so refunds and unpaid orders do not count |
| Margin | net amount − quantity × cost valid at purchase; empty when the cost was never known. Rates divide by `costed_revenue`, which leaves the same lines out |
| Attribution | campaign of the session in which the order was placed |
| New customer | first recognized order of the customer |
| Segment | `dormant` after 60 days without orders, otherwise `loyal` (4+), `repeat` (2–3) or `one_time` |

Recency is measured against the last order in the warehouse, not the clock, so results are reproducible.

## Incremental models and late data

Each incremental fact stores `_input_loaded_at`, the newest load time among all the rows it was built from,
including the dimension version. A run writes the rows whose inputs are newer than the highest value already
stored. Hence a late payment updates its order, a late event recomputes its session, and a late dimension
replaces `unknown`.

This limits what is written, not what is read: joins still scan the staging views, which is acceptable at
this size. `fct_campaign_daily` and the marts are rebuilt, because they are small.

## Lineage

```mermaid
flowchart LR
    rc[raw.customers] --> sc[stg_shop__customer_versions] --> dc[dim_customer]
    rp[raw.products] --> sp[stg_shop__product_versions] --> dp[dim_product]
    ro[raw.orders] --> so[stg_shop__orders] --> fo[fct_orders]
    ri[raw.order_items] --> si[stg_shop__order_items] --> fo & fi[fct_order_items]
    ry[raw.payments] --> sy[stg_payments__payments] --> fo & fp[fct_payments]
    ra[raw.campaigns] --> sa[stg_ads__campaigns] --> da[dim_campaign]
    rs[raw.campaign_spend] --> ss[stg_ads__campaign_spend] --> fc[fct_campaign_daily]
    rw[raw.inventory] --> sw[stg_wms__inventory] --> fv[fct_inventory_daily]
    re[raw.clickstream] --> se[stg_web__events] --> fs[fct_sessions]
    da --> fs & fc
    dc & fs --> fo
    fo & dp --> fi
    dp --> fv
    fo & fi --> m1[mart_sales_daily]
    fi & fv & dp --> m2[mart_product_monthly]
    fo & dc --> m3[mart_customer_value] & m4[mart_customer_retention]
    fo & fc & da & dc --> m5[mart_campaign_monthly]
    fs --> m6[mart_web_funnel_daily]
```

`dim_date` is omitted. The interactive graph is available through dbt docs; see the [runbook](runbook.md).
