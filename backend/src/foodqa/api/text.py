from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictStr
from starlette.exceptions import HTTPException


class TextScan(BaseModel):
    text: StrictStr = Field(min_length=1, max_length=5000)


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


def create_api(assess: Callable[[str], object]) -> FastAPI:
    app = FastAPI(title="FoodQA")
    app.add_exception_handler(RequestValidationError, invalid_text)

    @app.exception_handler(HTTPException)
    async def body_parse_error(request: Request, exc: HTTPException):
        if exc.status_code == 400 and request.url.path == "/api/v1/scans/text":
            return invalid_text(request, exc)
        return await http_exception_handler(request, exc)

    @app.post("/api/v1/scans/text", response_model=AssessmentResponse,
              responses={422: {"model": ErrorResponse}})
    def scan_text(body: TextScan):
        return assess(body.text)

    return app
