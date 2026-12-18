"""Independent canonical demo oracles for the V2 calculations.

The portable CSV fixture is included in every checkout. These calculation tests
never read or print the demo credential table.
"""

import csv
from pathlib import Path

from app.v2_calculations import generate_bom, group_supplier_pairs, rank_contractors, rank_suppliers


PACK = Path(__file__).resolve().parents[2] / "fixtures" / "v2_demo" / "datasets"


def table(name):
    with (PACK / f"{name}.csv").open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def fixture_data():
    categories = {row["category_id"]: row for row in table("categories")}
    equipment = {row["item_id"]: row for row in table("equipment")}
    rules = table("bom_rules")
    projects = table("sample_projects")
    return categories, equipment, rules, projects


def project_weights(project):
    return {key: project[f"{key}_weight_pct"] for key in ("cost", "quality", "schedule", "risk")}


def test_ten_sample_boms_match_every_line_quantity_and_total():
    categories, equipment, rules, projects = fixture_data()
    expected = {
        (row["project_id"], row["item_id"]): row for row in table("sample_bom_expected")
    }
    actual_rows = 0
    for project in projects:
        result = generate_bom(
            categories[project["category_id"]],
            rules,
            equipment,
            ac_mw=project["ac_mw"],
            dc_ac_ratio=project["dc_ac_ratio"],
            site_acres=project["site_acres"],
            include_water=project["include_water_option"] == "True",
            include_rental=project["include_rental_option"] == "True",
        )
        actual_rows += len(result["lines"])
        expected_for_project = {
            key[1]: row for key, row in expected.items() if key[0] == project["project_id"]
        }
        assert {line["item_id"] for line in result["lines"]} == set(expected_for_project)
        for line in result["lines"]:
            row = expected_for_project[line["item_id"]]
            assert line["unit"] == row["unit"]
            assert float(line["quantity"]) == float(row["expected_quantity"])
            assert abs(float(line["estimated_unit_inr"]) - float(row["indicative_unit_inr"])) < 1e-8
            assert abs(float(line["estimated_line_total_inr"]) - float(row["indicative_line_total_inr"])) < 1e-6
    assert actual_rows == 329


def test_ten_sample_contractor_cohorts_and_scores_match_oracle():
    categories, _, _, projects = fixture_data()
    contractors = table("contractors")
    capabilities = {(r["contractor_id"], r["category_id"]): r for r in table("contractor_categories")}
    histories = {(r["contractor_id"], r["category_id"]): r for r in table("contractor_history")}
    regions = {(r["contractor_id"], r["region"]): r for r in table("contractor_regions")}
    expected = {}
    for row in table("expected_contractor_ranking"):
        expected.setdefault(row["project_id"], []).append(row)
    for project in projects:
        cid = project["category_id"]
        rows = []
        for contractor in contractors:
            key = (contractor["contractor_id"], cid)
            region = regions.get((contractor["contractor_id"], project["region"]))
            rows.append(
                {
                    **contractor,
                    **capabilities.get(key, {}),
                    **histories.get(key, {}),
                    "region": project["region"],
                    "serviceable": region["serviceable"] if region else False,
                    "typical_min_days": categories[cid]["typical_min_days"],
                }
            )
        result = rank_contractors(rows, project, project_weights(project))
        oracle = sorted(expected[project["project_id"]], key=lambda item: int(item["rank"]))
        assert result["eligible_count"] == len(oracle) == 15
        assert [row["external_id"] for row in result["rankings"]] == [
            row["contractor_id"] for row in oracle
        ]
        assert [row["external_id"] for row in result["top_five"]] == [
            row["contractor_id"] for row in oracle[:5]
        ]
        for actual, recorded in zip(result["rankings"], oracle):
            assert abs(actual["score"] - float(recorded["factor_rating_0_to_1"])) < 1e-8


def test_all_sample_supplier_topsis_ranks_match_oracle():
    categories, equipment, rules, projects = fixture_data()
    offers = {}
    for row in table("supplier_catalog"):
        offers.setdefault(row["item_id"], []).append(row)
    expected = {}
    for row in table("expected_supplier_ranking"):
        expected.setdefault((row["project_id"], row["item_id"]), []).append(row)
    comparisons = 0
    for project in projects:
        bom = generate_bom(
            categories[project["category_id"]],
            rules,
            equipment,
            ac_mw=project["ac_mw"],
            dc_ac_ratio=project["dc_ac_ratio"],
            site_acres=project["site_acres"],
            include_water=project["include_water_option"] == "True",
            include_rental=project["include_rental_option"] == "True",
        )
        for line in bom["lines"]:
            candidates = [
                {
                    "supplier_id": offer["supplier_id"],
                    "offer_id": offer["offer_id"],
                    "unit_price": offer["indicative_landed_unit_inr"],
                    "quality": offer["quality_score_100"],
                    "lead_days": offer["lead_days"],
                    "risk": offer["risk_score_1_to_5"],
                }
                for offer in offers[line["item_id"]]
            ]
            result = rank_suppliers(candidates, line["quantity"], project_weights(project))
            oracle = sorted(
                expected[(project["project_id"], line["item_id"])],
                key=lambda item: int(item["rank"]),
            )
            assert len(result["rankings"]) == len(oracle) == 12
            assert [row["external_id"] for row in result["rankings"]] == [
                row["supplier_id"] for row in oracle
            ]
            for actual, recorded in zip(result["rankings"], oracle):
                assert abs(actual["score"] - float(recorded["topsis_score_0_to_1"])) < 1e-8
            comparisons += len(oracle)
    assert comparisons == 3948


def test_grouped_top_five_requests_match_independent_fixture():
    categories, equipment, rules, projects = fixture_data()
    catalog = {}
    for row in table("supplier_catalog"):
        catalog.setdefault(row["item_id"], []).append(row)
    ranked_contractors = table("expected_contractor_ranking")
    expected_groups = table("expected_grouped_rfqs")
    for project in projects:
        bom = generate_bom(categories[project["category_id"]], rules, equipment,
            ac_mw=project["ac_mw"], dc_ac_ratio=project["dc_ac_ratio"], site_acres=project["site_acres"],
            include_water=project["include_water_option"] == "True",
            include_rental=project["include_rental_option"] == "True")
        pairs = []
        for line in bom["lines"]:
            offers = [{"supplier_id": offer["supplier_id"], "offer_id": offer["offer_id"],
                       "unit_price": offer["indicative_landed_unit_inr"],
                       "quality": offer["quality_score_100"], "lead_days": offer["lead_days"],
                       "risk": offer["risk_score_1_to_5"]} for offer in catalog[line["item_id"]]]
            result = rank_suppliers(offers, line["quantity"], project_weights(project))
            pairs.extend({"supplier_id": item["external_id"], "line_id": line["item_id"],
                          "offer_id": item["offer_id"]} for item in result["top_five"])
        groups = group_supplier_pairs(pairs)
        assert len(pairs) == len(bom["lines"]) * 5
        top_contractor = next(row["contractor_id"] for row in ranked_contractors
                              if row["project_id"] == project["project_id"] and row["rank"] == "1")
        oracle = {row["supplier_id"]: row for row in expected_groups
                  if row["project_id"] == project["project_id"] and row["example_contractor_id"] == top_contractor}
        assert set(groups) == set(oracle)
        for supplier, entries in groups.items():
            assert len(entries) == int(oracle[supplier]["line_count"])
            assert sorted(entry["line_id"] for entry in entries) == sorted(
                oracle[supplier]["item_ids_semicolon"].split(";"))
