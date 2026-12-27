# Progress

| Area | State | Evidence |
| --- | --- | --- |
| Simulated sources (PostgreSQL, REST API, files) | done | `tests/unit/test_source_simulator.py` |
| Contract-driven ingestion, incremental and idempotent | done | `tests/integration/test_ingestion.py` |
| dbt staging, dimensions, facts and marts | done | `dbt/`, `tests/integration/test_transformations.py` |
| Source reconciliation | done | `src/mdw/reconcile.py` |
| Airflow orchestration | done | `dags/`, `tests/dag` |
| Failure and recovery scenarios | done | `scripts/demo.py`, [test evidence](docs/test-evidence.md) |
| Package for the portfolio site | produced, waiting for acceptance by the site | [integration](docs/integration.md) |
| CI | done | `.github/workflows/ci.yml` |
| Documentation | done | `docs/` |

## Possible next steps

- Alerts for failed runs and for growth of the quarantine.
- Retention of raw versions and landing files.
- Agree with the site on a contract version that names data files explicitly.
