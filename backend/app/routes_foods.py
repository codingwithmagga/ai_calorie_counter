import uuid
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, PlainSerializer
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.data_sources import DATA_SOURCES, DataSource
from app.database import get_db
from app.errors import ErrorResponse
from app.foods import search_foods
from app.models import Food

router = APIRouter()

_AUTH_ERRORS: dict[int | str, dict[str, Any]] = {401: {"model": ErrorResponse}}


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


# Stored as exact decimals; sent as JSON numbers. null means unknown, never 0.
Nutrient = Annotated[Decimal | None, PlainSerializer(_number, return_type=float | None)]


class FoodOut(BaseModel):
    id: uuid.UUID
    source: Literal["bls", "off", "custom"]
    name: str
    basis_unit: Literal["g", "ml"]
    kcal: Nutrient
    protein: Nutrient
    fat: Nutrient
    carbohydrate: Nutrient
    fibre: Nutrient
    sugar: Nutrient
    saturated_fat: Nutrient
    salt: Nutrient


class FoodSearchResponse(BaseModel):
    items: list[FoodOut]
    # Pass as offset to get the next page; null on the last page.
    next_offset: int | None


def _food_out(food: Food) -> FoodOut:
    return FoodOut.model_validate(food, from_attributes=True)


@router.get(
    "/foods/search",
    response_model=FoodSearchResponse,
    responses=_AUTH_ERRORS,
    tags=["foods"],
)
def search(
    _user: CurrentUser,
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(min_length=2, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=1000)] = 0,
) -> FoodSearchResponse:
    """Search foods by name. Nutrients are per 100 of the basis unit."""
    page = search_foods(db, q, limit=limit, offset=offset)
    return FoodSearchResponse(
        items=[_food_out(food) for food in page.items], next_offset=page.next_offset
    )


@router.get("/data-sources", response_model=list[DataSource], tags=["foods"])
def data_sources() -> list[DataSource]:
    """Public: attribution texts for imported food data."""
    return DATA_SOURCES
