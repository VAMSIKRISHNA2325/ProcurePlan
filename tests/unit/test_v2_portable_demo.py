"""A checkout contains the canonical data needed to initialize the V2 demo."""

from collections import Counter
from pathlib import Path
import json
import shutil

import pytest

from scripts import import_v2_demo as importer


EXPECTED_COUNTS = {
    "categories": 5,
    "equipment": 42,
    "bom_rules": 172,
    "customers": 10,
    "contractors": 25,
    "contractor_categories": 75,
    "contractor_regions": 175,
    "contractor_history": 75,
    "suppliers": 48,
    "supplier_catalog": 504,
    "demo_credentials": 84,
    "sample_projects": 10,
    "sample_bom_expected": 329,
    "expected_contractor_ranking": 150,
    "expected_supplier_ranking": 3948,
    "expected_grouped_rfqs": 465,
    "coverage_by_project_item": 329,
    "project_fixture_summary": 10,
    "seed_summary": 14,
}


def test_checkout_default_contains_complete_valid_simulated_inventory():
    assert importer.DEFAULT_PACK == Path(__file__).resolve().parents[2] / "fixtures" / "v2_demo"
    data = importer.load_pack(importer.DEFAULT_PACK)
    assert {name: len(rows) for name, rows in data.items()} == EXPECTED_COUNTS
    assert Counter(row["role"] for row in data["demo_credentials"]) == {
        "customer": 10, "contractor": 25, "supplier": 48, "observer": 1,
    }
    assert Counter(row["item_id"] for row in data["supplier_catalog"]) == {
        row["item_id"]: 12 for row in data["equipment"]
    }
    manifest = json.loads((importer.DEFAULT_PACK / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["simulated"] is True
    expected_files = {"manifest.json", *(meta["file"] for meta in manifest["tables"].values())}
    assert {path.relative_to(importer.DEFAULT_PACK).as_posix()
            for path in importer.DEFAULT_PACK.rglob("*") if path.is_file()} == expected_files


def test_default_dry_run_requires_no_private_package_and_never_imports(monkeypatch, capsys):
    original_is_dir = Path.is_dir

    def without_private_package(path):
        if "ProcurePlan_Solar_Codex_Pack" in path.parts:
            return False
        return original_is_dir(path)

    def reject_import(*_args):
        pytest.fail("Validation must not write database records or credentials")

    monkeypatch.setattr(Path, "is_dir", without_private_package)
    monkeypatch.setattr(importer, "import_pack", reject_import)
    assert importer.main(["--dry-run"]) == 0
    result = capsys.readouterr().out
    assert "no database or credential files changed" in result
    assert "'accounts': 84" in result and "'catalog_offers': 504" in result


def test_explicit_external_pack_remains_supported(tmp_path, capsys):
    external = tmp_path / "external demo"
    shutil.copytree(importer.DEFAULT_PACK, external)
    assert importer.main(["--pack", str(external), "--dry-run"]) == 0
    assert "sample_projects_checked_only" in capsys.readouterr().out


def test_portable_data_retains_manifest_hash_validation(tmp_path):
    altered = tmp_path / "altered"
    shutil.copytree(importer.DEFAULT_PACK, altered)
    equipment = altered / "datasets" / "equipment.csv"
    equipment.write_bytes(equipment.read_bytes() + b"\n")
    with pytest.raises(importer.PackError, match="SHA-256 differs"):
        importer.load_pack(altered)


def test_missing_demo_directory_has_actionable_error(tmp_path):
    with pytest.raises(importer.PackError, match="restore fixtures/v2_demo or pass --pack PATH"):
        importer.load_pack(tmp_path / "missing")
