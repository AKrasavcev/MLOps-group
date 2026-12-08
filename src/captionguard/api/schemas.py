"""Request and response bodies."""
from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

MAX_BATCH = 256
Text = Annotated[str, Field(max_length=10_000)]


class PredictRequest(BaseModel):
    text: Text


class BatchRequest(BaseModel):
    texts: list[Text] = Field(min_length=1, max_length=MAX_BATCH)


class Prediction(BaseModel):
    label: Literal["human", "ai"]
    p_ai: float
    model_version: str
    request_id: str


class FeedbackRequest(BaseModel):
    request_id: UUID
    true_label: Literal["human", "ai"]
