"""Structured output for the SPA reader. Amounts come back as the words in the document; Python
parses and adds them (the model never does arithmetic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Cite(BaseModel):
    clause: str | None = Field(None, description="Clause number as printed, e.g. '3.2' or 'Schedule 3'")
    page: int | None = Field(None, description="Page number from the [p.N] markers")
    quote: str = Field(..., max_length=220, description="Short verbatim snippet copied exactly from the text")


class DateItem(BaseModel):
    iso: str | None = Field(None, description="YYYY-MM-DD, only if the document states a specific date")
    cite: Cite


class Component(BaseModel):
    type: Literal["cash_at_close", "deferred", "contingent_earnout", "equity_issued", "seller_note",
                  "escrow_holdback", "other"]
    description: str = Field(..., max_length=160)
    amount_text: str | None = Field(None, max_length=120,
                                    description="The amount exactly as written, e.g. 'INR 1,250,000,000'")
    amount_is_maximum: bool = Field(False, description="True if the amount is a cap ('up to'), e.g. an earn-out")
    part_of_component: str | None = Field(None, description="For escrow/holdback carved out of another "
                                          "payment, that payment's type (e.g. 'cash_at_close'); else null")
    timing: str | None = Field(None, max_length=160)
    due_date: DateItem | None = Field(None, description="Payment date, only if a specific date is stated")
    conditions: str | None = Field(None, max_length=300)
    cite: Cite


class Adjustment(BaseModel):
    kind: Literal["working_capital", "net_debt", "cash", "leakage", "other"]
    description: str = Field(..., max_length=240)
    cite: Cite


class NonCompete(BaseModel):
    who: str = Field(..., max_length=160)
    duration_text: str | None = Field(None, max_length=60, description="As written, e.g. 'three (3) years'")
    scope: str | None = Field(None, max_length=200)
    cite: Cite


class SpaExtraction(BaseModel):
    buyer: str | None = None
    sellers: list[str] = []
    target: str | None = None
    signing_date: DateItem | None = None
    closing_date: DateItem | None = None
    pct_acquired_text: str | None = Field(None, description="As written, e.g. '100%'")
    pct_cite: Cite | None = None
    price_mechanism: Literal["completion_accounts", "locked_box", "fixed"] | None = None
    components: list[Component] = []
    adjustments: list[Adjustment] = []
    non_compete: list[NonCompete] = []
    open_points: list[str] = Field([], description="Ambiguities a valuer must resolve (max 5)")
