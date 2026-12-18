"""Private PDF snapshots of saved V2 contractor records; exports never advance procurement."""

import base64
from datetime import date, datetime, timezone
import hashlib
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select

from app.core.commands import serialize
from app.core.db import get_db
from app.core.security import current_actor, require_role
from app.models import (
    Audit, Membership, Note, Organization, Profile, Project, User, V2Allocation, V2Bom, V2Category,
    V2SupplierRequest, V2Tender,
)
from app.modules.marketplace_v2 import (
    config, current_allocation, invitation, latest_bom, now, tender_windows, valid_confirmations,
)
from app.pdf_reports import render_bom, safe_pdf_filename

router = APIRouter(prefix="/api/v1/v2/invitations/{invitation_id}/exports", tags=["Private V2 PDFs"])
SNAPSHOT_KIND = "V2_PDF_EXPORT"


def reference(prefix, record):
    """Stable readable references without exposing internal UUIDs in business documents."""
    suffix = hashlib.sha256(record.id.encode()).hexdigest()[:8].upper()
    return f"{prefix}-{record.created_at:%y%m%d}-{suffix}"


def scope(db, actor, invitation_id):
    require_role(actor, "contractor")
    project, inv = invitation(db, actor, invitation_id)
    # The same project lock used by commands holds the saved version stable during rendering.
    project = db.scalar(select(Project).where(Project.id == project.id).with_for_update(read=True)
                        .execution_options(populate_existing=True))
    return project, inv


def person(db, org_id, role):
    return db.scalar(select(User).join(Membership, Membership.user_id == User.id)
                     .where(Membership.org_id == org_id, Membership.role == role,
                            Membership.active.is_(True), User.active.is_(True))
                     .order_by(User.created_at, User.id))


def common_payload(db, project, inv, proposal):
    cfg = config(db, project.id)
    customer = person(db, project.owner_org_id, "customer")
    author = db.get(User, proposal.actor_id)
    contractor_profile = db.scalar(select(Profile).where(Profile.org_id == inv.org_id, Profile.kind == "contractor"))
    contractor_name = (contractor_profile.data.get("contact_name") if contractor_profile else None)
    return {
        "project": {
            "reference": reference("PP", project), "name": project.name,
            "customer_name": customer.name if customer else "Not recorded",
            "customer_organization": db.get(Organization, project.owner_org_id).name,
            "contractor_name": contractor_name or (author.name if author else "Not recorded"),
            "contractor_organization": db.get(Organization, inv.org_id).name,
            "category": db.get(V2Category, cfg.category_id).name,
            "location": f"{project.location}, {project.region}",
            "capacity_ac_mw": str(project.capacity_ac), "budget_inr": str(cfg.budget_max_inr),
            "start_date": project.start_date.isoformat(), "target_date": project.target_date.isoformat(),
        },
        "proposal": {"reference": reference("BOM", proposal), "version": proposal.version,
                     "status": "Contractor Proposal — Saved Revision", "notes": proposal.reason},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "Contractor Proposal — Saved Revision",
    }


def bom_payload(db, project, inv, proposal):
    tender = db.get(V2Tender, inv.tender_id)
    baseline = db.get(V2Bom, tender.baseline_bom_id)
    original = {line["id"]: line for line in baseline.data["lines"]}
    lines = []
    for line in proposal.data["lines"]:
        base = original.get(line["id"])
        changes = []
        if base is not None:
            for key, label in (("quantity", "Quantity"), ("specification", "Specification"),
                               ("required_by", "Requirement date")):
                if str(line.get(key)) != str(base.get(key)):
                    previous = (date.fromisoformat(base[key]).strftime("%d %b %Y")
                                if key == "required_by" and base.get(key) else base.get(key))
                    changes.append(f"{label} changed from {previous}")
        if line.get("proposed_specification"):
            changes.append("Proposed specification for customer review: " + line["proposed_specification"]
                           + ". The catalog specification remains binding.")
        lines.append({key: line.get(key, "") for key in
                      ("item_id", "item_name", "group_name", "specification", "quantity", "unit", "required_by")}
                     | {"mandatory": base is not None, "remarks": "; ".join(changes)})
    payload = common_payload(db, project, inv, proposal)
    if inv.status == "SUPERSEDED":
        payload["status"] = "Superseded — Saved Contractor Proposal"
        payload["proposal"]["status"] = payload["status"]
    mandatory = sum(line["mandatory"] for line in lines)
    payload.update({"lines": lines, "summary": {"total_lines": len(lines), "mandatory_lines": mandatory,
                                               "added_lines": len(lines) - mandatory}})
    return payload


