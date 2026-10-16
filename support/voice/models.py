from typing import Literal
from pydantic import Field
from support.models import Strict


class StartCall(Strict):
    customer_id: str = Field(pattern=r"^cus_[a-z0-9]+$", max_length=60)
    order_id: str | None = Field(default=None, max_length=60)
    consent: Literal[True]


class ConfirmEscalation(Strict):
    offer_id: str = Field(min_length=10, max_length=80)
    confirmed: Literal[True]


class ClientMetric(Strict):
    name: Literal["client_silence_to_audio_ms", "connection_ms", "manual_interrupt_ms"]
    value: float = Field(ge=0, le=120000, allow_inf_nan=False)


class OfferRequest(Strict):
    reason: str = Field(default="Caller requested a human", min_length=3, max_length=1000)
