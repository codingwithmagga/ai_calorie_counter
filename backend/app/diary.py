"""The private food diary: entries with nutrition snapshots, and totals.

Every function takes the owner's ID and scopes its query to it. Another user's
entry is treated exactly like a missing one.

Rules (docs/decisions.md#nutrition and #diary-date): nutrients are stored per
100 of the basis unit; an entry's nutrients are per100 * amount / 100, kept
unrounded; totals are sums of unrounded values; a total is incomplete when any
contributing entry has an unknown (None) value for that nutrient.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, case, delete, select
from sqlalchemy.orm import Session

from app import security
from app.errors import ApiError, invalid_field, not_found
from app.models import MEALS, DiaryEntry, Food

NUTRIENTS = (
    "kcal",
    "protein",
    "fat",
    "carbohydrate",
    "fibre",
    "sugar",
    "saturated_fat",
    "salt",
)
HUNDRED = Decimal(100)
# The earliest time zone is UTC+14, so the local date may be one day ahead of
# the UTC date. Later dates are rejected.
MAX_DAYS_AHEAD = 1


def date_out_of_range() -> ApiError:
    return ApiError(
        422,
        "date_out_of_range",
        "The date is too far in the future.",
    )


def check_entry_date(entry_date: date) -> None:
    if entry_date > security.now().date() + timedelta(days=MAX_DAYS_AHEAD):
        raise date_out_of_range()


# --- portions ---------------------------------------------------------------


@dataclass(frozen=True)
class AmountPortion:
    """An amount in g or ml. It must be the food's basis unit."""

    amount: Decimal
    unit: str


@dataclass(frozen=True)
class ServingPortion:
    """A number of servings of the food, for example 2 x "Scheibe"."""

    serving_id: uuid.UUID
    count: Decimal


Portion = AmountPortion | ServingPortion


def _apply_portion(entry: DiaryEntry, portion: Portion, food: Food | None) -> None:
    """Set the eaten amount. `food` is needed only to look up a serving."""
    if isinstance(portion, AmountPortion):
        if portion.unit != entry.basis_unit:
            # There is no conversion between g and ml.
            raise invalid_field("portion.unit", "unit_mismatch")
        entry.amount = portion.amount
        entry.serving_label = None
        entry.serving_amount = None
        entry.serving_count = None
        return
    serving = None
    if food is not None:
        serving = next((s for s in food.servings if s.id == portion.serving_id), None)
    if serving is None:
        raise invalid_field("portion.serving_id", "not_found")
    entry.amount = serving.amount * portion.count
    entry.serving_label = serving.label
    entry.serving_amount = serving.amount
    entry.serving_count = portion.count


def _take_snapshot(entry: DiaryEntry, food: Food) -> None:
    entry.food_id = food.id
    entry.name = food.name
    entry.source = food.source
    entry.basis_unit = food.basis_unit
    for nutrient in NUTRIENTS:
        setattr(entry, nutrient, getattr(food, nutrient))


def _get_food(db: Session, food_id: uuid.UUID) -> Food:
    food = db.get(Food, food_id)
    if food is None:
        raise invalid_field("food_id", "not_found")
    return food


# --- entries ----------------------------------------------------------------


def get_entry(db: Session, user_id: uuid.UUID, entry_id: uuid.UUID) -> DiaryEntry:
    entry = db.scalar(
        select(DiaryEntry).where(
            DiaryEntry.id == entry_id, DiaryEntry.user_id == user_id
        )
    )
    if entry is None:
        raise not_found()
    return entry


def _meal_order() -> ColumnElement[int]:
    return case({meal: i for i, meal in enumerate(MEALS)}, value=DiaryEntry.meal)


def list_entries(db: Session, user_id: uuid.UUID, day: date) -> list[DiaryEntry]:
    return list(
        db.scalars(
            select(DiaryEntry)
            .where(DiaryEntry.user_id == user_id, DiaryEntry.entry_date == day)
            .order_by(_meal_order(), DiaryEntry.created_at, DiaryEntry.id)
        )
    )


@dataclass(frozen=True)
class Created:
    entry: DiaryEntry
    # False when the request repeated an earlier one with the same entry ID.
    created: bool


