"""The private diary API. The owner is always the signed-in user."""

import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer
from sqlalchemy.orm import Session

from app import diary
from app.auth import CurrentUser
from app.database import get_db
from app.errors import ErrorResponse
from app.models import MEALS, DiaryEntry
from app.routes_foods import Nutrient

router = APIRouter(tags=["diary"])

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _iso_date_only(value: object) -> object:
    """Accept only YYYY-MM-DD, not timestamps or other forms pydantic allows."""
    if not (isinstance(value, str) and _ISO_DATE.fullmatch(value)):
        raise ValueError("expected YYYY-MM-DD")
    return value


# The client's local calendar date. The server never converts it.
DiaryDate = Annotated[date, BeforeValidator(_iso_date_only)]
Meal = Literal["breakfast", "lunch", "dinner", "snack"]


def _number(value: Decimal) -> float:
    return float(value)


Number = Annotated[Decimal, PlainSerializer(_number, return_type=float)]

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not signed in"},
    422: {"model": ErrorResponse, "description": "Invalid request"},
}
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "No such entry for this user"},
}


# --- requests -----------------------------------------------------------------


class AmountPortionIn(BaseModel):
    """An amount in the food's basis unit. g and ml are not converted."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["amount"]
    amount: Annotated[Decimal, Field(gt=0, le=10000, decimal_places=2)]
    unit: Literal["g", "ml"]


class ServingPortionIn(BaseModel):
    """A number of servings of the chosen food."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["serving"]
    serving_id: uuid.UUID
    count: Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)]


PortionIn = Annotated[AmountPortionIn | ServingPortionIn, Field(discriminator="kind")]


def _portion(portion: PortionIn) -> diary.Portion:
    if isinstance(portion, AmountPortionIn):
        return diary.AmountPortion(amount=portion.amount, unit=portion.unit)
    return diary.ServingPortion(serving_id=portion.serving_id, count=portion.count)


class EntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Optional, chosen by the client: repeating a request with the same ID
    # returns the existing entry instead of creating a duplicate.
    id: uuid.UUID | None = None
    date: DiaryDate
    meal: Meal
    food_id: uuid.UUID
    portion: PortionIn


class EntryUpdate(BaseModel):
    """Only the given fields change. A new food_id needs a portion."""

    model_config = ConfigDict(extra="forbid")

    date: DiaryDate | None = None
    meal: Meal | None = None
    food_id: uuid.UUID | None = None
    portion: PortionIn | None = None


# --- responses ----------------------------------------------------------------


class Nutrients(BaseModel):
    """null means unknown, never 0."""

    kcal: Nutrient
    protein: Nutrient
    fat: Nutrient
    carbohydrate: Nutrient
    fibre: Nutrient
    sugar: Nutrient
    saturated_fat: Nutrient
    salt: Nutrient


class ServingOut(BaseModel):
    label: str
    # In the basis unit, per serving.
    amount: Number
    count: Number


class EntryOut(BaseModel):
    id: uuid.UUID
    date: date
    meal: Meal
    # null when the food has been removed; the snapshot below stays.
    food_id: uuid.UUID | None
    name: str
    source: Literal["bls", "off", "custom"]
    basis_unit: Literal["g", "ml"]
    # Eaten amount in the basis unit.
    amount: Number
    serving: ServingOut | None
    # Snapshot per 100 of the basis unit, as the food was when chosen.
    per_100: Nutrients
    # For the eaten amount, unrounded. Round only for display.
    nutrients: Nutrients


class NutrientTotal(BaseModel):
    # Sum of the known values, unrounded.
    value: Number
    # True when at least one entry has no value for this nutrient.
    incomplete: bool


class Totals(BaseModel):
    kcal: NutrientTotal
    protein: NutrientTotal
    fat: NutrientTotal
    carbohydrate: NutrientTotal
    fibre: NutrientTotal
    sugar: NutrientTotal
    saturated_fat: NutrientTotal
    salt: NutrientTotal


class MealTotals(BaseModel):
    meal: Meal
    entry_count: int
    totals: Totals


class DayTotalsOut(BaseModel):
    date: date
    # Always all four meals, in the order breakfast, lunch, dinner, snack.
    meals: list[MealTotals]
    day: Totals


class DiaryDay(BaseModel):
    date: date
    entries: list[EntryOut]
    totals: DayTotalsOut


