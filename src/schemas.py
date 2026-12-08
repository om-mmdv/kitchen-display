"""Data we accept: a new order and a status move."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1, le=100)
    comment: Optional[str] = Field(default=None, max_length=300)


class OrderCreate(BaseModel):
    source: Literal["wolt", "bolt"]
    external_id: str = Field(min_length=1, max_length=100)
    customer_name: Optional[str] = Field(default=None, max_length=100)
    note: Optional[str] = Field(default=None, max_length=500)
    accepted_at: Optional[datetime] = None    # normally "now"; set only to load historical data
    pickup_at: Optional[datetime] = None      # when the courier comes (Wolt: pickup_eta). If missing we estimate it.
    items: List[ItemIn] = Field(min_length=1)


class MoveIn(BaseModel):
    status: Literal["new", "cooking", "done"]
    cook_id: Optional[int] = None
