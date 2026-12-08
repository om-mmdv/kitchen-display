"""Tables: cooks, dishes, orders, order items (the cards on the board) and their status history."""
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Cook(Base):
    """A person who prepares dishes."""

    __tablename__ = "cooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    active: Mapped[bool] = mapped_column(default=True)   # inactive cooks are hidden from the choice list


class Dish(Base):
    """A dish from our own menu. Analytics are counted per dish."""

    __tablename__ = "dishes"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)   # normalised name used for matching
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[Optional[str]] = mapped_column(String(50))


class DishAlias(Base):
    """Another spelling of a dish used by a platform, for example 'Chicken Burger' = 'Чикен бургер'."""

    __tablename__ = "dish_aliases"
    __table_args__ = (UniqueConstraint("source", "alias_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    alias_key: Mapped[str] = mapped_column(String(200))
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"))


class Order(Base):
    """One delivery order. It is only a container: the cooking is tracked per dish."""

    __tablename__ = "orders"
    # The same order id from the same platform can exist only once (protects against repeated webhooks).
    __table_args__ = (UniqueConstraint("source", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))            # "wolt" or "bolt"
    external_id: Mapped[str] = mapped_column(String(100))      # the id given by the platform
    display_number: Mapped[str] = mapped_column(String(20))    # short number shown on the tablet
    customer_name: Mapped[Optional[str]] = mapped_column(String(100))
    note: Mapped[Optional[str]] = mapped_column(String(500))
    accepted_at: Mapped[datetime] = mapped_column(default=utcnow)           # accepted in Wolt / Bolt
    completed_at: Mapped[Optional[datetime]]                                # when the last dish was finished
    pickup_at: Mapped[datetime]                                             # when the courier takes the order: the kitchen must be ready by then
    pickup_from_platform: Mapped[bool] = mapped_column(default=False)       # False = our own estimate, True = given by Wolt / Bolt

    items: Mapped[List["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    """One line of an order = one card on the board. It has its own status, cook and times."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"))
    name: Mapped[str] = mapped_column(String(200))             # the name exactly as the platform sent it
    quantity: Mapped[int] = mapped_column(default=1)
    comment: Mapped[Optional[str]] = mapped_column(String(300))   # e.g. "no onion"
    status: Mapped[str] = mapped_column(String(20), default="new")
    cook_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooks.id"))
    started_at: Mapped[Optional[datetime]]                     # a cook pressed "start"
    finished_at: Mapped[Optional[datetime]]                    # a cook pressed "done"

    order: Mapped["Order"] = relationship(back_populates="items")
    dish: Mapped["Dish"] = relationship()
    cook: Mapped[Optional["Cook"]] = relationship()
    history: Mapped[List["ItemStatusChange"]] = relationship(back_populates="item", cascade="all, delete-orphan")


class ItemStatusChange(Base):
    """One line of history: who moved the card and when."""

    __tablename__ = "item_status_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id"))
    from_status: Mapped[Optional[str]] = mapped_column(String(20))   # empty for the first record
    to_status: Mapped[str] = mapped_column(String(20))
    cook_id: Mapped[Optional[int]] = mapped_column(ForeignKey("cooks.id"))
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)

    item: Mapped["OrderItem"] = relationship(back_populates="history")
