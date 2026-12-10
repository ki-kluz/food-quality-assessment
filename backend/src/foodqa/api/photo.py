from collections.abc import AsyncGenerator, Callable
from os import SEEK_END
from struct import error as StructError
from typing import BinaryIO, Literal

from anyio import CancelScope
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from foodqa.api.text import ErrorResponse


MAX_PHOTO_BYTES = 10_000_000
MAX_MULTIPART_BYTES = MAX_PHOTO_BYTES + 65_536
MAX_DECODED_PIXELS = 64_000_000
PHOTO_URL = "/api/v1/scans/photo"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_END = b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
PhotoFormat = Literal["JPEG", "PNG"]


class PhotoScanResponse(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    text: StrictStr
    confidence: float = Field(strict=True, ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def require_text_for_positive_confidence(self):
        if self.confidence > 0 and not self.text.strip():
            raise ValueError("Positive OCR confidence requires non-blank text")
        return self


PhotoProcessor = Callable[[BinaryIO, PhotoFormat], PhotoScanResponse]


class PhotoError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.detail = {"code": code, "message": message}


def too_large() -> PhotoError:
    return PhotoError(413, "PHOTO_TOO_LARGE", "Фото должно быть размером до 10 МБ. Выберите другое фото.")


def invalid_upload() -> PhotoError:
    return PhotoError(422, "INVALID_PHOTO_UPLOAD", "Выберите и отправьте одно фото.")


class PhotoMultipartParser(MultiPartParser):
    def __init__(self, request: Request):
        super().__init__(request.headers, self.bounded_body(request), max_files=1, max_fields=0)
        self.photo_size = 0
        self.complete = False

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        self.photo_size += end - start
        if self.photo_size > MAX_PHOTO_BYTES:
            raise too_large()
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True

    async def bounded_body(self, request: Request) -> AsyncGenerator[bytes, None]:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_MULTIPART_BYTES:
                raise too_large()
            yield chunk
        # Raise while the parser can still close files from unfinished parts.
        if not self.complete:
            raise invalid_upload()


def validate_photo(source: BinaryIO) -> PhotoFormat:
    header = source.read(len(PNG_SIGNATURE))
    image_format: PhotoFormat
    if header.startswith(b"\xff\xd8"):
        image_format = "JPEG"
    elif header == PNG_SIGNATURE:
        image_format = "PNG"
    elif not header:
        raise PhotoError(422, "INVALID_PHOTO", "Фото пустое. Выберите другое фото.")
    else:
        raise PhotoError(415, "UNSUPPORTED_PHOTO_FORMAT", "Выберите фото в формате JPEG или PNG.")

    try:
        if image_format == "PNG":
            source.seek(-len(PNG_END), SEEK_END)
            if source.read() != PNG_END:
                raise ValueError("Missing PNG end chunk")
        source.seek(0)
        with Image.open(source, formats=[image_format]) as image:
            if image.width * image.height > MAX_DECODED_PIXELS:
                raise ValueError("Image exceeds the decoding limit")
            image.verify()
        source.seek(0)
        with Image.open(source, formats=[image_format]) as image:
            image.load()
        source.seek(0)
    except (OSError, ValueError, SyntaxError, EOFError, StructError, Image.DecompressionBombError) as exc:
        raise PhotoError(422, "INVALID_PHOTO", "Не удалось открыть фото. Выберите другое фото.") from exc
    return image_format


def process_photo(source: BinaryIO, processor: PhotoProcessor | None) -> PhotoScanResponse:
    image_format = validate_photo(source)
    try:
        if processor is None:
            raise RuntimeError("Photo processor is not configured")
        return PhotoScanResponse.model_validate(processor(source, image_format))
    except Exception as exc:
        raise PhotoError(
            503, "PHOTO_PROCESSING_UNAVAILABLE", "Не удалось обработать фото. Попробуйте ещё раз."
        ) from exc


def photo_router(processor: PhotoProcessor | None) -> APIRouter:
    router = APIRouter()
    request_body = {
        "required": True,
        "content": {"multipart/form-data": {"schema": {
            "type": "object", "required": ["photo"], "additionalProperties": False,
            "properties": {"photo": {"type": "string", "format": "binary"}},
        }}},
    }

    @router.post(
        PHOTO_URL, response_model=PhotoScanResponse,
        responses={status: {"model": ErrorResponse} for status in (401, 413, 415, 422, 503)},
        openapi_extra={"requestBody": request_body},
    )
    async def scan_photo(request: Request):
        try:
            content_type, _ = parse_options_header(request.headers.get("content-type"))
            if content_type != b"multipart/form-data":
                raise invalid_upload()
            parser = PhotoMultipartParser(request)
            try:
                form = await parser.parse()
            except (MultiPartException, ClientDisconnect) as exc:
                raise invalid_upload() from exc
            try:
                upload = form.get("photo")
                if len(form) != 1 or not isinstance(upload, UploadFile):
                    raise invalid_upload()
                disposition, _ = parse_options_header(upload.headers.get("content-disposition"))
                if disposition != b"form-data":
                    raise invalid_upload()
                return await run_in_threadpool(process_photo, upload.file, processor)
            finally:
                with CancelScope(shield=True):
                    await form.close()
        except PhotoError as exc:
            return JSONResponse(status_code=exc.status, content={"error": exc.detail})

    return router
