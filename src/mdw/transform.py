"""Runs dbt as a subprocess, because its dependencies live in a separate environment."""

from __future__ import annotations

import os
import subprocess

from mdw.config import Settings

SOURCE_GATE = "assert_sources_loaded_to_the_same_point"
LAYERS = ("staging", "core", "marts")


class TransformationFailed(RuntimeError):
    """A model did not build or a data test failed."""


def dbt(settings: Settings, *arguments: str) -> None:
    command = ["dbt", "--no-use-colors", *arguments, "--project-dir", str(settings.dbt_dir)]
    environment = {"DBT_PROFILES_DIR": str(settings.dbt_dir), **os.environ}
    result = subprocess.run(command, env=environment, check=False)  # noqa: S603
    if result.returncode:
        raise TransformationFailed(f"dbt {' '.join(arguments)} exited with {result.returncode}")


def check_sources(settings: Settings) -> None:
    dbt(settings, "test", "--select", SOURCE_GATE)


def _build(settings: Settings, *arguments: str) -> None:
    dbt(settings, "build", "--exclude-resource-type", "unit_test", *arguments)


def build_layer(settings: Settings, layer: str) -> None:
    # "buildable" leaves tests that also need a later layer for that layer's own run.
    _build(settings, "--select", layer, "--indirect-selection", "buildable")


def build_all(settings: Settings, full_refresh: bool = False) -> None:
    check_sources(settings)
    _build(settings, *(["--full-refresh"] if full_refresh else []))
