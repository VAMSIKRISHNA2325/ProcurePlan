"""Independent PDF text, pagination and safe attachment filename checks."""

from io import BytesIO

from pypdf import PdfReader
import pytest

from app.pdf_reports import render_bom, render_confirmation, safe_pdf_filename


def bom_payload(line_count=55):
    return {
        "project": {
            "reference": "PP-20261214-ACADEMIC", "name": "Punjab <Solar> & Materials",
            "customer_name": "Customer Case", "customer_organization": "Project Owner",
            "contractor_name": "Contractor Case", "contractor_organization": "EPC Case",
            "category": "Ground mounted solar", "location": "Amritsar, Punjab",
            "capacity_ac_mw": "0.5000", "budget_inr": "10000000.25",
            "start_date": "2026-12-16", "target_date": "2027-05-25",
        },
        "proposal": {"reference": "PROPOSAL-ACADEMIC", "version": 3,
                     "status": "SOURCING", "notes": "Saved changes <review> & retain customer requirements."},
        "generated_at": "2026-12-14T06:00:00+00:00",
        "status": "Contractor Proposal — Saved Revision",
        "lines": [{"item_id": f"ITEM-{index:03d}", "item_name": f"Material Case {index:03d}",
                   "group_name": "Solar equipment", "specification": "Rated <550 W> & outdoor duty; " * 9,
                   "quantity": "125.2500", "unit": "each", "required_by": "2027-02-15",
                   "mandatory": index <= 52, "remarks": "Proposed higher rating — customer review required."}
                  for index in range(1, line_count + 1)],
        "summary": {"total_lines": line_count, "mandatory_lines": min(52, line_count),
                    "added_lines": max(0, line_count - 52)},
    }


def test_bom_pdf_has_every_saved_line_wrapped_headers_and_indian_formatting():
    content = render_bom(bom_payload())
    reader = PdfReader(BytesIO(content))
    assert content.startswith(b"%PDF-")
    assert len(reader.pages) >= 3
    texts = [page.extract_text() for page in reader.pages]
    complete = "\n".join(texts)
    assert "Punjab <Solar> & Materials" in complete
    assert "₹1,00,00,000.25" in complete
    assert "14 Dec 2026, 11:30 AM IST" in complete
    assert "15 Feb 2027" in complete
    assert "125.25" in complete
    assert "Contractor addition" in complete
    assert "Mandatory customer requirement" in complete
    for index in range(1, 56):
        assert f"Material Case {index:03d}" in complete
    for index, (page, text) in enumerate(zip(reader.pages, texts, strict=True), 1):
        assert "ProcurePlan Solar" in text and f"Page {index}" in text
        assert "Simulated procurement" in text
        assert float(page.mediabox.width) > float(page.mediabox.height)
        if "Material Case" in text:
            assert "Technical specification" in text
    assert "Supplier" not in complete


def test_extremely_long_single_specification_splits_without_losing_text():
    payload = bom_payload(1)
    payload["lines"][0]["specification"] = "LONG_SPECIFICATION " * 1100 + "FINAL_SPECIFICATION_MARKER"
    reader = PdfReader(BytesIO(render_bom(payload)))
    assert len(reader.pages) > 1
    complete = "\n".join(page.extract_text() for page in reader.pages)
    assert "FINAL_SPECIFICATION_MARKER" in complete
    assert "BOM summary" in complete
    assert "Rated <550 W>" not in complete


def test_pdf_filename_is_safe_bounded_and_uses_the_saved_revision():
    name = safe_pdf_filename('../Punjab\\Solar\r\nInjected: x"?', "bom", 3)
    assert name == "ProcurePlan_Punjab_Solar_Injected_x_BOM_Rev_3.pdf"
    assert len(safe_pdf_filename("Solar" * 100, "confirmation", 12)) < 160
    assert safe_pdf_filename("₹", "bom", 1) == "ProcurePlan_Project_BOM_Rev_1.pdf"
    for kind, revision in (("unknown", 1), ("bom", 0), ("bom", True), ("bom", "1\r\n")):
        with pytest.raises(ValueError):
            safe_pdf_filename("Project", kind, revision)


