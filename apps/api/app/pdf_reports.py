"""Procurement PDFs rendered from caller-supplied, authoritative saved snapshots.

This module performs presentation only. Permission checks, current-version checks,
financial totals and snapshot persistence belong to the export API.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
import re
from threading import Lock
import unicodedata
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


_FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
_FONT_LOCK = Lock()
_FONT = "ProcurePlanNoto"
_BOLD = "ProcurePlanNotoBold"
_INK = colors.HexColor("#102A43")
_TEAL = colors.HexColor("#0F766E")
_MUTED = colors.HexColor("#526579")
_BORDER = colors.HexColor("#DCE4EA")
_PALE = colors.HexColor("#F4F7FA")
_MARGIN = 36
_PAGE = landscape(A4)
_WIDTH = _PAGE[0] - 2 * _MARGIN


def safe_pdf_filename(project_name: str, kind: str, version: int) -> str:
    """Return a bounded ASCII attachment name with no path or header characters."""
    labels = {"bom": "BOM", "confirmation": "Supplier_Confirmation"}
    if kind not in labels or isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError("A known PDF kind and positive saved revision are required")
    ascii_name = unicodedata.normalize("NFKD", str(project_name)).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9]+", "_", ascii_name).strip("_")[:90].rstrip("_") or "Project"
    return f"ProcurePlan_{name}_{labels[kind]}_Rev_{version}.pdf"


def _register_fonts() -> None:
    with _FONT_LOCK:
        if _FONT in pdfmetrics.getRegisteredFontNames():
            return
        pdfmetrics.registerFont(TTFont(_FONT, str(_FONT_DIR / "NotoSans-Regular.ttf")))
        pdfmetrics.registerFont(TTFont(_BOLD, str(_FONT_DIR / "NotoSans-Bold.ttf")))
        pdfmetrics.registerFontFamily(_FONT, normal=_FONT, bold=_BOLD, italic=_FONT, boldItalic=_BOLD)


def _styles() -> dict[str, ParagraphStyle]:
    _register_fonts()
    body = ParagraphStyle("ProcurementBody", fontName=_FONT, fontSize=9, leading=12,
                          textColor=_INK, spaceAfter=5, splitLongWords=True)
    return {
        "body": body,
        "title": ParagraphStyle("ProcurementTitle", parent=body, fontName=_BOLD,
                                fontSize=21, leading=27, spaceAfter=7),
        "section": ParagraphStyle("ProcurementSection", parent=body, fontName=_BOLD,
                                  fontSize=11, leading=15, spaceBefore=12, spaceAfter=7,
                                  keepWithNext=True),
        "status": ParagraphStyle("ProcurementStatus", parent=body, textColor=_TEAL,
                                 fontName=_BOLD, fontSize=9, leading=13, spaceAfter=12),
        "small": ParagraphStyle("ProcurementSmall", parent=body, fontSize=8, leading=11,
                                textColor=_MUTED),
        "label": ParagraphStyle("ProcurementLabel", parent=body, fontName=_BOLD,
                                fontSize=8, leading=11, textColor=_MUTED),
        "cell": ParagraphStyle("ProcurementCell", parent=body, fontSize=8, leading=11,
                               spaceAfter=0),
        "number": ParagraphStyle("ProcurementNumber", parent=body, fontSize=8, leading=11,
                                 spaceAfter=0, alignment=TA_RIGHT),
        "header": ParagraphStyle("ProcurementTableHeader", parent=body, fontName=_BOLD,
                                 fontSize=7.8, leading=11, textColor=colors.white, spaceAfter=0),
    }


def _text(value: object) -> str:
    raw = "Not provided" if value is None or value == "" else str(value)
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw)).replace("\n", "<br/>")


def _p(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(_text(value), style)


def _day(value: object) -> str:
    if not value:
        return "Not provided"
    try:
        parsed = date.fromisoformat(str(value)[:10])
        return parsed.strftime("%d %b %Y")
    except ValueError:
        return str(value)


def _instant(value: object) -> str:
    if not value:
        return "Not provided"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return _day(value)
        local = parsed.astimezone(ZoneInfo("Asia/Kolkata"))
        return local.strftime("%d %b %Y, %I:%M %p") + " IST"
    except ValueError:
        return str(value)


def _money(value: object) -> str:
    if value is None or value == "":
        return "Not recorded"
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            raise InvalidOperation
        formatted = format(amount.quantize(Decimal("0.01")), ".2f")
        whole, fraction = formatted.split(".")
        sign = "-" if whole.startswith("-") else ""
        whole = whole.lstrip("-")
        groups = [whole[-3:]]
        remaining = whole[:-3]
        while remaining:
            groups.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        return sign + "₹" + ",".join(groups) + "." + fraction
    except (InvalidOperation, ValueError):
        return "Not recorded"


def _quantity(value: object) -> str:
    try:
        result = format(Decimal(str(value)), "f")
        return result.rstrip("0").rstrip(".") if "." in result else result
    except (InvalidOperation, ValueError):
        return str(value or "Not provided")


def _table(headers: list[str], rows: list[list[object]], fractions: list[float], styles,
           numeric: tuple[int, ...] = ()) -> Table:
    widths = [fraction * _WIDTH / sum(fractions) for fraction in fractions]
    data = [[_p(label, styles["header"]) for label in headers]]
    data.extend([_p(value, styles["number"] if index in numeric else styles["cell"])
                 for index, value in enumerate(row)] for row in rows)
    table = Table(data, colWidths=widths, repeatRows=1, splitByRow=1, splitInRow=1,
                  hAlign="LEFT", spaceAfter=10)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _TEAL),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, _TEAL),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, _BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return table


def _metadata(pairs: list[tuple[str, object]], styles) -> Table:
    rows = []
    for offset in range(0, len(pairs), 2):
        cells = []
        for label, value in pairs[offset:offset + 2]:
            cells.extend([_p(label, styles["label"]), _p(value, styles["body"])])
        if len(cells) == 2:
            cells.extend(["", ""])
        rows.append(cells)
    table = Table(rows, colWidths=[94, _WIDTH / 2 - 94, 94, _WIDTH / 2 - 94],
                  hAlign="LEFT", splitInRow=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), _PALE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _project_story(payload: dict, title: str, styles) -> list:
    project, proposal = payload["project"], payload["proposal"]
    return [
        _p(title, styles["title"]),
        _p(payload.get("status") or proposal.get("status"), styles["status"]),
        _metadata([
            ("Project", project["name"]), ("Project reference", project["reference"]),
            ("Customer", project.get("customer_name")),
            ("Customer organization", project.get("customer_organization")),
            ("Contractor", project.get("contractor_name")),
            ("Contractor organization", project.get("contractor_organization")),
            ("Category", project.get("category")), ("Site", project.get("location")),
            ("Plant capacity", _quantity(project.get("capacity_ac_mw")) + " MW AC"),
            ("Customer budget", _money(project.get("budget_inr"))),
            ("Expected start", _day(project.get("start_date"))),
            ("Target completion", _day(project.get("target_date"))),
            ("Proposal", f"{proposal.get('reference', 'Saved proposal')} · Revision {proposal['version']}"),
            ("Generated", _instant(payload.get("generated_at"))),
        ], styles),
        Spacer(1, 12),
    ]


def _build(payload: dict, story: list) -> bytes:
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=_PAGE, leftMargin=_MARGIN, rightMargin=_MARGIN,
                                 topMargin=55, bottomMargin=48, title="ProcurePlan Solar procurement document",
                                 author="ProcurePlan Solar", subject="Simulated procurement · saved revision")

    def page(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(_TEAL)
        canvas.setLineWidth(2)
        canvas.line(_MARGIN, _PAGE[1] - 30, _MARGIN + 19, _PAGE[1] - 30)
        canvas.setFillColor(_INK)
        canvas.setFont(_BOLD, 11)
        canvas.drawString(_MARGIN + 27, _PAGE[1] - 34, "ProcurePlan Solar")
        canvas.setFont(_FONT, 7.5)
        canvas.setFillColor(_MUTED)
        canvas.drawRightString(_PAGE[0] - _MARGIN, _PAGE[1] - 33,
                               str(payload["project"]["reference"]))
        canvas.setStrokeColor(_BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(_MARGIN, 38, _PAGE[0] - _MARGIN, 38)
        canvas.setFont(_FONT, 7)
        canvas.drawString(_MARGIN, 25, "Simulated procurement · saved snapshot as of " +
                          _instant(payload.get("generated_at")))
        canvas.drawRightString(_PAGE[0] - _MARGIN, 25, f"Page {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=page, onLaterPages=page)
    return output.getvalue()


def render_bom(payload: dict) -> bytes:
    """Render every saved proposal line without exposing supplier prices."""
    styles = _styles()
    story = _project_story(payload, "Project Proposal — Bill of Materials", styles)
    story.append(_p("Equipment and material requirements", styles["section"]))
    rows = []
    for index, line in enumerate(payload["lines"], 1):
        origin = "Mandatory customer requirement" if line["mandatory"] else "Contractor addition"
        notes = origin + ("\n" + str(line["remarks"]) if line.get("remarks") else "")
        rows.append([index, str(line["item_name"]) + "\n" + str(line.get("group_name", "")),
                     line["specification"], _quantity(line["quantity"]), line["unit"],
                     _day(line.get("required_by")), notes])
    story.append(_table(["#", "Material / category", "Technical specification", "Quantity", "Unit",
                         "Need by", "Origin / proposed changes"], rows,
                        [24, 146, 230, 55, 40, 75, 200], styles, numeric=(0, 3)))
    story.append(_p("BOM summary", styles["section"]))
    summary = payload["summary"]
    story.append(_metadata([
        ("Equipment lines", summary["total_lines"]),
        ("Mandatory lines", summary["mandatory_lines"]),
        ("Contractor additions", summary["added_lines"]),
        ("Proposal revision", payload["proposal"]["version"]),
    ], styles))
    if payload["proposal"].get("notes"):
        story.append(_p("Proposal notes", styles["section"]))
        story.append(_p(payload["proposal"]["notes"], styles["body"]))
    story.extend([
        Spacer(1, 10), HRFlowable(width="100%", thickness=0.5, color=_BORDER), Spacer(1, 7),
        _p("This document records the referenced saved contractor proposal. Mandatory customer requirements "
           "remain applicable. Proposed changes require the existing review and approval process. "
           "A saved proposal is not an approved engineering BOQ or a purchase order.", styles["small"]),
    ])
    return _build(payload, story)


def render_confirmation(payload: dict) -> bytes:
    """Render the saved feasible selection and distinguish other valid confirmations."""
    styles = _styles()
    story = _project_story(payload, "Supplier Confirmation & Procurement Allocation Report", styles)
    allocation, coverage = payload["allocation"], payload["coverage"]
    deadlines = payload["deadlines"]
    story.append(_metadata([
        ("Allocation", f"{allocation['reference']} · Revision {allocation['version']}"),
        ("Acceptance status", payload.get("acceptance_status") or payload["status"]),
        ("Supplier replies by", _instant(deadlines.get("supplier_deadline"))),
        ("Contractor acceptance by", _instant(deadlines.get("acceptance_deadline"))),
        ("Contractor bid by", _instant(deadlines.get("bid_deadline"))),
    ], styles))
    story.append(_p("Procurement coverage", styles["section"]))
    story.append(_metadata([
        ("Mandatory lines", coverage["mandatory_lines"]),
        ("Covered mandatory lines", coverage["covered_mandatory_lines"]),
        ("All proposal lines", coverage["total_lines"]),
        ("All covered lines", coverage["covered_lines"]),
        ("Suppliers contacted", coverage["contacted_suppliers"]),
        ("Valid confirming suppliers", coverage["confirmed_suppliers"]),
        ("Selected suppliers", coverage["selected_suppliers"]),
        ("Outstanding mandatory lines", coverage["outstanding_mandatory_lines"]),
    ], styles))
    story.append(_p("Selected suppliers and confirmed equipment", styles["section"]))
    story.append(_p("Only the suppliers and quantities in this section form the referenced feasible allocation. "
                    "Other confirmed offers appear separately below.", styles["small"]))
    line_number = 0
    included_charges = Decimal("0")
    for supplier_number, supplier in enumerate(payload["suppliers"], 1):
        story.append(_p(f"{supplier_number}. {supplier['name']}", styles["section"]))
        contact = supplier.get("contact") or {}
        story.append(_metadata([
            ("Organization", supplier.get("organization")), ("Location", supplier.get("location")),
            ("Contact", contact.get("name")), ("Contact email", contact.get("email")),
            ("Contact phone", contact.get("phone")),
        ], styles))
        story.append(Spacer(1, 8))
        rows, quotation_rows = [], []
        for line in supplier["lines"]:
            line_number += 1
            equipment = str(line["equipment"]) + "\n" + str(line["specification"])
            model = " · ".join(str(line.get(key)) for key in ("brand", "model") if line.get(key))
            if model:
                equipment += "\n" + model
            quantities = ("Required: " + _quantity(line["required_quantity"]) + " " + str(line["unit"]) +
                          "\nAllocated: " + _quantity(line["allocated_quantity"]) + " " + str(line["unit"]))
            prices = (_money(line["unit_price_inr"]) + " / " + str(line["unit"]) +
                      "\nIncluded charges: " + _money(line.get("included_charges_inr")) + " / unit")
            delivery = (_day(line.get("delivery_date")) + "\nLead time: " +
                        str(line.get("lead_days", "Not recorded")) + " days")
            rows.append([line_number, equipment, quantities, prices, _money(line["line_total_inr"]), delivery])
            included_charges += (Decimal(str(line.get("included_charges_inr") or "0")) *
                                 Decimal(str(line["allocated_quantity"])))
            references = (str(line["rfq_reference"]) + "\n" + str(line["quotation_reference"]) +
                          " · Quote revision " + str(line["quotation_version"]))
            validity = (str(line["confirmation_status"]) + "\nConfirmed: " +
                        _instant(line.get("confirmed_at")) + "\nValid until: " +
                        _instant(line.get("valid_until")))
            warranty = ("Warranty not recorded" if line.get("warranty_months") is None else
                        str(line["warranty_months"]) + " month warranty")
            terms = [warranty]
            terms.extend(str(line[key]) for key in ("commercial_conditions", "remarks") if line.get(key))
            quotation_rows.append([line["equipment"], references, validity, "\n".join(terms)])
        story.append(_table(["#", "Equipment / confirmed specification", "Required / allocated", "Landed unit price",
                             "Landed line cost", "Confirmed delivery"], rows,
                            [25, 255, 110, 130, 90, 160], styles, numeric=(0, 4)))
        story.append(_table(["Equipment", "RFQ / quotation references", "Confirmation / validity",
                             "Warranty / commercial remarks"], quotation_rows,
                            [135, 180, 200, 255], styles))
    story.append(_p("Commercial summary — selected allocation", styles["section"]))
    story.append(_metadata([
        ("Total landed procurement cost", _money(allocation["total_inr"])),
        ("Available material budget", _money(allocation["budget_inr"])),
        ("Remaining material budget", _money(allocation["remaining_inr"])),
        ("Charges already included", _money(included_charges)),
    ], styles))
    story.append(_p("Quoted unit prices are landed prices. The stated quotation charges are already included "
                    "in those prices and are not added again to the procurement total. Taxes and transportation "
                    "are not presented as separate amounts where the saved quotations do not record a separate "
                    "breakdown. Customer planning provisions and contractor execution fees are excluded from "
                    "the selected material total.", styles["small"]))
    story.append(_p("Other valid confirmed alternatives — not selected", styles["section"]))
    alternatives = payload.get("alternatives") or []
    if alternatives:
        story.append(_p("These suppliers have valid confirmations for the listed requirements but are not selected "
                        "in this allocation. Their prices do not increase the selected procurement total.", styles["small"]))
        rows = [[entry["equipment"], entry["supplier"],
                 _quantity(entry["quantity"]) + " " + str(entry["unit"]), _money(entry["unit_price_inr"]),
                 _day(entry.get("delivery_date")), _instant(entry.get("valid_until")), entry["reference"]]
                for entry in alternatives]
        story.append(_table(["Equipment", "Alternative supplier", "Confirmed quantity", "Landed unit price",
                             "Delivery", "Quotation valid until", "Quotation reference"], rows,
                            [135, 150, 90, 90, 80, 120, 105], styles, numeric=(3,)))
    else:
        story.append(_p("No other current valid confirmed alternatives are recorded for this saved allocation.",
                        styles["body"]))
    if payload["proposal"].get("notes"):
        story.append(_p("Saved proposal notes", styles["section"]))
        story.append(_p(payload["proposal"]["notes"], styles["body"]))
    story.append(_p("Confirmation declaration", styles["section"]))
    story.append(_p("This report records supplier confirmations and the current feasible procurement allocation "
                    "for the referenced contractor proposal. These confirmations are preliminary and nonbinding "
                    "until the contractor is awarded the project and authorized purchase orders are released.",
                    styles["body"]))
    story.append(_p("Validity and selection status are recorded as of the generation time. This saved snapshot "
                    "does not accept the customer invitation, release a purchase order, or create a signed "
                    "agreement. Check the current sourcing workspace before taking a later commercial action.",
                    styles["small"]))
    return _build(payload, story)
