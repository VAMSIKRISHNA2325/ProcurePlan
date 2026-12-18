"""Private procurement PDFs use saved PostgreSQL versions and preserve archived bytes."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import re
from uuid import uuid4

from pypdf import PdfReader
import pytest
from sqlalchemy import func, select, text as sql_text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import (
    Audit, Note, Profile, Project, V2Bom, V2Category, V2ContractorCapability, V2Equipment, V2Invitation,
    V2ProjectConfig, V2SupplierOffer, V2SupplierRequest, V2SupplierRequestLine, V2SupplierResponse, V2Tender,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def export_case(dataset, database):
    """Small independent catalog; no private pack or replacement demo identities."""
    def create(count=3):
        issued = datetime.now(timezone.utc)
        required_day = (issued + timedelta(days=120)).date()
        with Session(database, expire_on_commit=False) as db:
            category = V2Category(
                external_id="PDF-CAT", name="Simulated ground mount", mount_type="FIXED",
                min_ac_mw="0.1", max_ac_mw="5", default_dc_ac_ratio="1.2",
                planning_acres_per_mw_ac="4.8", inverter_kw="100", transformer_mva="1",
                typical_min_days=60, typical_max_days=180, description="Independent PDF fixture",
            )
            project = Project(
                owner_org_id=dataset["customer"]["org_id"], name="Punjab PDF / saved proposal",
                status="TENDER_OPEN", capacity_dc="0.6", capacity_ac="0.5",
                location="Amritsar, Simulated test site", region="Punjab", budget="1000000.00",
                works="10000.00", fee="2000.00", contingency="1000.00",
                start_date=(issued + timedelta(days=1)).date(), target_date=required_day,
                workflow_version=2, revision=9,
            )
            db.add_all([category, project])
            db.flush()
            contractor_profile = db.scalar(select(Profile).where(
                Profile.org_id == dataset["contractor-1"]["org_id"], Profile.kind == "contractor"))
            contractor_profile.data = {**contractor_profile.data,
                                       "committed_mw": "0", "quality_score_100": "90",
                                       "base_cost_index": "1", "risk_score_1_to_5": "1.5"}
            db.add(V2ContractorCapability(
                org_id=dataset["contractor-1"]["org_id"], category_id=category.id,
                external_contractor_id="PDF-CT001", min_project_ac_mw="0.1", max_project_ac_mw="5",
                category_expertise_100="90", similar_project_count=10, category_cost_index="1",
                duration_factor="1", feedback_score_100="90", history_on_time_pct="95",
            ))
            for supplier in ("supplier-1", "supplier-2"):
                profile = db.scalar(select(Profile).where(
                    Profile.org_id == dataset[supplier]["org_id"], Profile.kind == "supplier"))
                profile.data = {**profile.data, "home_region": "Punjab", "home_district": "Jalandhar"}
            db.add(V2ProjectConfig(
                project_id=project.id, category_id=category.id, site_acres="2.4", dc_ac_ratio="1.2",
                budget_min_inr="0", budget_max_inr="1000000.00", target_duration_days=119,
                tender_response_days=7, supplier_response_days=3,
                weights={"cost": "40", "quality": "30", "schedule": "20", "risk": "10"},
                options={"acceptance_response_days": 5, "max_suppliers": 3},
            ))
            lines, equipment_ids = [], {}
            for index in range(count):
                identifier = f"PDF-EQ{index + 1:03}"
                equipment = V2Equipment(
                    external_id=identifier, group_name="Solar equipment", name=f"Panel assembly {index + 1:02}",
                    unit="each", specification=f"Verified solar assembly {index + 1:02}; " +
                    "manufacturer mounting and electrical compatibility requirements " * 5,
                    indicative_base_landed_inr="93172.39",
                )
                db.add(equipment)
                db.flush()
                equipment_ids[identifier] = equipment.id
                lines.append({"id": identifier, "item_id": identifier, "item_name": equipment.name,
                              "group_name": equipment.group_name, "specification": equipment.specification,
                              "quantity": "4", "unit": "each", "required_by": required_day.isoformat(),
                              "estimated_unit_inr": "93172.39", "estimated_line_total_inr": "372689.56"})
                for supplier in ("supplier-1", "supplier-2"):
                    db.add(V2SupplierOffer(
                        external_id=f"{identifier}-{supplier}", external_supplier_id=supplier,
                        org_id=dataset[supplier]["org_id"], equipment_id=equipment.id,
                        unit="each", brand="Simulated Brand", model=f"Assembly-{index + 1:02}",
                        specification=equipment.specification, indicative_landed_unit_inr="125.25",
                        available_quantity="1000", lead_days=10, quality_score_100="90",
                        on_time_pct="95", risk_score_1_to_5="1.5", coverage={"regions": ["Punjab"]},
                        technically_compliant=True, active=True,
                    ))
            baseline = V2Bom(
                project_id=project.id, owner_key=project.id, scope="customer", version=1,
                status="CURRENT", data={"lines": deepcopy(lines[:-1])},
                reason="Independent shared customer requirements", actor_id=dataset["customer"]["user_id"],
            )
            db.add(baseline)
            db.flush()
            tender = V2Tender(
                project_id=project.id, baseline_bom_id=baseline.id, version=1,
                deadline=issued + timedelta(days=7), status="OPEN", actor_id=dataset["customer"]["user_id"],
                data={"supplier_deadline": (issued + timedelta(days=3)).isoformat(),
                      "acceptance_deadline": (issued + timedelta(days=5)).isoformat()},
            )
            db.add(tender)
            db.flush()
            invitation = V2Invitation(
                project_id=project.id, tender_id=tender.id, org_id=dataset["contractor-1"]["org_id"],
                status="SOURCING", revision=3,
            )
            competitor = V2Invitation(
                project_id=project.id, tender_id=tender.id, org_id=dataset["contractor-2"]["org_id"],
                status="PENDING",
            )
            db.add_all([invitation, competitor])
            db.flush()
            lines[0]["quantity"] = "7"
            lines[0]["estimated_line_total_inr"] = "652206.73"
            lines[0]["proposed_specification"] = "Higher rating proposed for customer review"
            proposal = V2Bom(
                project_id=project.id, invitation_id=invitation.id, source_bom_id=baseline.id,
                owner_key=invitation.id, scope="contractor", version=1, status="CURRENT",
                data={"lines": lines, "deviations": []}, reason="Saved fixture contractor addition and quantity review",
                actor_id=dataset["contractor-1"]["user_id"],
            )
            db.add(proposal)
            db.commit()
            return {"project_id": project.id, "invitation_id": invitation.id,
                    "competitor_invitation_id": competitor.id, "proposal_id": proposal.id,
                    "tender_id": tender.id, "lines": lines, "equipment_ids": equipment_ids,
                    "required_day": required_day, "issued": issued}
    return create


def export_url(case, suffix=""):
    return f"/api/v1/v2/invitations/{case['invitation_id']}/exports{suffix}"


def pdf_text(content):
    reader = PdfReader(BytesIO(content))
    return reader, [re.sub(r"\s+", " ", page.extract_text() or "") for page in reader.pages]


def domain_state(database, case):
    with Session(database) as db:
        project = db.get(Project, case["project_id"])
        invitation = db.get(V2Invitation, case["invitation_id"])
        return project.status, project.revision, invitation.status, invitation.revision


def command(client, endpoint, body):
    response = client.post(endpoint, json=body, headers={"Idempotency-Key": str(uuid4())})
    assert response.status_code == 200, response.text
    return response.json()


def project_revision(database, case):
    with Session(database) as db:
        return db.get(Project, case["project_id"]).revision


def source_and_allocate(case, contractor, client_factory, dataset, database, *, missing_last=False):
    """Use real supplier responses and the real portfolio feasibility endpoint."""
    with Session(database) as db:
        offers = list(db.scalars(select(V2SupplierOffer).order_by(V2SupplierOffer.external_id)))
        selected = [{"line_id": line["id"], "offer_id": offer.id}
                    for line in case["lines"] for offer in offers
                    if offer.equipment_id == case["equipment_ids"][line["id"]]]
    grouped = command(contractor, f"/api/v1/v2/invitations/{case['invitation_id']}/requests", {
        "selected": selected, "expected_revision": project_revision(database, case),
    })
    assert grouped["group_count"] == 2 and grouped["line_supplier_pair_count"] == len(case["lines"]) * 2
    responses = {}
    clients = {dataset[slug]["org_id"]: client_factory(slug) for slug in ("supplier-1", "supplier-2")}
    for request_id in grouped["request_ids"]:
        with Session(database) as db:
            request = db.get(V2SupplierRequest, request_id)
            supplier_org_id = request.supplier_org_id
            request_lines = list(db.scalars(select(V2SupplierRequestLine).where(
                V2SupplierRequestLine.request_id == request.id)))
            replies = []
            for row in request_lines:
                if missing_last and row.bom_line_id == case["lines"][-1]["id"]:
                    continue
                offer = db.get(V2SupplierOffer, row.offer_id)
                first_supplier = supplier_org_id == dataset["supplier-1"]["org_id"]
                replies.append({
                    "request_line_id": row.id, "status": "CONFIRMED", "quantity": row.data["line"]["quantity"],
                    "unit_price_inr": "125.25" if first_supplier else "130.00",
                    "brand": offer.brand, "model": offer.model, "specification": offer.specification,
                    "unit": "each", "delivery_date": case["required_day"].isoformat(),
                    "valid_until": (case["issued"] + timedelta(days=30)).isoformat(),
                    "included_charges_inr": "5.25" if first_supplier else "10.00",
                    "warranty_months": 24, "commercial_conditions": "Freight and taxes included in landed unit price",
                    "remarks": "Simulated current supplier confirmation",
                })
        saved = command(clients[supplier_org_id], f"/api/v1/v2/requests/{request_id}/responses", {
            "lines": replies, "expected_revision": project_revision(database, case),
        })
        with Session(database) as db:
            for reply in saved["responses"]:
                request_line = db.get(V2SupplierRequestLine, reply["request_line_id"])
                responses[(supplier_org_id, request_line.bom_line_id)] = reply["response_id"]
    if missing_last:
        return {"responses": responses, "requests": grouped["request_ids"], "supplier_clients": clients}
    selection = {line["id"]: responses[(dataset["supplier-1" if index == 0 else "supplier-2"]["org_id"], line["id"])]
                 for index, line in enumerate(case["lines"])}
    allocation = command(contractor, f"/api/v1/v2/invitations/{case['invitation_id']}/allocation", {
        "selection": selection, "reason": "Independent valid two-supplier portfolio",
        "expected_revision": project_revision(database, case),
    })
    assert Decimal(allocation["material_total_inr"]) == Decimal("1916.75")
    return {"allocation": allocation, "responses": responses, "requests": grouped["request_ids"],
            "supplier_clients": clients}


def test_bom_pdf_exports_current_complete_multipage_saved_proposal(export_case, client_factory, database):
    case = export_case(count=46)
    contractor = client_factory("contractor-1")
    before = domain_state(database, case)
    response = contractor.get(export_url(case, "/bom.pdf?proposal_version=1"))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"] == (
        'attachment; filename="ProcurePlan_Punjab_PDF_saved_proposal_BOM_Rev_1.pdf"'
    )
    assert response.content.startswith(b"%PDF-")
    reader, pages = pdf_text(response.content)
    text = " ".join(pages)
    assert len(reader.pages) >= 3
    assert all("ProcurePlan Solar" in page and "Simulated procurement" in page for page in pages)
    assert sum("Technical specification" in page for page in pages) >= 2
    assert "Contractor Proposal — Saved Revision" in text
    assert "Higher rating proposed for customer review" in text
    assert "Quantity changed from 4" in text
    assert "Contractor addition" in text and "Mandatory customer requirement" in text
    for index in range(46):
        assert f"Panel assembly {index + 1:02}" in text
    assert "93172.39" not in text and "93,172.39" not in text
    assert "652206.73" not in text and "6,52,206.73" not in text
    assert "₹10,00,000.00" in text
    assert "Equipment lines 46" in text and "Mandatory lines 45" in text and "Contractor additions 1" in text
    assert case["project_id"] not in text and case["proposal_id"] not in text
    assert domain_state(database, case) == before
    with Session(database) as db:
        snapshot = db.get(Note, response.headers["X-Report-Snapshot-ID"])
        assert snapshot.data["sources"]["lines"][0]["quantity"] == "7"
        assert snapshot.data["sources"]["summary"] == {"total_lines": 46, "mandatory_lines": 45, "added_lines": 1}
        assert db.scalar(select(func.count(Audit.id)).where(Audit.action == "v2.pdf.generated")) == 1
        for statement in ("UPDATE notes SET data = '{}' WHERE id = :id", "DELETE FROM notes WHERE id = :id"):
            with pytest.raises(DBAPIError):
                db.execute(sql_text(statement), {"id": snapshot.id})
                db.commit()
            db.rollback()


def test_bom_archives_retain_original_bytes_after_authorized_saved_revision(export_case, client_factory, database):
    case = export_case()
    contractor = client_factory("contractor-1")
    original = contractor.get(export_url(case, "/bom.pdf"))
    assert original.status_code == 200
    snapshot_id = original.headers["X-Report-Snapshot-ID"]
    assert contractor.get(export_url(case, "/bom.pdf?proposal_version=2")).status_code == 409
    revised = deepcopy(case["lines"])
    revised[0]["quantity"] = "8"
    change = contractor.patch(
        f"/api/v1/v2/invitations/{case['invitation_id']}/proposal",
        json={"lines": [{"id": line["id"], "quantity": line["quantity"],
                         "required_by": line["required_by"]} for line in revised],
              "reason": "Correct saved quantity before download", "expected_revision": 9},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert change.status_code == 200, change.text
    assert change.json()["version"] == 2
    assert contractor.get(export_url(case, "/bom.pdf?proposal_version=1")).status_code == 409
    history = contractor.get(export_url(case)).json()
    archived = next(row for row in history if row["id"] == snapshot_id)
    assert archived["current"] is False and archived["proposal_version"] == 1
    stored = contractor.get(export_url(case, f"/{snapshot_id}.pdf"))
    assert stored.status_code == 200
    assert stored.content == original.content
    assert stored.headers["X-Report-Status"] == "Superseded archival snapshot"
    current = contractor.get(export_url(case, "/bom.pdf?proposal_version=2"))
    assert current.status_code == 200
    assert "BOM_Rev_2.pdf" in current.headers["content-disposition"]
    with Session(database) as db:
        saved = db.get(Note, current.headers["X-Report-Snapshot-ID"])
        assert saved.data["sources"]["lines"][0]["quantity"] == "8"


@pytest.mark.parametrize("role", ["contractor-2", "customer", "other-customer", "supplier-1", "reviewer"])
def test_private_bom_and_archive_deny_other_organizations_and_roles(export_case, client_factory, role):
    case = export_case()
    owner = client_factory("contractor-1")
    report = owner.get(export_url(case, "/bom.pdf"))
    snapshot_id = report.headers["X-Report-Snapshot-ID"]
    outsider = client_factory(role)
    for suffix in ("", "/bom.pdf", f"/{snapshot_id}.pdf"):
        response = outsider.get(export_url(case, suffix))
        assert response.status_code in (403, 404), (role, suffix, response.text)
        assert "application/pdf" not in response.headers.get("content-type", "")


def test_bom_requires_a_saved_private_proposal(export_case, client_factory, database):
    case = export_case()
    contractor = client_factory("contractor-2")
    endpoint = f"/api/v1/v2/invitations/{case['competitor_invitation_id']}/exports/bom.pdf"
    assert contractor.get(endpoint).status_code == 409
    with Session(database) as db:
        assert db.scalar(select(func.count(Note.id)).where(Note.kind == "V2_PDF_EXPORT")) == 0


def test_confirmation_requires_complete_current_allocation_and_never_accepts(export_case, client_factory, database, dataset):
    case = export_case()
    contractor = client_factory("contractor-1")
    before = domain_state(database, case)
    incomplete = contractor.get(export_url(case, "/confirmation.pdf"))
    assert incomplete.status_code == 409
    assert domain_state(database, case) == before
    with Session(database) as db:
        assert db.scalar(select(func.count(Note.id)).where(Note.kind == "V2_PDF_EXPORT")) == 0
    sourced = source_and_allocate(case, contractor, client_factory, dataset, database)
    assert contractor.get(export_url(case, "/confirmation.pdf?proposal_version=2")).status_code == 409
    assert contractor.get(export_url(case, f"/confirmation.pdf?allocation_id={uuid4()}")).status_code == 409
    before_export = domain_state(database, case)
    report = contractor.get(export_url(case, "/confirmation.pdf?proposal_version=1&allocation_id=" +
                                        sourced["allocation"]["allocation_id"]))
    assert report.status_code == 200, report.text
    _, pages = pdf_text(report.content)
    text = " ".join(pages)
    assert "Supplier Confirmation & Procurement Allocation Report" in text
    assert "Sourcing Confirmed — Acceptance Pending" in text
    assert "Aster Solar" in text and "Gridline Systems" in text
    assert "Jalandhar" in text
    assert "₹1,916.75" in text and "₹9,87,000.00" in text and "₹9,85,083.25" in text
    assert "₹2,033.50" not in text  # Included charges are not added again to landed prices.
    assert "24" in text and "Freight and taxes included" in text
    assert "nonbinding" in text and "purchase orders" in text
    assert all(line["item_name"] in text for line in case["lines"])
    with Session(database) as db:
        payload = db.get(Note, report.headers["X-Report-Snapshot-ID"]).data["sources"]
        assert payload["coverage"] == {
            "mandatory_lines": 2, "covered_mandatory_lines": 2, "total_lines": 3, "covered_lines": 3,
            "contacted_suppliers": 2, "confirmed_suppliers": 2, "selected_suppliers": 2,
            "outstanding_mandatory_lines": 0,
        }
        assert len(payload["alternatives"]) == 3
        assert Decimal(payload["allocation"]["total_inr"]) == Decimal("1916.75")
        assert Decimal(payload["allocation"]["remaining_inr"]) == Decimal("985083.25")
        actual_lines = [line for supplier in payload["suppliers"] for line in supplier["lines"]]
        assert len(actual_lines) == 3
        assert sum((Decimal(line["included_charges_inr"]) * Decimal(line["allocated_quantity"])
                    for line in actual_lines), Decimal("0")) == Decimal("116.75")
    assert domain_state(database, case) == before_export
    assert before_export[2] == "SOURCING"
    accepted = command(contractor, f"/api/v1/v2/invitations/{case['invitation_id']}/respond", {
        "decision": "ACCEPT", "expected_revision": project_revision(database, case),
    })
    assert accepted["status"] == "ACCEPTED"
    accepted_report = contractor.get(export_url(case, "/confirmation.pdf"))
    assert accepted_report.status_code == 200
    assert "Contractor Accepted" in " ".join(pdf_text(accepted_report.content)[1])
    archived_pending = contractor.get(export_url(case, f"/{report.headers['X-Report-Snapshot-ID']}.pdf"))
    assert archived_pending.content == report.content


def test_expired_acceptance_window_is_labelled_without_changing_acceptance_gate(
    export_case, client_factory, database, dataset, monkeypatch,
):
    from app.modules import exports_v2, marketplace_v2

    case = export_case()
    contractor = client_factory("contractor-1")
    source_and_allocate(case, contractor, client_factory, dataset, database)
    after_window = case["issued"] + timedelta(days=6)
    monkeypatch.setattr(exports_v2, "now", lambda: after_window)
    monkeypatch.setattr(marketplace_v2, "now", lambda: after_window)
    before = domain_state(database, case)
    report = contractor.get(export_url(case, "/confirmation.pdf"))
    assert report.status_code == 200, report.text
    text = " ".join(pdf_text(report.content)[1])
    assert "Sourcing Confirmed — Acceptance Window Expired" in text
    assert "Acceptance deadline passed" in text
    assert "Acceptance Pending" not in text
    rejected = contractor.post(f"/api/v1/v2/invitations/{case['invitation_id']}/respond", json={
        "decision": "ACCEPT", "expected_revision": project_revision(database, case),
    }, headers={"Idempotency-Key": str(uuid4())})
    assert rejected.status_code == 409
    assert domain_state(database, case) == before


@pytest.mark.parametrize("change", ["quote", "proposal"])
def test_revision_blocks_current_report_but_retains_archived_confirmation(
    export_case, client_factory, database, dataset, change,
):
    case = export_case()
    contractor = client_factory("contractor-1")
    sourced = source_and_allocate(case, contractor, client_factory, dataset, database)
    original = contractor.get(export_url(case, "/confirmation.pdf"))
    assert original.status_code == 200, original.text
    snapshot_id = original.headers["X-Report-Snapshot-ID"]
    if change == "quote":
        with Session(database) as db:
            first_response_id = sourced["responses"][(dataset["supplier-1"]["org_id"], case["lines"][0]["id"])]
            original_response = db.get(V2SupplierResponse, first_response_id)
            request_line = db.get(V2SupplierRequestLine, original_response.request_line_id)
            request_id = request_line.request_id
            request_line_id = request_line.id
        command(sourced["supplier_clients"][dataset["supplier-1"]["org_id"]],
                f"/api/v1/v2/requests/{request_id}/responses", {
                    "lines": [{"request_line_id": request_line_id, "status": "DECLINED",
                               "remarks": "Revised availability after original confirmation"}],
                    "expected_revision": project_revision(database, case),
                })
    else:
        response = contractor.patch(f"/api/v1/v2/invitations/{case['invitation_id']}/proposal", json={
            "lines": [{"id": line["id"], "quantity": str(Decimal(line["quantity"]) + 1),
                       "required_by": line["required_by"]} for line in case["lines"]],
            "reason": "Revise required quantities after confirmation snapshot",
            "expected_revision": project_revision(database, case),
        }, headers={"Idempotency-Key": str(uuid4())})
        assert response.status_code == 200, response.text
    stale = contractor.get(export_url(case, "/confirmation.pdf"))
    assert stale.status_code == 409
    history = contractor.get(export_url(case)).json()
    assert next(row for row in history if row["id"] == snapshot_id)["current"] is False
    archived = contractor.get(export_url(case, f"/{snapshot_id}.pdf"))
    assert archived.content == original.content
    assert archived.headers["X-Report-Status"] == "Superseded archival snapshot"


def test_two_of_three_covered_lines_cannot_generate_a_complete_confirmation_report(
    export_case, client_factory, database, dataset,
):
    case = export_case()
    contractor = client_factory("contractor-1")
    source_and_allocate(case, contractor, client_factory, dataset, database, missing_last=True)
    readiness = contractor.get(f"/api/v1/v2/invitations/{case['invitation_id']}/readiness").json()
    assert readiness["covered_lines"] == 2 and readiness["total_lines"] == 3
    before = domain_state(database, case)
    assert contractor.get(export_url(case, "/confirmation.pdf")).status_code == 409
    assert domain_state(database, case) == before


@pytest.mark.parametrize("role", ["contractor-2", "customer", "other-customer", "supplier-1", "reviewer"])
def test_confirmation_report_denies_all_unauthorized_workspaces(export_case, client_factory, role):
    case = export_case()
    response = client_factory(role).get(export_url(case, "/confirmation.pdf"))
    assert response.status_code in (403, 404), response.text
    assert "application/pdf" not in response.headers.get("content-type", "")


@pytest.mark.parametrize("invalidity", ["expired", "technically_noncompliant", "superseded"])
def test_current_alternatives_exclude_expired_incompatible_or_superseded_quotes(
    export_case, client_factory, database, dataset, invalidity,
):
    case = export_case()
    contractor = client_factory("contractor-1")
    sourced = source_and_allocate(case, contractor, client_factory, dataset, database)
    primary = {line["id"]: sourced["responses"][(dataset["supplier-1"]["org_id"], line["id"])]
               for line in case["lines"]}
    command(contractor, f"/api/v1/v2/invitations/{case['invitation_id']}/allocation", {
        "selection": primary, "reason": "Use the first supplier and retain confirmed alternatives",
        "expected_revision": project_revision(database, case),
    })
    first = contractor.get(export_url(case, "/confirmation.pdf"))
    assert first.status_code == 200, first.text
    with Session(database) as db:
        second_org = dataset["supplier-2"]["org_id"]
        if invalidity == "superseded":
            request = db.scalar(select(V2SupplierRequest).where(
                V2SupplierRequest.invitation_id == case["invitation_id"],
                V2SupplierRequest.supplier_org_id == second_org))
            request.status = "SUPERSEDED"
        elif invalidity == "technically_noncompliant":
            for offer in db.scalars(select(V2SupplierOffer).where(V2SupplierOffer.org_id == second_org)):
                offer.technically_compliant = False
        else:
            for line in case["lines"]:
                response = db.get(V2SupplierResponse, sourced["responses"][(second_org, line["id"])])
                db.add(V2SupplierResponse(
                    request_line_id=response.request_line_id, version=2, status="CONFIRMED",
                    data={**response.data, "valid_until": (case["issued"] - timedelta(days=1)).isoformat()},
                    actor_id=dataset["supplier-2"]["user_id"],
                ))
        db.commit()
    assert contractor.get(export_url(case, "/confirmation.pdf")).status_code == 409
    command(contractor, f"/api/v1/v2/invitations/{case['invitation_id']}/allocation", {
        "selection": primary, "reason": "Refresh after alternative quotation ceased to qualify",
        "expected_revision": project_revision(database, case),
    })
    refreshed = contractor.get(export_url(case, "/confirmation.pdf"))
    assert refreshed.status_code == 200, refreshed.text
    with Session(database) as db:
        payload = db.get(Note, refreshed.headers["X-Report-Snapshot-ID"]).data["sources"]
        assert payload["alternatives"] == []
        assert payload["coverage"]["confirmed_suppliers"] == payload["coverage"]["selected_suppliers"] == 1
        assert Decimal(payload["allocation"]["total_inr"]) == Decimal("1878.75")
    assert "Gridline Systems" not in " ".join(pdf_text(refreshed.content)[1])
