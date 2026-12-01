import httpx2
import pytest

from tests.fakes.off import FakeOff, Mode

PATH = "/api/v2/product/4000000000000.json"


def test_found() -> None:
    off = FakeOff(Mode.FOUND)
    response = off.client().get(PATH)
    assert response.status_code == 200
    assert response.json()["product"]["product_name"] == "Test Muesli"
    assert [str(r.url) for r in off.requests] == [
        "https://world.openfoodfacts.org" + PATH
    ]


def test_not_found_with_404_and_status_0() -> None:
    response = FakeOff(Mode.NOT_FOUND_404).client().get(PATH)
    assert (response.status_code, response.json()["status"]) == (404, 0)


def test_not_found_with_200_and_status_0() -> None:
    response = FakeOff(Mode.NOT_FOUND_STATUS_0).client().get(PATH)
    assert (response.status_code, response.json()["status"]) == (200, 0)


def test_rate_limited() -> None:
    response = FakeOff(Mode.RATE_LIMITED).client().get(PATH)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_unavailable() -> None:
    assert FakeOff(Mode.UNAVAILABLE).client().get(PATH).status_code == 503


def test_timeout() -> None:
    with pytest.raises(httpx2.TimeoutException):
        FakeOff(Mode.TIMEOUT).client().get(PATH)


def test_malformed_body() -> None:
    response = FakeOff(Mode.MALFORMED).client().get(PATH)
    assert response.status_code == 200
    with pytest.raises(ValueError):
        response.json()


def test_real_network_is_blocked() -> None:
    # The autouse fixture makes any request that bypasses a mock transport fail.
    with pytest.raises(AssertionError, match="Real network access attempted"):
        httpx2.Client().get("https://world.openfoodfacts.org/api/v2/product/1.json")
