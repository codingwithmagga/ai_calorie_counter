import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.bls_import import import_foods, parse_rows, read_bls_zip
from app.models import DiaryEntry, Food, FoodServing
from tests.bls_fixture import FIXTURE_ROWS, build_zip, food_row
from tests.conftest import Clock
from tests.identities import TestUser

DAY = "2026-03-10"


def make_food(
    db: Session,
    name: str = "Haferflocken",
    *,
    basis_unit: str = "g",
    servings: list[tuple[str, str]] | None = None,
    **nutrients: str | None,
) -> Food:
    values: dict[str, Decimal | None] = {
        "kcal": Decimal(380),
        "protein": Decimal("13.5"),
        "fat": Decimal(7),
        "carbohydrate": Decimal("58.7"),
        "fibre": Decimal(10),
        "sugar": Decimal("1.2"),
        "saturated_fat": Decimal("1.3"),
        "salt": Decimal("0.01"),
    }
    values.update({k: None if v is None else Decimal(v) for k, v in nutrients.items()})
    food = Food(
        source="custom", name=name, basis_unit=basis_unit, provenance={}, **values
    )
    for label, amount in servings or []:
        food.servings.append(FoodServing(label=label, amount=Decimal(amount)))
    db.add(food)
    db.commit()
    return food


def grams(amount: float, unit: str = "g") -> dict[str, Any]:
    return {"kind": "amount", "amount": amount, "unit": unit}


def log(
    client: TestClient,
    user: TestUser,
    food: Food,
    portion: dict[str, Any] | None = None,
    *,
    expect: int = 201,
    **fields: Any,
) -> dict[str, Any]:
    body = {
        "date": DAY,
        "meal": "breakfast",
        "food_id": str(food.id),
        "portion": portion or grams(150),
        **fields,
    }
    response = client.post("/diary/entries", json=body, headers=user.headers)
    assert response.status_code == expect, response.text
    result: dict[str, Any] = response.json()
    return result


def get_day(client: TestClient, user: TestUser, day: str = DAY) -> dict[str, Any]:
    response = client.get("/diary", params={"date": day}, headers=user.headers)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def meal_kcal(day: dict[str, Any], meal: str) -> dict[str, Any]:
    by_meal = {m["meal"]: m for m in day["totals"]["meals"]}
    result: dict[str, Any] = by_meal[meal]["totals"]["kcal"]
    return result


def error(response: Any) -> dict[str, Any]:
    result: dict[str, Any] = response.json()["error"]
    return result


# --- create, list, edit, delete ---------------------------------------------


def test_empty_day(db_client: TestClient, user_a: TestUser) -> None:
    day = get_day(db_client, user_a)
    assert day["date"] == DAY
    assert day["entries"] == []
    assert [m["meal"] for m in day["totals"]["meals"]] == [
        "breakfast",
        "lunch",
        "dinner",
        "snack",
    ]
    assert day["totals"]["day"]["kcal"] == {"value": 0, "incomplete": False}


