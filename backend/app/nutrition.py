"""Nutrition rules shared by imported and user-entered foods.

See docs/decisions.md#nutrition. Values are per 100 of the basis unit (g or
ml). Unknown values are None and are never treated as zero.
"""

from decimal import Decimal
from typing import Literal

BasisUnit = Literal["g", "ml"]

MAX_KCAL = Decimal(900)
# Source data is rounded, so the macro sum may exceed 100 slightly.
_MACRO_LIMIT = {"g": Decimal(100), "ml": Decimal(150)}
_MACRO_SUM_LIMIT = {"g": Decimal("100.5"), "ml": Decimal(150)}

# kJ per kcal. kJ is converted only when no kcal value is given.
KJ_PER_KCAL = Decimal("4.184")


def kcal_from_kj(kj: Decimal) -> Decimal:
    return kj / KJ_PER_KCAL


def plausibility_problems(
    basis_unit: BasisUnit,
    *,
    kcal: Decimal | None,
    protein: Decimal | None,
    fat: Decimal | None,
    carbohydrate: Decimal | None,
    other_macros: dict[str, Decimal | None] | None = None,
) -> list[str]:
    """Return the rule violations (empty when the values are plausible).

    `other_macros` (for example fibre or sugar) get the per-macro limits but do
    not count towards the protein + fat + carbohydrate sum.
    """
    problems: list[str] = []
    if kcal is not None and not Decimal(0) <= kcal <= MAX_KCAL:
        problems.append(f"kcal must be between 0 and {MAX_KCAL}")
    limit = _MACRO_LIMIT[basis_unit]
    macros = {"protein": protein, "fat": fat, "carbohydrate": carbohydrate}
    for name, value in {**macros, **(other_macros or {})}.items():
        if value is not None and not Decimal(0) <= value <= limit:
            problems.append(f"{name} must be between 0 and {limit}")
    known = [v for v in macros.values() if v is not None]
    total_limit = _MACRO_SUM_LIMIT[basis_unit]
    if sum(known, Decimal(0)) > total_limit:
        problems.append(
            f"protein, fat and carbohydrate together must not exceed {total_limit}"
        )
    return problems
