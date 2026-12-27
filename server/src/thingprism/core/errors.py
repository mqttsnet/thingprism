"""Uniform error responses: ``{"error": {"code", "message", "details", "params", "trace_id"}}``."""

from typing import Any, Self

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from .schemas import Reason


class ErrorBody(BaseModel):
    code: str
    """The client translates it with ``params`` and falls back to ``message``."""
    message: str
    details: Any | None = None
    params: dict[str, str | int] = Field(default_factory=dict)
    trace_id: str | None = None
    """The action that failed, for 查看日志."""


class ErrorResponse(BaseModel):
    error: ErrorBody


class AppError(Exception):
    status = 400
    code = "bad_request"

    trace_id: str | None = None
    """Set when the error leaves a trace (``core.trace``)."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Any = None,
        params: dict[str, str | int] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details
        self.params = params or {}

    @classmethod
    def because(cls, reason: Reason, *, details: Any = None) -> Self:
        """The error for a reason: the same code, sentence and parameters."""
        return cls(reason.text, code=reason.code, details=details, params=reason.params)


class Unauthorized(AppError):
    status = 401
    code = "unauthorized"


class Forbidden(AppError):
    status = 403
    code = "forbidden"


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"


class TooManyRequests(AppError):
    status = 429
    code = "too_many_requests"


class BadGateway(AppError):
    """An outside service (model, search, web page) failed or answered with something unusable."""

    status = 502
    code = "upstream_error"


class PayloadTooLarge(AppError):
    status = 413
    code = "payload_too_large"


class UnsupportedMediaType(AppError):
    status = 415
    code = "unsupported_media_type"


def _body(
    code: str,
    message: str,
    details: Any = None,
    params: dict[str, str | int] | None = None,
    trace_id: str | None = None,
) -> dict[str, Any]:
    body = {"code": code, "message": message, "details": details, "params": params or {}}
    return {"error": {**body, "trace_id": trace_id}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        body = _body(exc.code, exc.message, exc.details, exc.params, exc.trace_id)
        return JSONResponse(body, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(_body("validation_error", "请求参数不正确", details), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code)


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 409, 413, 415, 422, 502)
}