def test_log_a_food_in_grams(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    entry = log(db_client, user_a, food, grams(150))
    assert entry["date"] == DAY
    assert entry["meal"] == "breakfast"
    assert entry["food_id"] == str(food.id)
    assert entry["name"] == "Haferflocken"
    assert entry["source"] == "custom"
    assert entry["basis_unit"] == "g"
    assert entry["amount"] == 150
    assert entry["serving"] is None
    assert entry["per_100"]["kcal"] == 380
    assert entry["nutrients"]["kcal"] == 570
    assert entry["nutrients"]["protein"] == pytest.approx(20.25)

    day = get_day(db_client, user_a)
    assert [e["id"] for e in day["entries"]] == [entry["id"]]
    assert meal_kcal(day, "breakfast") == {"value": 570, "incomplete": False}
    assert day["totals"]["day"]["kcal"] == {"value": 570, "incomplete": False}


def test_log_a_drink_in_ml(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    milk = make_food(db_session, "Milch", basis_unit="ml", kcal="64")
    entry = log(db_client, user_a, milk, grams(250, "ml"))
    assert entry["basis_unit"] == "ml"
    assert entry["nutrients"]["kcal"] == 160


def test_g_and_ml_are_not_converted(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    milk = make_food(db_session, "Milch", basis_unit="ml")
    response = db_client.post(
        "/diary/entries",
        json={
            "date": DAY,
            "meal": "lunch",
            "food_id": str(milk.id),
            "portion": grams(200, "g"),
        },
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["fields"] == [
        {"field": "portion.unit", "code": "unit_mismatch"}
    ]


def test_log_servings(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    bread = make_food(db_session, "Brot", kcal="200", servings=[("Scheibe", "25")])
    slice_id = str(bread.servings[0].id)
    entry = log(
        db_client,
        user_a,
        bread,
        {"kind": "serving", "serving_id": slice_id, "count": 2},
    )
    assert entry["amount"] == 50
    assert entry["serving"] == {"label": "Scheibe", "amount": 25, "count": 2}
    assert entry["nutrients"]["kcal"] == 100


def test_serving_of_another_food_is_rejected(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    bread = make_food(db_session, "Brot", servings=[("Scheibe", "25")])
    oats = make_food(db_session)
    response = db_client.post(
        "/diary/entries",
        json={
            "date": DAY,
            "meal": "lunch",
            "food_id": str(oats.id),
            "portion": {
                "kind": "serving",
                "serving_id": str(bread.servings[0].id),
                "count": 1,
            },
        },
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["fields"] == [
        {"field": "portion.serving_id", "code": "not_found"}
    ]


def test_unknown_food_is_rejected(db_client: TestClient, user_a: TestUser) -> None:
    response = db_client.post(
        "/diary/entries",
        json={
            "date": DAY,
            "meal": "lunch",
            "food_id": str(uuid.uuid4()),
            "portion": grams(100),
        },
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["fields"] == [{"field": "food_id", "code": "not_found"}]


@pytest.mark.parametrize(
    "portion",
    [
        grams(0),
        grams(-5),
        grams(10001),
        grams(12.345),
        {"kind": "amount", "amount": 100, "unit": "kg"},
        {"kind": "amount", "amount": 100},
        {"kind": "serving", "serving_id": str(uuid.uuid4()), "count": 0},
        {"kind": "serving", "serving_id": str(uuid.uuid4()), "count": 101},
        {"kind": "pinch", "amount": 1},
    ],
)
def test_invalid_amounts(
    db_client: TestClient,
    db_session: Session,
    user_a: TestUser,
    portion: dict[str, Any],
) -> None:
    food = make_food(db_session)
    response = db_client.post(
        "/diary/entries",
        json={
            "date": DAY,
            "meal": "lunch",
            "food_id": str(food.id),
            "portion": portion,
        },
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["code"] == "validation_error"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("meal", "brunch"),
        ("date", "2026-02-30"),
        ("date", "10.03.2026"),
        ("date", "1773100800"),
        ("date", "2026-03-10T23:30:00"),
        ("user_id", "00000000-0000-0000-0000-000000000000"),
    ],
)
def test_invalid_fields(
    db_client: TestClient,
    db_session: Session,
    user_a: TestUser,
    field: str,
    value: str,
) -> None:
    food = make_food(db_session)
    body = {"date": DAY, "meal": "lunch", "food_id": str(food.id), "portion": grams(1)}
    response = db_client.post(
        "/diary/entries", json={**body, field: value}, headers=user_a.headers
    )
    assert response.status_code == 422
    assert error(response)["code"] == "validation_error"


def test_change_amount_recalculates_from_the_snapshot(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    entry = log(db_client, user_a, food, grams(150))
    food.kcal = Decimal(999)  # changed after logging; must not leak in
    db_session.commit()

    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"portion": grams(33)},
        headers=user_a.headers,
    )
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["amount"] == 33
    assert changed["nutrients"]["kcal"] == pytest.approx(125.4)
    assert changed["per_100"]["kcal"] == 380


def test_change_serving_count(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    bread = make_food(db_session, "Brot", kcal="200", servings=[("Scheibe", "25")])
    slice_id = str(bread.servings[0].id)
    entry = log(
        db_client,
        user_a,
        bread,
        {"kind": "serving", "serving_id": slice_id, "count": 1},
    )
    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"portion": {"kind": "serving", "serving_id": slice_id, "count": 3}},
        headers=user_a.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["amount"] == 75
    assert response.json()["nutrients"]["kcal"] == 150


def test_change_date_and_meal(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session))
    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"date": "2026-03-09", "meal": "snack"},
        headers=user_a.headers,
    )
    assert response.status_code == 200, response.text
    assert get_day(db_client, user_a)["entries"] == []
    moved = get_day(db_client, user_a, "2026-03-09")
    assert [e["meal"] for e in moved["entries"]] == ["snack"]
    assert meal_kcal(moved, "snack")["value"] == 570


def test_choosing_another_food_takes_a_new_snapshot(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session))
    milk = make_food(db_session, "Milch", basis_unit="ml", kcal="64")
    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"food_id": str(milk.id), "portion": grams(200, "ml")},
        headers=user_a.headers,
    )
    assert response.status_code == 200, response.text
    changed = response.json()
    assert (changed["name"], changed["basis_unit"]) == ("Milch", "ml")
    assert changed["food_id"] == str(milk.id)
    assert changed["nutrients"]["kcal"] == 128


