# Modern Data Warehouse

A data platform for a fictitious online store, built to show how data from unreliable sources becomes something
people can trust. All data is synthetic and can be regenerated from the repository.

## Problem

The store works with a transactional database, a payment and advertising API, and daily files with stock counts
and navigation events. Each one misbehaves in its own way: products are deleted without a trace, payments are
published a day late, spend is restated, and files bring duplicates or never arrive. The analysis needs one
consistent answer, including the state of things at the time of each sale.

## Approach

![Architecture](assets/architecture.svg)

- **Contracts first.** One file per dataset describes types, keys, limits and loading strategy. Invalid records are
  set aside with a reason, and a batch with too many of them is refused.
- **All or nothing.** Data, watermark and audit entry are committed in a single transaction, so any failed load can
  simply run again.
- **History that can be rebuilt.** The raw layer stores every observed version. Customer and product dimensions
  derive their validity from it.
- **Checks between systems.** Counts and totals of the store are compared with the warehouse, and orders with the
  money the payment provider reports.

![Dimensional model](assets/dimensional-model.svg)

## What running it taught

The reconciliation step rejected the first orchestrated run. Orders paid just after midnight had left the extraction
window while their lines were still inside. The window is now bounded by the creation of a record instead of its
last change.

The failure scenarios exposed a second flaw: when each day depended on the previous one, waiting runs occupied the
places a repaired run needed. Loads already continue from their watermark, so the dependency was removed.

## Result

The platform loads three months of history and daily increments, recovers from an API outage, a late file and a
damaged file, and gives the same tables whether they are built day by day or from scratch. Automated tests
cover these cases.

It is a local project with small, simulated data. It says nothing about performance at scale, and no cloud
environment was deployed.
