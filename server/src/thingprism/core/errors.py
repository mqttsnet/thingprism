"""Uniform error responses: ``{"error": {"code", "message", "details", "params", "trace_id"}}``."""

import logging
from typing import Any, Self

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as NoConnection
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import collided, not_storable
from .reasons import reason, register_reasons
from .schemas import Reason

log = logging.getLogger("thingprism.errors")
register_reasons(
    {
        "changed_meanwhile": "刚好有人同时在改，这次没有改成，请再试一次",
        "server_busy": "服务器现在太忙，请过几秒再试",
    }
)
BUSY_SECONDS = 5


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

    @app.exception_handler(DBAPIError)
    async def _collision(request: Request, exc: DBAPIError) -> JSONResponse:
        """Two at the same moment, where nobody has thought of it: nothing was done, and once more works.
        And a text with a NUL in it, which no person types: that is a wrong request, wherever it is found."""
        if not_storable(exc):
            details = [{"loc": ["body"], "msg": "NUL (0x00) in a text", "type": "nul_in_text"}]
            return JSONResponse(_body("validation_error", "请求参数不正确", details), status_code=422)
        if not collided(exc):
            raise exc
        return _try_again(request, exc)

    @app.exception_handler(StaleDataError)
    async def _gone_meanwhile(request: Request, exc: StaleDataError) -> JSONResponse:
        """The same: what was to be changed was there when it was read, and somebody has deleted it since."""
        return _try_again(request, exc)

    def _try_again(request: Request, exc: Exception) -> JSONResponse:
        log.error("two at the same moment: %s %s", request.method, request.url.path, exc_info=exc)
        why = reason("changed_meanwhile")
        return JSONResponse(_body(why.code, why.text), status_code=409)

    @app.exception_handler(NoConnection)
    async def _busy(request: Request, _exc: NoConnection) -> JSONResponse:
        log.error("no connection to the database was free: %s %s", request.method, request.url.path)
        why = reason("server_busy")
        headers = {"Retry-After": str(BUSY_SECONDS)}
        return JSONResponse(_body(why.code, why.text), status_code=503, headers=headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code)


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 409, 413, 415, 422, 502)
}
