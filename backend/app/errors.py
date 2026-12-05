"""One error shape for the whole API: {"error": {"code", "message", "fields"?}}.

Messages are safe text. They never contain input values (passwords, tokens).
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorField(BaseModel):
    field: str
    code: str


class ErrorBody(BaseModel):
    code: str
    message: str
    fields: list[ErrorField] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
        fields: list[ErrorField] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}
        self.fields = fields


def invalid_credentials() -> ApiError:
    return ApiError(401, "invalid_credentials", "Login name or password is wrong.")


def unauthenticated() -> ApiError:
    return ApiError(
        401,
        "unauthenticated",
        "Please sign in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def not_found() -> ApiError:
    return ApiError(404, "not_found", "Not found.")


def invalid_field(field: str, code: str) -> ApiError:
    """A request that is well-formed but refers to something unusable."""
    return ApiError(
        422,
        "validation_error",
        "The request is invalid.",
        fields=[ErrorField(field=field, code=code)],
    )


def rate_limited(retry_after_seconds: int) -> ApiError:
    return ApiError(
        429,
        "rate_limited",
        "Too many attempts. Please try again later.",
        headers={"Retry-After": str(max(1, retry_after_seconds))},
    )


def _body(code: str, message: str, fields: list[dict[str, str]] | None = None) -> Any:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        fields = None if exc.fields is None else [f.model_dump() for f in exc.fields]
        return JSONResponse(
            _body(exc.code, exc.message, fields),
            status_code=exc.status,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Only the location and the kind of problem. Never the submitted value.
        fields = [
            {
                "field": ".".join(str(part) for part in err["loc"][1:]) or "body",
                "code": str(err["type"]),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            _body("validation_error", "The request is invalid.", fields),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return JSONResponse(
                _body("not_found", "Not found."),
                status_code=404,
            )
        return JSONResponse(
            _body("http_error", "The request could not be handled."),
            status_code=exc.status_code,
            headers=exc.headers,
        )
