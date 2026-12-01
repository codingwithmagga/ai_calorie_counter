"""Deterministic fake of the Open Food Facts product endpoint.

Built on httpx2.MockTransport, so no socket is ever opened. The app has no OFF
adapter yet (planned in #11); this fake lets that adapter be tested against the
failure modes of the real service.

Real behavior being imitated: API v2 answers an unknown barcode with HTTP 404
and a body containing ``"status": 0``; older endpoints answer 200 with
``"status": 0``. Both are offered.
"""

import enum
from typing import Any

import httpx2

BASE_URL = "https://world.openfoodfacts.org"

SAMPLE_PRODUCT: dict[str, Any] = {
    "code": "4000000000000",
    "product_name": "Test Muesli",
    "nutriments": {"energy-kcal_100g": 380, "proteins_100g": 10.5},
}


class Mode(enum.Enum):
    FOUND = "found"
    NOT_FOUND_404 = "not_found_404"
    NOT_FOUND_STATUS_0 = "not_found_status_0"
    RATE_LIMITED = "rate_limited"  # 429 with Retry-After
    UNAVAILABLE = "unavailable"  # 503
    TIMEOUT = "timeout"  # the request times out
    MALFORMED = "malformed"  # 200 with a body that is not JSON


class FakeOff:
    def __init__(self, mode: Mode = Mode.FOUND, product: dict[str, Any] | None = None):
        self.mode = mode
        self.product = product if product is not None else SAMPLE_PRODUCT
        self.requests: list[httpx2.Request] = []

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        match self.mode:
            case Mode.FOUND:
                body = {
                    "code": self.product["code"],
                    "status": 1,
                    "product": self.product,
                }
                return httpx2.Response(200, json=body)
            case Mode.NOT_FOUND_404:
                return httpx2.Response(
                    404, json={"status": 0, "status_verbose": "product not found"}
                )
            case Mode.NOT_FOUND_STATUS_0:
                return httpx2.Response(
                    200, json={"status": 0, "status_verbose": "product not found"}
                )
            case Mode.RATE_LIMITED:
                return httpx2.Response(
                    429, headers={"Retry-After": "60"}, text="Too Many Requests"
                )
            case Mode.UNAVAILABLE:
                return httpx2.Response(503, text="Service Unavailable")
            case Mode.TIMEOUT:
                raise httpx2.ReadTimeout("fake timeout", request=request)
            case Mode.MALFORMED:
                return httpx2.Response(200, text="<html>not json</html>")

    def client(self) -> httpx2.Client:
        return httpx2.Client(
            base_url=BASE_URL, transport=httpx2.MockTransport(self._handle)
        )
