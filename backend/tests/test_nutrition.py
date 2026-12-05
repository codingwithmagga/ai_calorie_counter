from decimal import Decimal

import pytest

from app.nutrition import kcal_from_kj, plausibility_problems

D = Decimal


def problems(
    kcal: str | None = "100",
    protein: str | None = "10",
    fat: str | None = "10",
    carbohydrate: str | None = "10",
    unit: str = "g",
) -> list[str]:
    def d(v: str | None) -> Decimal | None:
        return None if v is None else D(v)

    assert unit in ("g", "ml")
    return plausibility_problems(
        "g" if unit == "g" else "ml",
        kcal=d(kcal),
        protein=d(protein),
        fat=d(fat),
        carbohydrate=d(carbohydrate),
    )


# Test vectors from docs/decisions.md#test-vectors.
@pytest.mark.parametrize(("kcal", "ok"), [("900", True), ("901", False), ("-1", False)])
def test_kcal_range(kcal: str, ok: bool) -> None:
    assert (problems(kcal=kcal) == []) is ok


@pytest.mark.parametrize(
    ("macros", "ok"),
    [
        (("40", "40", "20"), True),
        (("40", "40", "20.5"), True),
        (("40", "40", "21"), False),
    ],
)
def test_macro_sum(macros: tuple[str, str, str], ok: bool) -> None:
    p, f, c = macros
    assert (problems(protein=p, fat=f, carbohydrate=c) == []) is ok


def test_unknown_values_are_not_checked() -> None:
    assert problems(kcal=None, protein=None, fat=None, carbohydrate=None) == []


def test_liquids_allow_denser_macros() -> None:
    assert problems(carbohydrate="120", protein="0", fat="0", unit="ml") == []
    assert problems(carbohydrate="120", protein="0", fat="0", unit="g") != []


@pytest.mark.parametrize(
    ("kj", "kcal"),
    [("4.184", "1"), ("2092", "500"), ("1000", "239.0057"), ("100", "23.9006")],
)
def test_kj_to_kcal(kj: str, kcal: str) -> None:
    assert round(kcal_from_kj(D(kj)), 4) == D(kcal)
