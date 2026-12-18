from typing import Optional, Literal
from pydantic import BaseModel, Field


class UserIntent(BaseModel):

    intent: Literal[
        "ORDER",
        "MEDICINE_ADVICE",
        "REFILL",
        "ORDER_STATUS",
        "GENERAL",
        "UNKNOWN"
    ]

    medicine: Optional[str] = None

    quantity: Optional[int] = None

    symptoms: list[str] = Field(
        default_factory=list
    )

    user_message_summary: Optional[str] = None
