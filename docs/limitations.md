# Known limitations

**Data**

- The sources are simulated. Volumes are small, about 120 thousand events for three months, and the results
  show no performance at scale.
- Behaviour is random within fixed probabilities. Patterns in the marts, such as retention or campaign return,
  come from the simulator and carry no business insight.

**Correctness**

- Changes overwritten between two extractions are not observed. The state found in the first load stands in for
  all earlier history.
- A price or cost change is dated by the daily snapshot that found it, so sales of that same day use the previous
  version.
- Products deleted before the first load are unknown. Their sales count in revenue but have no cost or category,
  so margin leaves them out.
- Reconciliation covers customers, orders and order lines. The API offers no totals to compare payments and
  spend with; payments are checked against orders in dbt instead.
- Records changed after the reconciled period, or changed in columns without a control total, are not detected.
- Attribution sees only the session of the purchase.

**Operation**

- One server hosts the store, the warehouse and the Airflow metadata. There is no backup or high availability.
- Airflow runs without a login and the passwords are local defaults. The ports listen on the loopback interface
  only. This setup is not meant for a shared network.
- There are no alerts; failures are visible in Airflow and in `ops.load_batch`.
- `mdw run` and Airflow do not exclude each other.
- Raw tables and landing files are kept forever.
- Incremental facts limit writes, not reads.
