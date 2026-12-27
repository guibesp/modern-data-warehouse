"""Runtime configuration. Everything that differs between environments comes from variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


class ConfigurationError(RuntimeError):
    pass


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigurationError(f"environment variable {name} is not set")
    return value


@dataclass(frozen=True)
class Settings:
    warehouse_dsn: str = field(repr=False)
    shop_dsn: str = field(repr=False)
    partner_api_url: str
    partner_api_token: str = field(repr=False)
    landing_dir: Path
    export_dir: Path
    project_dir: Path
    environment: str = "local"
    http_max_attempts: int = 4
    http_backoff_seconds: float = 0.5
    http_page_size: int = 500

    @property
    def contracts_dir(self) -> Path:
        return self.project_dir / "contracts"

    @property
    def dbt_dir(self) -> Path:
        return self.project_dir / "dbt"

    @classmethod
    def from_env(cls) -> Settings:
        project_dir = Path(os.environ.get("MDW_PROJECT_DIR", Path.cwd()))
        return cls(
            warehouse_dsn=_required("MDW_WAREHOUSE_DSN"),
            shop_dsn=_required("MDW_SHOP_DSN"),
            partner_api_url=_required("MDW_PARTNER_API_URL"),
            partner_api_token=_required("MDW_PARTNER_API_TOKEN"),
            landing_dir=Path(os.environ.get("MDW_LANDING_DIR", project_dir / "data/landing")),
            export_dir=Path(os.environ.get("MDW_EXPORT_DIR", project_dir / "data/export")),
            project_dir=project_dir,
            environment=os.environ.get("MDW_ENV", "local"),
            http_max_attempts=int(os.environ.get("MDW_HTTP_MAX_ATTEMPTS", "4")),
            http_backoff_seconds=float(os.environ.get("MDW_HTTP_BACKOFF_SECONDS", "0.5")),
            http_page_size=int(os.environ.get("MDW_HTTP_PAGE_SIZE", "500")),
        )
