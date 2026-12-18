"""The displayed planning caps and the server's financial policy share one configuration."""

import pytest
from fastapi import HTTPException

from app.modules import marketplace_v2


def planning_body(works: str):
    return marketplace_v2.ProjectCreate(
        name="Simulated Punjab policy case", category_id="CAT01",
        location="Amritsar, Simulated site", region="Punjab", ac_mw="0.5",
        dc_ac_ratio="1.2", budget_min_inr="0", budget_max_inr="1000",
        target_duration_days=160, tender_response_days=7, supplier_response_days=3,
        cost_weight_pct=40, quality_weight_pct=30, schedule_weight_pct=20,
        risk_weight_pct=10, works_inr=works,
    )


def test_configurable_percentages_are_validated():
    assert marketplace_v2.parse_financial_limits({}) == {
        "works": 100, "fee": 100, "contingency": 100,
    }
    assert marketplace_v2.parse_financial_limits({"V2_WORKS_MAX_PCT": "60"})["works"] == 60
    for raw in ("-1", "101", "60.5", "invalid"):
        with pytest.raises(ValueError):
            marketplace_v2.parse_financial_limits({"V2_WORKS_MAX_PCT": raw})


def test_server_rejects_a_provision_above_the_configured_cap(monkeypatch):
    monkeypatch.setattr(marketplace_v2, "FINANCIAL_LIMITS", {
        "works": 60, "fee": 100, "contingency": 100,
    })
    with pytest.raises(HTTPException) as error:
        marketplace_v2.validate_planning(planning_body("700"))
    assert error.value.status_code == 422
    assert "60%" in str(error.value.detail)
    assert marketplace_v2.validate_planning(planning_body("600"))