def create_entry(
    db: Session,
    user_id: uuid.UUID,
    *,
    entry_id: uuid.UUID | None,
    entry_date: date,
    meal: str,
    food_id: uuid.UUID,
    portion: Portion,
) -> Created:
    """Log a portion of a food.

    A client may choose the entry ID. Sending the same request again (a retry
    after a lost response) then returns the existing entry instead of a
    duplicate. An ID that belongs to another user is a conflict.
    """
    if entry_id is not None:
        existing = db.get(DiaryEntry, entry_id)
        if existing is not None:
            if existing.user_id != user_id:
                raise ApiError(409, "conflict", "This entry ID is already used.")
            return Created(entry=existing, created=False)
    check_entry_date(entry_date)
    food = _get_food(db, food_id)
    entry = DiaryEntry(user_id=user_id, entry_date=entry_date, meal=meal)
    if entry_id is not None:
        entry.id = entry_id
    _take_snapshot(entry, food)
    _apply_portion(entry, portion, food)
    db.add(entry)
    db.commit()
    return Created(entry=entry, created=True)


def update_entry(
    db: Session,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
    *,
    entry_date: date | None = None,
    meal: str | None = None,
    food_id: uuid.UUID | None = None,
    portion: Portion | None = None,
) -> DiaryEntry:
    """Change an entry.

    A new amount is calculated from the entry's stored nutrients, so editing
    an old entry never pulls in changed food data. Choosing a food (also the
    same one again) takes a new snapshot and needs a portion, because the
    basis unit may change.
    """
    entry = get_entry(db, user_id, entry_id)
    if entry_date is not None:
        check_entry_date(entry_date)
        entry.entry_date = entry_date
    if meal is not None:
        entry.meal = meal
    food: Food | None = None
    if food_id is not None:
        if portion is None:
            raise invalid_field("portion", "missing")
        food = _get_food(db, food_id)
        _take_snapshot(entry, food)
    elif isinstance(portion, ServingPortion) and entry.food_id is not None:
        food = db.get(Food, entry.food_id)
    if portion is not None:
        _apply_portion(entry, portion, food)
    db.commit()
    return entry


def delete_entry(db: Session, user_id: uuid.UUID, entry_id: uuid.UUID) -> None:
    entry = get_entry(db, user_id, entry_id)
    db.delete(entry)
    db.commit()


def delete_all_entries(db: Session, user_id: uuid.UUID) -> None:
    """For account deletion. The caller commits."""
    db.execute(delete(DiaryEntry).where(DiaryEntry.user_id == user_id))


# --- amounts and totals -------------------------------------------------------


def entry_nutrients(entry: DiaryEntry) -> dict[str, Decimal | None]:
    """Nutrients of the eaten amount, unrounded; None when unknown."""
    result: dict[str, Decimal | None] = {}
    for nutrient in NUTRIENTS:
        per_100: Decimal | None = getattr(entry, nutrient)
        result[nutrient] = None if per_100 is None else per_100 * entry.amount / HUNDRED
    return result


@dataclass(frozen=True)
class NutrientTotal:
    value: Decimal
    incomplete: bool


def sum_nutrients(
    entries: Iterable[dict[str, Decimal | None]],
) -> dict[str, NutrientTotal]:
    """Sum unrounded values. Unknown values count as incomplete, not as zero.

    No entries give a complete total of 0.
    """
    values = {n: Decimal(0) for n in NUTRIENTS}
    incomplete = dict.fromkeys(NUTRIENTS, False)
    for nutrients in entries:
        for n in NUTRIENTS:
            value = nutrients[n]
            if value is None:
                incomplete[n] = True
            else:
                values[n] += value
    return {n: NutrientTotal(values[n], incomplete[n]) for n in NUTRIENTS}


@dataclass(frozen=True)
class DayTotals:
    meals: dict[str, dict[str, NutrientTotal]]
    entry_counts: dict[str, int]
    day: dict[str, NutrientTotal]


def day_totals(entries: Sequence[DiaryEntry]) -> DayTotals:
    per_entry = [(e.meal, entry_nutrients(e)) for e in entries]
    return DayTotals(
        meals={
            meal: sum_nutrients(n for m, n in per_entry if m == meal) for meal in MEALS
        },
        entry_counts={
            meal: sum(1 for m, _ in per_entry if m == meal) for meal in MEALS
        },
        day=sum_nutrients(n for _, n in per_entry),
    )
