import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from mdw.export import validate_package

PUBLICATION = Path(__file__).parents[2] / "publication"
SCHEMA = json.loads((PUBLICATION / "case_study.schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def package(tmp_path):
    def build(**changes):
        metadata = yaml.safe_load((PUBLICATION / "metadata.yml").read_text(encoding="utf-8"))
        metadata = {**metadata, "updated_at": "2026-10-01T00:00:00Z", **changes}
        (tmp_path / "case-study.json").write_text(json.dumps(metadata), encoding="utf-8")
        (tmp_path / "case-study.md").touch()
        (tmp_path / "assets").mkdir(exist_ok=True)
        for asset in metadata["assets"]:
            if asset["path"].startswith("assets/"):
                (tmp_path / asset["path"]).touch()
        return tmp_path

    return build


def test_versioned_metadata_follows_the_integration_contract(package):
    validate_package(package(), SCHEMA)


@pytest.mark.parametrize(
    "change",
    [
        {"status": "almost"},
        {"id": "Modern Data Warehouse"},
        {"updated_at": "yesterday"},
        {"case_study": "../secrets.md"},
        {"case_study": "C:\\Users\\someone\\case.md"},
        {"repository_url": "http://insecure.example"},
        {"metrics": [{"name": "rows", "value": None}]},
    ],
)
def test_metadata_outside_the_contract_is_refused(package, change):
    with pytest.raises(jsonschema.ValidationError):
        validate_package(package(**change), SCHEMA)


def test_reference_to_a_missing_file_is_refused(package):
    asset = {"path": "data/none.json", "description": "x", "origin": "x", "license": "MIT"}
    with pytest.raises(ValueError, match="not part of it"):
        validate_package(package(assets=[asset]), SCHEMA)