def confirmation_payload():
    payload = bom_payload(1)
    payload.update({
        "status": "Sourcing Confirmed — Acceptance Pending", "acceptance_status": "SOURCING",
        "allocation": {"reference": "ALLOC-ACADEMIC", "version": 2, "total_inr": "1916.75",
                       "budget_inr": "987000", "remaining_inr": "985083.25"},
        "coverage": {"mandatory_lines": 2, "covered_mandatory_lines": 2, "total_lines": 2,
                     "covered_lines": 2, "contacted_suppliers": 3, "confirmed_suppliers": 3,
                     "selected_suppliers": 2, "outstanding_mandatory_lines": 0},
        "deadlines": {"supplier_deadline": "2026-12-20T11:00:00+00:00",
                      "acceptance_deadline": "2026-12-22T11:00:00+00:00",
                      "bid_deadline": "2026-12-24T11:00:00+00:00"},
        "suppliers": [{"name": "Aster <Solar> & Co", "organization": "Aster Solar",
                       "location": "Jalandhar, Punjab", "contact": {"name": "Supply Contact",
                       "email": "contact@example.test", "phone": "+91 0000000000"},
                       "lines": [{"equipment": "Module Case", "required_quantity": "5",
                                  "allocated_quantity": "5", "unit": "each",
                                  "specification": "Outdoor <550 W> & guarded terminals",
                                  "brand": "Fixture", "model": "Module-1", "unit_price_inr": "200.25",
                                  "included_charges_inr": "10.25", "line_total_inr": "1001.25",
                                  "lead_days": 10, "delivery_date": "2027-01-15", "confirmation_status": "CONFIRMED",
                                  "warranty_months": 24, "commercial_conditions": "Freight and taxes included",
                                  "remarks": "Keep <dry> & inspect", "rfq_reference": "RFQ-CASE-1",
                                  "quotation_reference": "QUOTE-CASE-1", "quotation_version": 4,
                                  "confirmed_at": "2026-12-14T05:00:00+00:00",
                                  "valid_until": "2027-01-14T18:30:00+00:00"}]},
                      {"name": "Gridline Systems", "organization": "Gridline Systems",
                       "location": "Amritsar, Punjab", "contact": {},
                       "lines": [{"equipment": "Cable Case", "required_quantity": "5",
                                  "allocated_quantity": "5", "unit": "m", "specification": "Outdoor cable",
                                  "brand": "Fixture", "model": "Cable-1", "unit_price_inr": "183.10",
                                  "included_charges_inr": "13.10", "line_total_inr": "915.50",
                                  "lead_days": 7, "delivery_date": "2027-01-15", "confirmation_status": "CONFIRMED",
                                  "warranty_months": None, "commercial_conditions": "", "remarks": "",
                                  "rfq_reference": "RFQ-CASE-2", "quotation_reference": "QUOTE-CASE-2",
                                  "quotation_version": 2, "confirmed_at": "2026-12-14T05:00:00+00:00",
                                  "valid_until": "2027-01-14T18:30:00+00:00"}]}],
        "alternatives": [{"equipment": "Module Case", "supplier": "Unselected Supplier",
                          "quantity": "5", "unit": "each", "unit_price_inr": "199.99",
                          "delivery_date": "2027-01-15", "valid_until": "2027-01-14T18:30:00+00:00",
                          "reference": "QUOTE-ALTERNATIVE-1"}],
    })
    return payload


def test_confirmation_pdf_separates_selected_totals_alternatives_and_included_charges():
    reader = PdfReader(BytesIO(render_confirmation(confirmation_payload())))
    text = " ".join("\n".join(page.extract_text() for page in reader.pages).split())
    assert "Supplier Confirmation & Procurement Allocation Report" in text
    assert "Sourcing Confirmed — Acceptance Pending" in text
    assert "Aster <Solar> & Co" in text and "Outdoor <550 W> & guarded terminals" in text
    assert "₹1,916.75" in text and text.count("₹1,916.75") == 1
    assert "₹116.75" in text and "₹2,033.50" not in text
    assert "₹9,87,000.00" in text and "₹9,85,083.25" in text
    assert "QUOTE-CASE-1" in text and "Quote revision 4" in text
    assert "15 Jan 2027" in text and "24 month warranty" in text
    assert "Freight and taxes included" in text and "contact@example.test" in text
    assert text.index("Other valid confirmed alternatives") < text.index("Unselected Supplier")
    assert "₹199.99" in text
    assert "preliminary and nonbinding" in text
    assert "authorized purchase orders are released" in text
    assert "does not accept the customer invitation" in text
    assert len(reader.pages) >= 3
    for index, page in enumerate(reader.pages, 1):
        assert f"Page {index}" in page.extract_text()


def test_confirmation_preserves_recorded_acceptance_and_a_missing_alternative_set():
    payload = confirmation_payload()
    payload["status"] = "Contractor Accepted"
    payload["acceptance_status"] = "ACCEPTED"
    payload["alternatives"] = []
    reader = PdfReader(BytesIO(render_confirmation(payload)))
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "Contractor Accepted" in text
    assert "No other current valid confirmed alternatives" in text
    assert "Unselected Supplier" not in text
