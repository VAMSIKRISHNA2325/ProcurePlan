"""Explicit input contracts; monetary values never pass through binary floats."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Mutation(Input):
    expected_revision: int = Field(ge=1)


class Reason(Mutation):
    reason: str = Field(min_length=3, max_length=4000)


class Guardrails(Input):
    max_suppliers: int = Field(default=4, ge=1, le=20)
    contingency: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    coordination_cost: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    min_quality: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    latest_delivery: date | None = None
    gamma: float = Field(default=0, ge=0, allow_inf_nan=False)


class Priorities(Input):
    cost: float = Field(ge=0, allow_inf_nan=False)
    quality: float = Field(ge=0, allow_inf_nan=False)
    schedule: float = Field(ge=0, allow_inf_nan=False)
    risk: float = Field(ge=0, allow_inf_nan=False)
    experience: float = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def nonzero(self):
        if not self.cost + self.quality + self.schedule + self.risk:
            raise ValueError("At least one supplier priority must be positive; experience alone is invalid")
        return self


class ProjectCreate(Input):
    project_type: Literal["ground_mounted_solar", "custom"] = "ground_mounted_solar"
    reference_scope: list[dict[str, Any]] | None = None
    name: str = Field(min_length=3, max_length=180)
    capacity_dc: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    capacity_ac: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    location: str = Field(min_length=2, max_length=300)
    region: str = Field(min_length=2, max_length=100)
    budget: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    start_date: date
    target_date: date
    priorities: Priorities
    guardrails: Guardrails = Field(default_factory=Guardrails)

    @model_validator(mode="after")
    def dates(self):
        if self.project_type == "custom":
            lines = self.reference_scope
            if (
                not lines
                or len(lines) > 100
                or any(
                    not isinstance(line.get("id"), str)
                    or not line["id"]
                    or not isinstance(line.get("description"), str)
                    or not line["description"]
                    or not isinstance(line.get("mandatory"), bool)
                    for line in lines
                )
                or len({line["id"] for line in lines}) != len(lines)
            ):
                raise ValueError("Custom brief requires unique scope IDs, descriptions and mandatory flags")
        if self.target_date <= self.start_date:
            raise ValueError("Target date must follow project start")
        if self.capacity_ac > self.capacity_dc:
            raise ValueError("AC capacity cannot exceed DC capacity")
        if self.guardrails.contingency >= self.budget:
            raise ValueError("Contingency must be below the budget")
        return self


class ProjectPatch(Mutation):
    name: str | None = Field(default=None, min_length=3, max_length=180)
    capacity_dc: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=4)
    capacity_ac: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=4)
    location: str | None = Field(default=None, min_length=2, max_length=300)
    region: str | None = Field(default=None, min_length=2, max_length=100)
    budget: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    start_date: date | None = None
    target_date: date | None = None


class PreferenceCreate(Mutation):
    priorities: Priorities
    guardrails: Guardrails
    reason: str = Field(min_length=3, max_length=4000)


class Deadline(Mutation):
    deadline: datetime
    reason: str = Field(min_length=3, max_length=4000)

    @field_validator("deadline")
    @classmethod
    def timezone(cls, value):
        if value.tzinfo is None:
            raise ValueError("Deadline must include a timezone")
        return value


class TenderCreate(Deadline):
    org_ids: list[str] = Field(min_length=1, max_length=20)


class BidCreate(Mutation):
    data: dict[str, Any]
    total: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    materials: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    fee: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    works: Decimal = Field(ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode="after")
    def money(self):
        if self.total != self.materials + self.fee + self.works:
            raise ValueError("Total must equal materials + contractor fee + works")
        return self


class Clarification(Mutation):
    message: str = Field(min_length=3, max_length=4000)
    org_id: str | None = None


class Adjustment(Input):
    id: str = Field(min_length=1)
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    scope_id: str
    reason: str = Field(min_length=3, max_length=4000)


class BidEvaluation(Input):
    bid_id: str
    technical_scores: dict[str, float]
    compliant: bool
    adjustments: list[Adjustment] = Field(default_factory=list)
    reason: str = Field(min_length=3, max_length=4000)

    @field_validator("technical_scores")
    @classmethod
    def scores(cls, value):
        if not value or any(not 0 <= score <= 100 for score in value.values()):
            raise ValueError("Every technical score must be finite and between 0 and 100")
        return value


class TenderEvaluation(Mutation):
    evaluations: list[BidEvaluation] = Field(min_length=1, max_length=20)


class ContractorAward(Reason):
    bid_id: str
    run_id: str


class BoqLine(Input):
    id: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=2, max_length=300)
    category: str = Field(min_length=1, max_length=100)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit: str = Field(min_length=1, max_length=40)
    specification: str = Field(min_length=2, max_length=4000)
    activity_id: str | None = None
    mandatory: bool = False
    dependencies: list[str] = Field(default_factory=list)
    responsibility: str = Field(default="contractor", min_length=1)
    staging_days: int = Field(default=0, ge=0)
    safety_days: int = Field(default=0, ge=0)
    approval_days: int = Field(default=0, ge=0)


class BoqCreate(Mutation):
    lines: list[BoqLine] = Field(min_length=1, max_length=500)
    change_summary: str = Field(min_length=3, max_length=4000)


class Approval(Reason):
    decision: Literal["approve", "reject", "request_changes"]


class RfqCreate(Mutation):
    boq_id: str
    package: str = Field(min_length=2, max_length=160)
    line_ids: list[str] = Field(min_length=1, max_length=100)
    org_ids: list[str] = Field(min_length=1, max_length=20)
    deadline: datetime
    warranty: int = Field(ge=0, le=600)
    documents: list[str] = Field(default_factory=list, max_length=20)
    required_certificates: list[str] | None = None

    @field_validator("deadline")
    @classmethod
    def timezone(cls, value):
        return Deadline.timezone(value)


class Amendment(Deadline):
    data: dict[str, Any]


class QuoteLine(Input):
    line_id: str
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    unit: str = Field(min_length=1, max_length=40)
    unit_rate: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    tax: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    freight: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)
    discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=2)


class QuoteData(Input):
    lines: list[QuoteLine] = Field(min_length=1, max_length=100)
    criteria: dict[str, float]
    lead_days: int = Field(ge=0, le=3650)
    warranty_months: int = Field(ge=0, le=600)
    capacity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    valid_until: date
    compliant: bool
    terms: str = Field(min_length=2, max_length=4000)
    change_summary: str = Field(min_length=3, max_length=4000)
    documents: list[str] = Field(default_factory=list)

    @field_validator("criteria")
    @classmethod
    def numbers(cls, value):
        import math

        if not value or any(not math.isfinite(number) or number < 0 for number in value.values()):
            raise ValueError("Criteria must be finite nonnegative values")
        return value


class QuoteCreate(Mutation):
    data: QuoteData
    total: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class Negotiation(Mutation):
    org_id: str
    message: str = Field(min_length=3, max_length=4000)


class Criterion(Input):
    id: str
    group: Literal["cost", "quality", "schedule", "risk"]
    direction: Literal["cost", "benefit"]


class AhpGroup(Input):
    id: Literal["cost", "quality", "schedule", "risk"]
    matrix: list[list[float]]
    criterion_ids: list[str] = Field(min_length=1, max_length=7)


class AhpCreate(Mutation):
    groups: list[AhpGroup] = Field(min_length=1, max_length=4)
    criteria: list[Criterion] = Field(min_length=1, max_length=7)


class RankCreate(Mutation):
    ahp_run_id: str


class PortfolioCreate(Mutation):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    selections: dict[str, str] | None = None
    reason: str | None = Field(default=None, min_length=3, max_length=4000)
    disclosures: dict[str, Any] = Field(default_factory=dict)


class Activity(Input):
    id: str
    name: str = Field(min_length=2)
    duration: int = Field(ge=0)
    earliest_start: date | None = None
    predecessors: list[str | dict[str, Any]] = Field(default_factory=list)


class ScheduleLink(Input):
    line_id: str
    activity_id: str
    staging_days: int = Field(default=0, ge=0)
    lead_days: int = Field(default=0, ge=0)
    safety_days: int = Field(default=0, ge=0)
    approval_days: int = Field(default=0, ge=0)


class ScheduleCreate(Mutation):
    activities: list[Activity] = Field(min_length=1, max_length=500)
    links: list[ScheduleLink] = Field(min_length=1, max_length=500)
    change_summary: str = Field(min_length=3, max_length=4000)


class PurchaseOrderCreate(Mutation):
    portfolio_id: str


class PoAmend(Reason):
    data: dict[str, Any]


class DeliveryCreate(Mutation):
    line_id: str
    status: Literal["PRODUCTION", "DISPATCHED", "IN_TRANSIT", "DELIVERED"]
    data: dict[str, Any]


class ReceiptCreate(Mutation):
    line_id: str
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    received_date: date
    replacement_for: str | None = None


class InspectionCreate(Reason):
    accepted: Decimal = Field(ge=0, max_digits=18, decimal_places=4)
    rejected: Decimal = Field(ge=0, max_digits=18, decimal_places=4)