def test_another_food_needs_a_portion(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session))
    other = make_food(db_session, "Dinkelflocken")
    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"food_id": str(other.id)},
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["fields"] == [{"field": "portion", "code": "missing"}]


def test_delete_entry(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    first = log(db_client, user_a, food, grams(100))
    log(db_client, user_a, food, grams(50))
    response = db_client.delete(f"/diary/entries/{first['id']}", headers=user_a.headers)
    assert response.status_code == 204
    day = get_day(db_client, user_a)
    assert len(day["entries"]) == 1
    assert day["totals"]["day"]["kcal"]["value"] == 190

    again = db_client.delete(f"/diary/entries/{first['id']}", headers=user_a.headers)
    assert again.status_code == 404
    assert error(again)["code"] == "not_found"


def test_entries_are_ordered_by_meal(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    for meal in ["snack", "dinner", "breakfast", "lunch"]:
        log(db_client, user_a, food, meal=meal)
    meals = [e["meal"] for e in get_day(db_client, user_a)["entries"]]
    assert meals == ["breakfast", "lunch", "dinner", "snack"]


def test_totals_endpoint_matches_the_day(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    log(db_client, user_a, food, grams(33), meal="lunch")
    log(db_client, user_a, food, grams(150), meal="dinner")
    response = db_client.get(
        "/diary/totals", params={"date": DAY}, headers=user_a.headers
    )
    assert response.status_code == 200
    assert response.json() == get_day(db_client, user_a)["totals"]
    assert response.json()["day"]["kcal"]["value"] == pytest.approx(695.4)


def test_unknown_nutrient_marks_meal_and_day_incomplete(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    known = make_food(db_session, kcal="100")
    unknown = make_food(db_session, "Unbekannt", kcal=None)
    log(db_client, user_a, known, grams(100), meal="lunch")
    entry = log(db_client, user_a, unknown, grams(100), meal="lunch")
    log(db_client, user_a, known, grams(200), meal="dinner")
    assert entry["nutrients"]["kcal"] is None
    assert entry["per_100"]["kcal"] is None

    day = get_day(db_client, user_a)
    assert meal_kcal(day, "lunch") == {"value": 100, "incomplete": True}
    assert meal_kcal(day, "dinner") == {"value": 200, "incomplete": False}
    assert day["totals"]["day"]["kcal"] == {"value": 300, "incomplete": True}
    assert day["totals"]["day"]["protein"]["incomplete"] is False


# --- repeated requests --------------------------------------------------------


def test_retry_with_the_same_id_does_not_duplicate(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    entry_id = str(uuid.uuid4())
    first = log(db_client, user_a, food, id=entry_id)
    again = log(db_client, user_a, food, id=entry_id, expect=200)
    assert first == again
    assert first["id"] == entry_id
    assert len(get_day(db_client, user_a)["entries"]) == 1


def test_id_of_another_users_entry_is_a_conflict(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    food = make_food(db_session)
    entry = log(db_client, user_a, food, id=str(uuid.uuid4()))
    response = db_client.post(
        "/diary/entries",
        json={
            "id": entry["id"],
            "date": DAY,
            "meal": "lunch",
            "food_id": str(food.id),
            "portion": grams(1),
        },
        headers=user_b.headers,
    )
    assert response.status_code == 409
    assert error(response)["code"] == "conflict"
    assert get_day(db_client, user_b)["entries"] == []


# --- dates --------------------------------------------------------------------


@pytest.mark.parametrize("day", ["2026-03-10", "2026-03-29", "2026-03-30"])
def test_date_is_stored_as_given(
    db_client: TestClient, db_session: Session, user_a: TestUser, day: str
) -> None:
    # 23:30 local time on 10 March, and the DST change on 29 March in Germany:
    # the server stores the client's calendar date without conversion.
    entry = log(db_client, user_a, make_food(db_session), date=day)
    assert entry["date"] == day
    assert [e["id"] for e in get_day(db_client, user_a, day)["entries"]] == [
        entry["id"]
    ]


def test_one_day_ahead_of_utc_is_accepted_two_are_not(
    clock: Clock, db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    today = clock.current.date()
    log(db_client, user_a, food, date=(today + timedelta(days=1)).isoformat())
    response = db_client.post(
        "/diary/entries",
        json={
            "date": (today + timedelta(days=2)).isoformat(),
            "meal": "lunch",
            "food_id": str(food.id),
            "portion": grams(1),
        },
        headers=user_a.headers,
    )
    assert response.status_code == 422
    assert error(response)["code"] == "date_out_of_range"


def test_utc_late_evening_still_allows_the_next_local_day(
    clock: Clock, db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    # 23:30 UTC on 1 June: in UTC+14 it is already 2 June.
    clock.current = clock.current.replace(year=2026, month=6, day=1, hour=23, minute=30)
    entry = log(db_client, user_a, make_food(db_session), date="2026-06-02")
    assert entry["date"] == "2026-06-02"


def test_moving_an_entry_too_far_ahead_is_rejected(
    clock: Clock, db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session))
    far = (clock.current.date() + timedelta(days=5)).isoformat()
    response = db_client.patch(
        f"/diary/entries/{entry['id']}", json={"date": far}, headers=user_a.headers
    )
    assert response.status_code == 422
    assert error(response)["code"] == "date_out_of_range"


def test_old_dates_are_accepted(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session), date="2001-01-01")
    assert entry["date"] == "2001-01-01"


def test_missing_or_invalid_date_query(db_client: TestClient, user_a: TestUser) -> None:
    assert db_client.get("/diary", headers=user_a.headers).status_code == 422
    response = db_client.get(
        "/diary/totals", params={"date": "2026-13-01"}, headers=user_a.headers
    )
    assert response.status_code == 422


# --- snapshots ----------------------------------------------------------------


def test_bls_reimport_and_food_removal_leave_entries_unchanged(
    db_client: TestClient, db_session: Session, user_a: TestUser, tmp_path: Path
) -> None:
    path = tmp_path / "bls.zip"
    build_zip(path, FIXTURE_ROWS)
    import_foods(db_session, parse_rows(read_bls_zip(path)))
    apple = db_session.scalars(select(Food).where(Food.name == "Apfel roh")).one()
    entry = log(db_client, user_a, apple, grams(200))
    assert entry["source"] == "bls"
    assert entry["nutrients"]["kcal"] == 116

    changed = [
        food_row("F110100", "Apfel, roh, neu", kcal=99) if row[0] == "F110100" else row
        for row in FIXTURE_ROWS
    ]
    build_zip(path, changed)
    import_foods(db_session, parse_rows(read_bls_zip(path)))
    db_session.refresh(apple)
    assert apple.kcal == 99

    after_import = get_day(db_client, user_a)["entries"][0]
    assert after_import == entry

    db_session.delete(apple)
    db_session.commit()
    after_removal = get_day(db_client, user_a)["entries"][0]
    assert after_removal["food_id"] is None
    assert {k: v for k, v in after_removal.items() if k != "food_id"} == {
        k: v for k, v in entry.items() if k != "food_id"
    }


def test_editing_an_entry_after_the_food_was_removed(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    food = make_food(db_session)
    entry = log(db_client, user_a, food, grams(100))
    db_session.delete(food)
    db_session.commit()
    response = db_client.patch(
        f"/diary/entries/{entry['id']}",
        json={"portion": grams(50)},
        headers=user_a.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["nutrients"]["kcal"] == 190


# --- privacy ------------------------------------------------------------------


def test_needs_a_session(db_client: TestClient, db_session: Session) -> None:
    entry_path = f"/diary/entries/{uuid.uuid4()}"
    assert db_client.get("/diary", params={"date": DAY}).status_code == 401
    assert db_client.get("/diary/totals", params={"date": DAY}).status_code == 401
    assert db_client.post("/diary/entries", json={}).status_code == 401
    assert db_client.patch(entry_path, json={}).status_code == 401
    assert db_client.delete(entry_path).status_code == 401


def test_users_cannot_see_or_change_each_others_entries(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    food = make_food(db_session)
    entry = log(db_client, user_a, food, grams(100))
    path = f"/diary/entries/{entry['id']}"

    assert get_day(db_client, user_b)["entries"] == []
    assert get_day(db_client, user_b)["totals"]["day"]["kcal"]["value"] == 0

    patch = db_client.patch(path, json={"meal": "snack"}, headers=user_b.headers)
    delete = db_client.delete(path, headers=user_b.headers)
    missing = db_client.delete(f"/diary/entries/{uuid.uuid4()}", headers=user_b.headers)
    # Another user's entry looks exactly like a missing one.
    assert patch.status_code == delete.status_code == missing.status_code == 404
    assert patch.json() == delete.json() == missing.json()

    assert get_day(db_client, user_a)["entries"] == [entry]


def test_account_deletion_removes_only_that_users_entries(
    db_client: TestClient, db_session: Session, user_a: TestUser, user_b: TestUser
) -> None:
    food = make_food(db_session)
    log(db_client, user_a, food)
    log(db_client, user_a, food, date="2026-03-11")
    kept = log(db_client, user_b, food)
    response = db_client.request(
        "DELETE", "/account", headers=user_a.headers, json={"password": user_a.password}
    )
    assert response.status_code == 204

    def count(user: TestUser) -> int:
        return (
            db_session.scalar(
                select(func.count())
                .select_from(DiaryEntry)
                .where(DiaryEntry.user_id == user.id)
            )
            or 0
        )

    assert count(user_a) == 0
    assert [e["id"] for e in get_day(db_client, user_b)["entries"]] == [kept["id"]]
    assert db_session.get(Food, food.id) is not None


def test_dates_are_not_shifted_in_storage(
    db_client: TestClient, db_session: Session, user_a: TestUser
) -> None:
    entry = log(db_client, user_a, make_food(db_session), date="2026-03-10")
    stored = db_session.get(DiaryEntry, uuid.UUID(entry["id"]))
    assert stored is not None
    assert stored.entry_date == date(2026, 3, 10)
