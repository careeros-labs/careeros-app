"""Error responses: a stable code the client can switch on, plus a message for people.

Each code is one AppError subclass; one handler turns them all into the same JSON body.
"""

from typing import Any, ClassVar
from uuid import uuid7

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    request_id: str


class ErrorOut(BaseModel):
    error: ErrorBody


class AppError(Exception):
    status: ClassVar[int] = 500
    code: ClassVar[str] = "internal"
    message: ClassVar[str] = "Something went wrong on our side."

    def __init__(self, **details: Any) -> None:
        super().__init__(self.code)
        self.details = details


class NotFoundError(AppError):
    """Missing, or belongs to another workspace. We never say which."""

    status = 404
    code = "not_found"
    message = "We could not find that."


def error_response(status: int, code: str, message: str, details: dict[str, Any]) -> JSONResponse:
    body = ErrorBody(code=code, message=message, details=details, request_id=f"req_{uuid7().hex}")
    return JSONResponse(ErrorOut(error=body).model_dump(), status_code=status)


def install(app: FastAPI) -> None:
    async def on_app_error(_: Request, exc: Exception) -> JSONResponse:
        if not isinstance(exc, AppError):
            raise exc
        return error_response(exc.status, exc.code, exc.message, exc.details)

    app.add_exception_handler(AppError, on_app_error)
