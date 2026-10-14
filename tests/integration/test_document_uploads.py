"""Actual PostgreSQL upload limits, byte preservation and contextual permissions."""
from hashlib import sha256
from io import BytesIO

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document
from tests.integration.test_security_review import checked, review_case, upload  # noqa: F401

pytestmark = pytest.mark.integration


def test_large_jpeg_and_limit_preserve_private_bytes(dataset, client_factory):
    customer = client_factory("customer")
    other = client_factory("other-customer")
    policy = checked(customer.get("/api/v1/documents/policy"))
    assert policy["max_upload_bytes"] == 25 * 1024 * 1024
    assert {entry["extension"] for entry in policy["allowed_types"]} == {".pdf", ".png", ".jpg", ".jpeg"}
    # Synthetic signature-valid JPEG payload isolates transport/size behavior.
    # It is not a photograph or a claim of image decoding validation.
    contents = b"\xff\xd8\xffSIMULATED large-upload regression\n" + b"x" * (17 * 1024 * 1024)
    response = customer.post(
        "/api/v1/documents",
        data={"project_id": dataset["project"]["id"], "resource_kind": "project", "resource_id": dataset["project"]["id"]},
        files={"file": ("SIMULATED-large-photo.JPG", BytesIO(contents), "image/jpeg")},
    )
    document = checked(response)["document"]
    assert document["size"] == len(contents) and document["sha256"] == sha256(contents).hexdigest()
    download = customer.get(f"/api/v1/documents/{document['id']}/download")
    assert download.status_code == 200 and download.content == contents
    assert download.headers["cache-control"] == "private, no-store"
    assert other.get(f"/api/v1/documents/{document['id']}/download").status_code in {403, 404}


def test_oversized_upload_returns_actionable_error_without_storage(dataset, client_factory, database):
    customer = client_factory("customer")
    with Session(database) as db:
        before = db.scalar(select(func.count()).select_from(Document))
    contents = b"\xff\xd8\xff" + b"x" * (25 * 1024 * 1024)
    response = customer.post(
        "/api/v1/documents",
        data={"project_id": dataset["project"]["id"], "resource_kind": "project", "resource_id": dataset["project"]["id"]},
        files={"file": ("SIMULATED-too-large.jpg", BytesIO(contents), "image/jpeg")},
    )
    assert response.status_code == 413
    assert "Maximum file size: 25 MB" in response.json()["detail"]
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Document)) == before


def test_document_targets_follow_upload_permissions_and_submission_ownership(review_case):  # noqa: F811
    case = review_case
    path = f"/projects/{case.pid}/document-targets"
    targets = {role: case.get(role, path)["targets"] for role in ["customer", "contractor-1", "contractor-2", "supplier-1"]}
    assert {t["resource_kind"] for t in targets["customer"]} == {"project", "boq", "rfq"}
    assert {t["resource_kind"] for t in targets["contractor-1"]} == {"project", "bid", "boq", "rfq"}
    assert {t["resource_kind"] for t in targets["contractor-2"]} == {"bid"}
    own_bids = case.get("contractor-2", f"/tenders/{case.tender['id']}/bids")
    assert {t["resource_id"] for t in targets["contractor-2"]} == {b["id"] for b in own_bids}
    assert {t["resource_kind"] for t in targets["supplier-1"]} == {"quote", "rfq"}
    assert {t["resource_id"] for t in targets["supplier-1"] if t["resource_kind"] == "quote"} == {case.quotes[1]["id"]}
    selected = targets["contractor-2"][0]
    assert selected["label"].startswith("Your contractor proposal")
    assert upload(case.clients["contractor-2"], case.pid, selected["resource_kind"], selected["resource_id"]).status_code == 200
    assert case.clients["contractor-2"].get(f"/api/v1/projects/{case.dataset['other-project']['id']}/document-targets").status_code in {403, 404}
