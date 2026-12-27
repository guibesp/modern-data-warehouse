# 4. A small ingestion package instead of Airbyte

- Date: 2026-12-27
- Status: accepted

## Context

Airbyte offers ready connectors. Here there are three sources: one PostgreSQL schema, one small private API
and two kinds of files. A local Airbyte deployment runs its own Kubernetes cluster and asks for more memory
than the rest of this platform together.

## Decision

Write the ingestion in Python, driven by one contract file per dataset.

## Consequences

- Contract validation, quarantine and the watermark share a transaction with the data.
- Connectors must be maintained here. With dozens of SaaS sources the balance would tip towards Airbyte;
  the raw tables are the boundary where it could be plugged in.
