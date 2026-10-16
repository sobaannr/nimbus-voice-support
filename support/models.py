from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

Route = Literal["billing", "login", "technical", "security", "general"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Submission(Strict):
    customer_id: str = Field(pattern=r"^cus_[a-z0-9]+$", max_length=60)
    message: str = Field(min_length=5, max_length=8000)
    order_id: str | None = Field(default=None, max_length=60)
    mode: Literal["demo", "single", "crew"] = "demo"

class Classification(Strict):
    route: Route
    reason: str

class Citation(Strict):
    source: str
    quote: str = Field(min_length=12)

class Resolution(Strict):
    route: Route
    reply: str = Field(min_length=10, max_length=8000)
    citations: list[Citation]
    action: Literal["none", "refund"]
    needs_information: bool
    rationale: str

class Review(Strict):
    policy_ok: bool
    citations_ok: bool
    notes: str

class Decision(Strict):
    revision: int = Field(ge=1)
    decision: Literal["approve", "reject"]
    note: str = Field(min_length=3, max_length=2000)
    corrected_reply: str | None = Field(default=None, min_length=10, max_length=8000)
