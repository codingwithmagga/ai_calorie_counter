from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.bls_import import import_foods, parse_rows, read_bls_zip
from app.search_text import search_key
from tests.bls_fixture import FIXTURE_ROWS, build_zip
from tests.identities import TestUser


@pytest.fixture
def bls_foods(db_session: Session, tmp_path: Path) -> None:
    path = tmp_path / "bls.zip"
    build_zip(path, FIXTURE_ROWS)
    import_foods(db_session, parse_rows(read_bls_zip(path)))


def search(client: TestClient, user: TestUser, q: str, **params: Any) -> dict[str, Any]:
    response = client.get(
        "/foods/search", params={"q": q, **params}, headers=user.headers
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def names(body: dict[str, Any]) -> list[str]:
    return [item["name"] for item in body["items"]]


pytestmark = pytest.mark.usefixtures("bls_foods")


@pytest.mark.parametrize("q", ["Hühnerei", "hühnerei", "HUEHNEREI", "huhnerei"])
def test_umlauts_and_their_spellings_find_the_same_food(
    db_client: TestClient, user_a: TestUser, q: str
) -> None:
    assert names(search(db_client, user_a, q))[:2] == [
        "Hühnerei roh",
        "Hühnerei gekocht",
    ]


def test_partial_words_match(db_client: TestClient, user_a: TestUser) -> None:
    assert names(search(db_client, user_a, "Hühn"))[0] == "Hühnerei roh"
    assert names(search(db_client, user_a, "apf"))[:2] == [
        "Apfel roh",
        "Apfel getrocknet",
    ]


def test_whole_word_at_the_start_ranks_first(
    db_client: TestClient, user_a: TestUser
) -> None:
    assert names(search(db_client, user_a, "Apfel")) == [
        "Apfel roh",
        "Apfel getrocknet",
        "Granatapfel roh",
    ]


@pytest.mark.parametrize(
    ("q", "first"),
    [
        ("hünerei", "Hühnerei roh"),
        ("Apfle", "Apfel roh"),
        ("gekcht reis", "Reis gekocht"),
    ],
)
def test_typos_still_find_the_food(
    db_client: TestClient, user_a: TestUser, q: str, first: str
) -> None:
    assert first in names(search(db_client, user_a, q))[:3]


def test_no_result(db_client: TestClient, user_a: TestUser) -> None:
    assert search(db_client, user_a, "xyzqq") == {"items": [], "next_offset": None}


def test_raw_and_cooked_are_separate_results(
    db_client: TestClient, user_a: TestUser
) -> None:
    rice = names(search(db_client, user_a, "Reis"))
    assert "Reis poliert, roh" in rice
    assert "Reis poliert, gekocht" in rice
    cooked = names(search(db_client, user_a, "Reis gekocht"))
    assert cooked[0] == "Reis gekocht"
    assert "Reis poliert, gekocht" in cooked
    assert "Reis poliert, roh" not in cooked


def test_punctuation_and_like_wildcards_are_ignored(
    db_client: TestClient, user_a: TestUser
) -> None:
    assert search(db_client, user_a, "%%")["items"] == []
    assert names(search(db_client, user_a, "Apfel%_")) == names(
        search(db_client, user_a, "Apfel")
    )


def test_pagination(db_client: TestClient, user_a: TestUser) -> None:
    first = search(db_client, user_a, "Reis", limit=2)
    assert len(first["items"]) == 2
    assert first["next_offset"] == 2
    rest = search(db_client, user_a, "Reis", limit=50, offset=2)
    assert rest["next_offset"] is None
    all_names = names(search(db_client, user_a, "Reis", limit=50))
    assert names(first) + names(rest) == all_names


def test_result_shape_keeps_unknown_nutrients_null(
    db_client: TestClient, user_a: TestUser
) -> None:
    rum = search(db_client, user_a, "Rum")["items"][0]
    assert rum["source"] == "bls"
    assert rum["basis_unit"] == "g"
    assert rum["kcal"] == 550
    assert rum["protein"] == 0
    assert rum["fibre"] is None
    assert rum["saturated_fat"] is None
    apple = search(db_client, user_a, "Apfel roh")["items"][0]
    assert apple["protein"] == 0.424


@pytest.mark.parametrize(
    "params",
    [
        {"q": "a"},
        {"q": "x" * 101},
        {"q": "Reis", "limit": 0},
        {"q": "Reis", "limit": 51},
        {"q": "Reis", "offset": -1},
        {},
    ],
)
def test_invalid_parameters(
    db_client: TestClient, user_a: TestUser, params: dict[str, Any]
) -> None:
    response = db_client.get("/foods/search", params=params, headers=user_a.headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unauthenticated_search_is_rejected(db_client: TestClient) -> None:
    response = db_client.get("/foods/search", params={"q": "Apfel"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    response = db_client.get(
        "/foods/search",
        params={"q": "Apfel"},
        headers={"Authorization": "Bearer not-a-session"},
    )
    assert response.status_code == 401


def test_data_sources_are_public_and_name_the_publisher(
    db_client: TestClient,
) -> None:
    response = db_client.get("/data-sources")
    assert response.status_code == 200
    (bls,) = response.json()
    assert bls["source"] == "bls"
    assert bls["attribution"].startswith("Max Rubner-Institut (2025)")
    assert "10.25826/Data20251217-134202-0" in bls["attribution"]
    assert bls["licence"] == "CC BY 4.0"


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Hühnerei roh", "huhnerei roh"),
        ("Huehnerei", "huhnerei"),
        ("Süßkirsche getrocknet", "susskirsche getrocknet"),
        ("Apfelkompott/Apfelmark, ungesüßt", "apfelkompott apfelmark ungesusst"),
        ("Crème fraîche", "creme fraiche"),
        ("  Brie mind. 50 % Fett i. Tr. ", "brie mind 50 fett i tr"),
        ("ÖL", "ol"),
        ("über", "uber"),  # decomposed umlaut
    ],
)
def test_search_key(text: str, key: str) -> None:
    assert search_key(text) == key
