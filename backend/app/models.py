"""Database models. Import this module before generating a migration."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.database import Base
from app.search_text import search_key


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Stored normalized (see app.security.normalize_login_name), so the unique
    # constraint is effectively case-insensitive.
    login_name: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserSession(Base):
    """A signed-in device. Only the hash of the random token is stored."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class LoginFailure(Base):
    """One failed password check, kept only for the rate-limit window.

    The login name is the name that was typed (normalized), also when no such
    user exists, so the limit looks the same for every name.
    """

    __tablename__ = "login_failures"
    __table_args__ = (
        Index("ix_login_failures_name_time", "login_name", "created_at"),
        Index("ix_login_failures_ip_time", "client_ip", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    login_name: Mapped[str] = mapped_column(String(64))
    client_ip: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


FOOD_SOURCES = ("bls", "off", "custom")


class Food(Base):
    """A food with nutrients per 100 of its basis unit (g or ml).

    Unknown nutrients are NULL, never zero. Imported foods are unique per
    source and external ID, so a re-import updates rows in place and keeps
    their primary keys.
    """

    __tablename__ = "foods"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_foods_source_external_id"),
        CheckConstraint("source IN ('bls', 'off', 'custom')", name="ck_foods_source"),
        CheckConstraint("basis_unit IN ('g', 'ml')", name="ck_foods_basis_unit"),
        Index(
            "ix_foods_search_name_trgm",
            "search_name",
            postgresql_using="gin",
            postgresql_ops={"search_name": "gin_trgm_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(16))
    # The ID in the source dataset (BLS code, barcode); NULL for custom foods.
    external_id: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255))
    # Derived from name (see app.search_text); set automatically.
    search_name: Mapped[str] = mapped_column(String(512))
    basis_unit: Mapped[str] = mapped_column(String(2))
    kcal: Mapped[Decimal | None] = mapped_column(Numeric)
    protein: Mapped[Decimal | None] = mapped_column(Numeric)
    fat: Mapped[Decimal | None] = mapped_column(Numeric)
    carbohydrate: Mapped[Decimal | None] = mapped_column(Numeric)
    fibre: Mapped[Decimal | None] = mapped_column(Numeric)
    sugar: Mapped[Decimal | None] = mapped_column(Numeric)
    saturated_fat: Mapped[Decimal | None] = mapped_column(Numeric)
    salt: Mapped[Decimal | None] = mapped_column(Numeric)
    # Where the values come from: dataset version and, per nutrient, the
    # source's origin label and markers such as trace values.
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    servings: Mapped[list["FoodServing"]] = relationship(
        back_populates="food", cascade="all, delete-orphan", passive_deletes=True
    )

    @validates("name")
    def _set_search_name(self, _key: str, name: str) -> str:
        self.search_name = search_key(name)
        return name


class FoodServing(Base):
    """A named amount of a food, for example "Scheibe" = 25 g."""

    __tablename__ = "food_servings"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_food_servings_amount_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    food_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("foods.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(100))
    # In the food's basis unit (g or ml).
    amount: Mapped[Decimal] = mapped_column(Numeric)

    food: Mapped[Food] = relationship(back_populates="servings")


MEALS = ("breakfast", "lunch", "dinner", "snack")


class DiaryEntry(Base):
    """One logged portion, private to its owner.

    The entry keeps its own copy of the food's name, source, basis unit and
    nutrients per 100 of the basis unit (the snapshot), so totals never depend
    on the current food data. The food reference only says where the snapshot
    came from; it becomes NULL when the food is removed.
    """

    __tablename__ = "diary_entries"
    __table_args__ = (
        Index("ix_diary_entries_user_date", "user_id", "entry_date"),
        CheckConstraint(
            "meal IN ('breakfast', 'lunch', 'dinner', 'snack')",
            name="ck_diary_entries_meal",
        ),
        CheckConstraint(
            "source IN ('bls', 'off', 'custom')", name="ck_diary_entries_source"
        ),
        CheckConstraint(
            "basis_unit IN ('g', 'ml')", name="ck_diary_entries_basis_unit"
        ),
        CheckConstraint("amount > 0", name="ck_diary_entries_amount_positive"),
        # A serving is stored completely or not at all.
        CheckConstraint(
            "(serving_label IS NULL) = (serving_amount IS NULL)"
            " AND (serving_label IS NULL) = (serving_count IS NULL)",
            name="ck_diary_entries_serving_complete",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    # The client's local calendar date, stored as given (docs/decisions.md).
    entry_date: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(16))
    food_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("foods.id", ondelete="SET NULL"), index=True
    )
    # Snapshot of the food at the time it was chosen.
    name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(16))
    basis_unit: Mapped[str] = mapped_column(String(2))
    kcal: Mapped[Decimal | None] = mapped_column(Numeric)
    protein: Mapped[Decimal | None] = mapped_column(Numeric)
    fat: Mapped[Decimal | None] = mapped_column(Numeric)
    carbohydrate: Mapped[Decimal | None] = mapped_column(Numeric)
    fibre: Mapped[Decimal | None] = mapped_column(Numeric)
    sugar: Mapped[Decimal | None] = mapped_column(Numeric)
    saturated_fat: Mapped[Decimal | None] = mapped_column(Numeric)
    salt: Mapped[Decimal | None] = mapped_column(Numeric)
    # The eaten amount in the basis unit. For a serving it is
    # serving_amount * serving_count.
    amount: Mapped[Decimal] = mapped_column(Numeric)
    serving_label: Mapped[str | None] = mapped_column(String(100))
    serving_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    serving_count: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