def _entry_out(entry: DiaryEntry) -> EntryOut:
    serving = None
    if entry.serving_label is not None:
        assert entry.serving_amount is not None and entry.serving_count is not None
        serving = ServingOut(
            label=entry.serving_label,
            amount=entry.serving_amount,
            count=entry.serving_count,
        )
    return EntryOut.model_validate(
        {
            "id": entry.id,
            "date": entry.entry_date,
            "meal": entry.meal,
            "food_id": entry.food_id,
            "name": entry.name,
            "source": entry.source,
            "basis_unit": entry.basis_unit,
            "amount": entry.amount,
            "serving": serving,
            "per_100": {n: getattr(entry, n) for n in diary.NUTRIENTS},
            "nutrients": diary.entry_nutrients(entry),
        }
    )


def _totals(values: dict[str, diary.NutrientTotal]) -> Totals:
    return Totals.model_validate(
        {n: {"value": t.value, "incomplete": t.incomplete} for n, t in values.items()}
    )


def _day_totals(day: date, entries: list[DiaryEntry]) -> DayTotalsOut:
    totals = diary.day_totals(entries)
    return DayTotalsOut.model_validate(
        {
            "date": day,
            "meals": [
                {
                    "meal": meal,
                    "entry_count": totals.entry_counts[meal],
                    "totals": _totals(totals.meals[meal]),
                }
                for meal in MEALS
            ],
            "day": _totals(totals.day),
        }
    )


# --- endpoints ----------------------------------------------------------------

DateQuery = Annotated[DiaryDate, Query(description="Local calendar date, YYYY-MM-DD")]
Db = Annotated[Session, Depends(get_db)]


@router.get("/diary", response_model=DiaryDay, responses=_ERRORS)
def get_day(user: CurrentUser, db: Db, date: DateQuery) -> DiaryDay:
    """The signed-in user's entries and totals for one day."""
    entries = diary.list_entries(db, user.id, date)
    return DiaryDay(
        date=date,
        entries=[_entry_out(e) for e in entries],
        totals=_day_totals(date, entries),
    )


@router.get("/diary/totals", response_model=DayTotalsOut, responses=_ERRORS)
def get_totals(user: CurrentUser, db: Db, date: DateQuery) -> DayTotalsOut:
    """Meal and day totals for one day. An empty day is complete with 0."""
    return _day_totals(date, diary.list_entries(db, user.id, date))


@router.post(
    "/diary/entries",
    status_code=201,
    response_model=EntryOut,
    responses={
        **_ERRORS,
        200: {
            "model": EntryOut,
            "description": "An entry with this ID already exists (repeated request)",
        },
        409: {"model": ErrorResponse, "description": "The ID belongs to another entry"},
    },
)
def create_entry(
    body: EntryCreate, response: Response, user: CurrentUser, db: Db
) -> EntryOut:
    """Log a portion of a food. The food's nutrients are copied into the entry.

    A date more than one day after the current UTC date is
    `date_out_of_range`. An unknown food or serving is a `validation_error`
    on `food_id` or `portion.serving_id`; an amount in the wrong unit is one on
    `portion.unit`.
    """
    result = diary.create_entry(
        db,
        user.id,
        entry_id=body.id,
        entry_date=body.date,
        meal=body.meal,
        food_id=body.food_id,
        portion=_portion(body.portion),
    )
    if not result.created:
        response.status_code = 200
    return _entry_out(result.entry)


@router.patch(
    "/diary/entries/{entry_id}",
    response_model=EntryOut,
    responses={**_ERRORS, **_NOT_FOUND},
)
def update_entry(
    entry_id: uuid.UUID, body: EntryUpdate, user: CurrentUser, db: Db
) -> EntryOut:
    """Change date, meal, portion or food.

    A new portion is calculated from the entry's own snapshot. A new
    `food_id` takes a new snapshot and requires `portion`.
    """
    entry = diary.update_entry(
        db,
        user.id,
        entry_id,
        entry_date=body.date,
        meal=body.meal,
        food_id=body.food_id,
        portion=None if body.portion is None else _portion(body.portion),
    )
    return _entry_out(entry)


@router.delete(
    "/diary/entries/{entry_id}",
    status_code=204,
    responses={**_ERRORS, **_NOT_FOUND},
)
def delete_entry(entry_id: uuid.UUID, user: CurrentUser, db: Db) -> Response:
    diary.delete_entry(db, user.id, entry_id)
    return Response(status_code=204)
