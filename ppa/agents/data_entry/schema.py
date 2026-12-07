from typing import Literal

from pydantic import BaseModel, Field


class RowMapping(BaseModel):
    row: int = Field(description="Row number from the input list")
    fsa_id: str = Field(description="Canonical id, or 'unmapped', or 'ignore'")
    confidence: Literal["high", "medium", "low"]
    reasoning: str = Field(max_length=300)


class MappingBatch(BaseModel):
    mappings: list[RowMapping]
