"""Amounts and totals without the database, using docs/decisions.md#test-vectors."""

from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.diary import NUTRIENTS, day_totals, entry_nutrients, sum_nutrients
from app.models import DiaryEntry

D = Decimal


def entry(
    amount: str, meal: str = "lunch", kcal: str | None = "100", **per_100: str | None
) -> DiaryEntry:
    values: dict[str, Decimal | None] = dict.fromkeys(NUTRIENTS, D(1))
    values["kcal"] = None if kcal is None else D(kcal)
    values.update({k: None if v is None else D(v) for k, v in per_100.items()})
    return DiaryEntry(meal=meal, amount=D(amount), basis_unit="g", **values)


def kcal_shown(value: Decimal) -> Decimal:
    return value.quantize(D(1), rounding=ROUND_HALF_UP)


def macro_shown(value: Decimal) -> Decimal:
    return value.quantize(D("0.1"), rounding=ROUND_HALF_UP)


@pytest.mark.parametrize(
    ("amount", "kcal_per_100", "stored", "shown"),
    [("150", "380", "570", "570"), ("33", "250", "82.5", "83")],
)
def test_portion_vectors(
    amount: str, kcal_per_100: str, stored: str, shown: str
) -> None:
    kcal = entry_nutrients(entry(amount, kcal=kcal_per_100))["kcal"]
    assert kcal == D(stored)
    assert kcal_shown(D(stored)) == D(shown)


def test_portion_macro_vector() -> None:
    protein = entry_nutrients(entry("30", protein="7.5"))["protein"]
    assert protein == D("2.25")
    assert macro_shown(D("2.25")) == D("2.3")


def test_serving_vector() -> None:
    # 2 x "slice, 25 g" is stored as an amount of 50 g.
    assert entry_nutrients(entry("50", kcal="200"))["kcal"] == D(100)


def test_unknown_nutrient_stays_unknown() -> None:
    assert entry_nutrients(entry("100", fibre=None))["fibre"] is None


@pytest.mark.parametrize(
    ("kcals", "total", "shown"),
    [(["0.4", "0.4", "0.4"], "1.2", "1"), (["0.5", "0.5"], "1.0", "1")],
)
def test_totals_are_sums_of_unrounded_values(
    kcals: list[str], total: str, shown: str
) -> None:
    totals = sum_nutrients(entry_nutrients(entry("100", kcal=k)) for k in kcals)
    assert totals["kcal"].value == D(total)
    assert kcal_shown(totals["kcal"].value) == D(shown)
    assert totals["kcal"].incomplete is False


def test_unknown_value_makes_the_total_incomplete() -> None:
    entries = [
        entry("100", kcal="100"),
        entry("100", kcal="200"),
        entry("100", kcal=None),
    ]
    total = sum_nutrients(entry_nutrients(e) for e in entries)["kcal"]
    assert (total.value, total.incomplete) == (D(300), True)


def test_all_unknown_is_zero_and_incomplete() -> None:
    total = sum_nutrients([entry_nutrients(entry("100", kcal=None))])["kcal"]
    assert (total.value, total.incomplete) == (D(0), True)


def test_empty_day_is_complete_with_zero() -> None:
    totals = day_totals([])
    for nutrient in NUTRIENTS:
        assert totals.day[nutrient].value == 0
        assert totals.day[nutrient].incomplete is False
    assert totals.entry_counts == {"breakfast": 0, "lunch": 0, "dinner": 0, "snack": 0}


def test_meal_totals_and_day_total() -> None:
    totals = day_totals(
        [
            entry("100", meal="breakfast", kcal="100"),
            entry("50", meal="breakfast", kcal="200"),
            entry("100", meal="dinner", kcal=None),
        ]
    )
    assert totals.meals["breakfast"]["kcal"].value == D(200)
    assert totals.meals["breakfast"]["kcal"].incomplete is False
    assert totals.meals["dinner"]["kcal"].incomplete is True
    assert totals.meals["lunch"]["kcal"].value == 0
    assert totals.day["kcal"].value == D(200)
    assert totals.day["kcal"].incomplete is True
    assert totals.entry_counts["breakfast"] == 2