def saved_proposal(db, project, inv, proposal_version=None):
    proposal = latest_bom(db, project.id, inv.id)
    if not proposal:
        raise HTTPException(409, "Save a contractor proposal before downloading its BOM")
    if proposal_version is not None and proposal.version != proposal_version:
        raise HTTPException(409, "The saved proposal changed. Refresh and review the current version before downloading")
    return proposal


def pdf_response(data, snapshot_id, *, current=True):
    return Response(base64.b64decode(data["pdf_base64"]), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{data["filename"]}"',
        "X-Report-Snapshot-ID": snapshot_id, "X-Report-SHA256": data["sha256"],
        "X-Report-Status": "Current" if current else "Superseded archival snapshot",
        "Cache-Control": "private, no-store",
    })


def save_snapshot(db, actor, project, inv, proposal, family, payload, content, allocation=None):
    filename = safe_pdf_filename(project.name, family, proposal.version)
    data = {"family": family, "filename": filename, "proposal_id": proposal.id,
            "proposal_version": proposal.version, "allocation_id": allocation.id if allocation else None,
            "generated_at": payload["generated_at"], "status": payload["status"],
            "sources": serialize(payload), "pdf_base64": base64.b64encode(content).decode("ascii"),
            "sha256": hashlib.sha256(content).hexdigest()}
    snapshot = Note(project_id=project.id, resource_id=inv.id, org_id=inv.org_id,
                    kind=SNAPSHOT_KIND, data=data, actor_id=actor.user_id)
    db.add(snapshot)
    db.flush()
    db.add(Audit(project_id=project.id, actor_id=actor.user_id, org_id=actor.org_id,
                 action="v2.pdf.generated", data={"snapshot_id": snapshot.id, "family": family,
                                                  "proposal_id": proposal.id, "sha256": data["sha256"]}))
    db.commit()
    return pdf_response(data, snapshot.id)


