from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictStr, field_validator
from starlette.exceptions import HTTPException


class TextScan(BaseModel):
    text: StrictStr = Field(min_length=1, max_length=5000)

    @field_validator("text")
    @classmethod
    def reject_null_character(cls, text: str) -> str:
        if "\x00" in text:
            raise ValueError("Null characters cannot be stored as text")
        return text


class ReasonResponse(BaseModel):
    ingredient: str
    category: str
    penalty: float


class AssessmentResponse(BaseModel):
    score: int = Field(ge=0, le=100)
    ingredients: list[str]
    unknown_ingredients: list[str]
    reasons: list[ReasonResponse] = Field(max_length=3)
    partial_match: bool


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


def invalid_text(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error": {
        "code": "INVALID_TEXT", "message": "Введите состав продукта повторно."
    }})


def unrecognized_text(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error": {
        "code": "UNRECOGNIZED_COMPOSITION",
        "message": "Состав не распознан. Введите состав продукта повторно.",
    }})


def create_api(assess: Callable[[str, int | None], object]) -> FastAPI:
    app = FastAPI(title="FoodQA")
    @app.exception_handler(RequestValidationError)
    async def request_validation_error(request: Request, exc: RequestValidationError):
        if request.url.path == "/api/v1/scans/text" and request.method == "POST":
            return invalid_text(request, exc)
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(HTTPException)
    async def body_parse_error(request: Request, exc: HTTPException):
        if exc.status_code == 400 and request.url.path == "/api/v1/scans/text":
            return invalid_text(request, exc)
        return await http_exception_handler(request, exc)

    @app.post("/api/v1/scans/text", response_model=AssessmentResponse,
              responses={422: {"model": ErrorResponse}})
    def scan_text(body: TextScan, request: Request):
        return assess(body.text, getattr(request.state, "telegram_user_id", None))

    return app
