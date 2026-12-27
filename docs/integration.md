# Integration with the portfolio site

`mdw export` writes a self-contained folder that follows proposal 0.1 of the portfolio integration contract. The
site copies the folder; it never connects to the platform.

```text
modern-data-warehouse/
├── case-study.json          metadata, measured metrics and list of assets
├── case-study.md            narrative
├── assets/*.svg             diagrams
└── data/*.json              aggregates taken from the marts
```

- The metadata is validated with [`case_study.schema.json`](../publication/case_study.schema.json), and every
  referenced file must exist inside the folder.
- The package is built beside the current one and swapped in at the end. If the export fails, the previous
  package stays.
- Metrics are queried during the export and state how they were measured.
- The files contain aggregates only. Customers appear as segments and cohorts.
- The folder is on the `mdw-data` volume. To copy it to the host:

```shell
docker compose cp partner-api:/data/export/modern-data-warehouse ./modern-data-warehouse
```

The contract does not define data files yet, so they are declared as `assets`. The consumer has not accepted the
package; changes agreed with the site would be made in `publication/` and `src/mdw/export.py`.