@router.get("/bom.pdf")
def download_bom(invitation_id: str, proposal_version: int | None = Query(default=None, ge=1),
                 db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = scope(db, actor, invitation_id)
    proposal = saved_proposal(db, project, inv, proposal_version)
    payload = bom_payload(db, project, inv, proposal)
    return save_snapshot(db, actor, project, inv, proposal, "bom", payload, render_bom(payload))


def current_confirmation(db, project, inv, proposal, allocation_id=None):
    if inv.status not in {"SOURCING", "ACCEPTED", "BID_SUBMITTED"}:
        raise HTTPException(409, "Current sourcing is closed. Saved reports remain available in document history")
    allocation = db.scalar(select(V2Allocation).where(V2Allocation.invitation_id == inv.id,
                            V2Allocation.proposal_bom_id == proposal.id)
                            .order_by(V2Allocation.created_at.desc()).limit(1))
    if allocation_id is not None and (not allocation or allocation.id != allocation_id):
        raise HTTPException(409, "The saved allocation changed. Refresh before downloading the current report")
    current, reason = current_allocation(db, project, inv, allocation) if allocation else (False, "Build a feasible allocation")
    if not current:
        raise HTTPException(409, "Complete current supplier coverage and build an allocation before downloading: " + reason)
    by_line, counts = valid_confirmations(db, project, inv, proposal)
    if any(not entries for entries in by_line.values()):
        raise HTTPException(409, "Every proposal line needs a current full-quantity supplier confirmation")
    return allocation, by_line


def confirmation_payload(db, project, inv, proposal, allocation, by_line):
    payload = common_payload(db, project, inv, proposal)
    cfg = config(db, project.id)
    tender = db.get(V2Tender, inv.tender_id)
    acceptance_expired = inv.status == "SOURCING" and tender_windows(tender, cfg)["acceptance_deadline"] <= now()
    payload["status"] = ("Sourcing Confirmed — Acceptance Window Expired" if acceptance_expired else
                         "Sourcing Confirmed — Acceptance Pending" if inv.status == "SOURCING" else "Contractor Accepted")
    payload["acceptance_status"] = "Acceptance deadline passed" if acceptance_expired else inv.status
    mandatory = {line["id"] for line in db.get(V2Bom, tender.baseline_bom_id).data["lines"]}
    proposal_lines = {line["id"]: line for line in proposal.data["lines"]}
    entries = {entry["response"].id: entry for group in by_line.values() for entry in group}
    chosen = {item["response_id"] for item in allocation.data["selected"]}
    if not chosen <= entries.keys():
        raise HTTPException(409, "A selected confirmation changed during export. Review and rebuild the allocation")
    suppliers = {}
    for selected in allocation.data["selected"]:
        entry = entries[selected["response_id"]]
        response, offer = entry["response"], entry["offer"]
        request = db.get(V2SupplierRequest, entry["request_line"].request_id)
        data = response.data
        supplier = suppliers.get(offer.org_id)
        if supplier is None:
            org = db.get(Organization, offer.org_id)
            profile = db.scalar(select(Profile).where(Profile.org_id == offer.org_id, Profile.kind == "supplier"))
            details = profile.data if profile else {}
            supplier = {"name": details.get("name") or org.name, "organization": org.name,
                        "location": ", ".join(str(details[key]) for key in ("home_district", "home_region")
                                               if details.get(key)) or "Not recorded",
                        # Only directory contact fields are disclosed, never login/session records.
                        "contact": {"name": details.get("contact_name"), "email": details.get("contact_email"),
                                    "phone": details.get("contact_phone") or details.get("phone")}, "lines": []}
            suppliers[offer.org_id] = supplier
        line = proposal_lines[selected["line_id"]]
        supplier["lines"].append({
            "equipment": line["item_name"], "required_quantity": line["quantity"],
            "allocated_quantity": selected["quantity"], "unit": data["unit"],
            "specification": data["specification"], "brand": data["brand"], "model": data["model"],
            "unit_price_inr": data["unit_price_inr"], "included_charges_inr": data.get("included_charges_inr", "0"),
            "line_total_inr": selected["line_total_inr"], "lead_days": offer.lead_days,
            "delivery_date": data["delivery_date"], "confirmation_status": response.status,
            "warranty_months": data.get("warranty_months"), "commercial_conditions": data.get("commercial_conditions", ""),
            "remarks": data.get("remarks", ""), "rfq_reference": reference("RFQ", request),
            "quotation_reference": reference("QUO", response), "quotation_version": response.version,
            "confirmed_at": response.created_at.isoformat(), "valid_until": data["valid_until"],
        })
    alternatives = []
    for group in by_line.values():
        for entry in group:
            response, offer, line = entry["response"], entry["offer"], entry["line"]
            if response.id not in chosen:
                alternatives.append({"equipment": line["item_name"], "supplier": db.get(Organization, offer.org_id).name,
                                     "quantity": response.data["quantity"], "unit": response.data["unit"],
                                     "unit_price_inr": response.data["unit_price_inr"],
                                     "delivery_date": response.data["delivery_date"],
                                     "valid_until": response.data["valid_until"], "reference": reference("QUO", response)})
    allocations = list(db.scalars(select(V2Allocation).where(V2Allocation.invitation_id == inv.id)
                                  .order_by(V2Allocation.created_at, V2Allocation.id)))
    version = next(index + 1 for index, row in enumerate(allocations) if row.id == allocation.id)
    budget = cfg.budget_max_inr - project.works - project.fee - project.contingency
    contacted = set(db.scalars(select(V2SupplierRequest.supplier_org_id).where(
        V2SupplierRequest.invitation_id == inv.id, V2SupplierRequest.proposal_bom_id == proposal.id)))
    covered = {key for key, rows in by_line.items() if rows}
    payload.update({
        "allocation": {"reference": reference("ALLOC", allocation), "version": version,
                       "total_inr": str(allocation.total), "budget_inr": str(budget),
                       "remaining_inr": str(budget - allocation.total)},
        "coverage": {"mandatory_lines": len(mandatory), "covered_mandatory_lines": len(mandatory & covered),
                     "total_lines": len(proposal_lines), "covered_lines": len(covered),
                     "contacted_suppliers": len(contacted),
                     "confirmed_suppliers": len({entry["offer"].org_id for entry in entries.values()}),
                     "selected_suppliers": len(suppliers), "outstanding_mandatory_lines": len(mandatory - covered)},
        "deadlines": serialize(tender_windows(tender, cfg)), "suppliers": list(suppliers.values()),
        "alternatives": alternatives,
    })
    # Validate correspondence to the persisted allocation without introducing new financial rules.
    if sum((Decimal(item["line_total_inr"]) for item in allocation.data["selected"]), Decimal("0")) != allocation.total:
        raise HTTPException(409, "Saved allocation totals are inconsistent; rebuild the allocation")
    return payload


@router.get("/confirmation.pdf")
def download_confirmation(invitation_id: str, proposal_version: int | None = Query(default=None, ge=1),
                          allocation_id: str | None = None, db=Depends(get_db), actor=Depends(current_actor)):
    from app.pdf_reports import render_confirmation

    project, inv = scope(db, actor, invitation_id)
    proposal = saved_proposal(db, project, inv, proposal_version)
    allocation, by_line = current_confirmation(db, project, inv, proposal, allocation_id)
    payload = confirmation_payload(db, project, inv, proposal, allocation, by_line)
    return save_snapshot(db, actor, project, inv, proposal, "confirmation", payload,
                         render_confirmation(payload), allocation)


def snapshot_is_current(db, project, inv, snapshot):
    if inv.status == "SUPERSEDED":
        return False
    current = latest_bom(db, project.id, inv.id)
    if not current or snapshot.data["proposal_id"] != current.id:
        return False
    if snapshot.data["family"] == "confirmation":
        try:
            current_confirmation(db, project, inv, current, snapshot.data["allocation_id"])
        except HTTPException:
            return False
    return True


@router.get("")
def export_history(invitation_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = scope(db, actor, invitation_id)
    snapshots = db.scalars(select(Note).where(Note.kind == SNAPSHOT_KIND, Note.resource_id == inv.id,
                                             Note.org_id == actor.org_id).order_by(Note.created_at.desc()))
    return [{"id": row.id, "family": row.data["family"], "filename": row.data["filename"],
             "proposal_version": row.data["proposal_version"], "generated_at": row.data["generated_at"],
             "status": row.data["status"], "current": snapshot_is_current(db, project, inv, row)} for row in snapshots]


@router.get("/{snapshot_id}.pdf")
def historical_export(invitation_id: str, snapshot_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = scope(db, actor, invitation_id)
    try:
        identifier = str(UUID(snapshot_id))
    except ValueError:
        raise HTTPException(404, "Export unavailable") from None
    snapshot = db.get(Note, identifier)
    if not snapshot or snapshot.kind != SNAPSHOT_KIND or snapshot.org_id != actor.org_id or snapshot.resource_id != inv.id:
        raise HTTPException(404, "Export unavailable")
    return pdf_response(snapshot.data, snapshot.id, current=snapshot_is_current(db, project, inv, snapshot))
