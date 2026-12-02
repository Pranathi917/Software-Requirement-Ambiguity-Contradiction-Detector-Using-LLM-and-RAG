from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from math import sqrt
from pathlib import PurePosixPath

import pymupdf
from docx import Document
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from rapidocr_onnxruntime import RapidOCR

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
MAX_SEGMENTS = 500
MAX_OCR_PIXELS = 20_000_000

LIST_ITEM_RE = re.compile(
    r"^\s*(?:[-*+]\s+|\d+(?:\.\d+)*(?:[.)])?\s+|[A-Za-z][.)]\s+|"
    r"[A-Za-z][A-Za-z0-9_-]*[-_]\d+[A-Za-z0-9_-]*\s*[:.)-]?\s+)"
)
NUMBERED_KEY_RE = re.compile(r"^\s*(?P<key>\d+(?:\.\d+)*)(?:[.)])?\s+")
ALPHA_KEY_RE = re.compile(r"^\s*(?P<key>[A-Z][A-Z0-9_-]{1,39}[-_]\d+[A-Z0-9_-]*)\s*[:.)-]?\s+", re.IGNORECASE)
MODAL_RE = re.compile(r"\b(shall|must|should|will|may|needs? to)\b", re.IGNORECASE)
MARKDOWN_HEADING_RE = re.compile(r"^\s*#{1,6}\s+")


class DocumentInputError(ValueError):
    """An upload could not be safely or completely parsed."""


@dataclass(frozen=True)
class ExtractedStatement:
    text: str
    requirement_key: str | None
    source_page: int | None
    source_section: str | None


def safe_filename(filename: str | None) -> str:
    normalized = (filename or "manual-entry.txt").replace("\\", "/")
    return PurePosixPath(normalized).name[:255] or "manual-entry.txt"


def extract_statements(filename: str, content: bytes, content_type: str | None = None) -> list[ExtractedStatement]:
    filename = safe_filename(filename)
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentInputError("File exceeds the 10 MB upload limit")
    if not content:
        raise DocumentInputError("The document is empty")

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    expected_types = {
        "txt": {"text/plain"},
        "pdf": {"application/pdf"},
        "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
        "png": {"image/png"},
        "jpg": {"image/jpeg"},
        "jpeg": {"image/jpeg"},
        "bmp": {"image/bmp", "image/x-ms-bmp"},
        "tif": {"image/tiff"},
        "tiff": {"image/tiff"},
        "webp": {"image/webp"},
    }
    if extension not in expected_types:
        raise DocumentInputError("Unsupported file type. Upload a TXT, PDF, DOCX, or image file")
    media_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if media_type and media_type not in expected_types[extension] and media_type != "application/octet-stream":
        raise DocumentInputError("The uploaded file type does not match its filename extension")

    if extension == "txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentInputError("TXT files must use UTF-8 text encoding") from error
        statements = segment_text(text)
    elif extension == "pdf":
        statements = _extract_pdf(content)
    elif extension == "docx":
        statements = _extract_docx(content)
    else:
        statements = _extract_standalone_image(content, extension)

    if not statements:
        raise DocumentInputError("No readable requirement text was found in the document")
    if len(statements) > MAX_SEGMENTS:
        raise DocumentInputError(f"Document contains more than {MAX_SEGMENTS} segments; split it into smaller files")
    return statements


def segment_text(text: str, page: int | None = None) -> list[ExtractedStatement]:
    statements: list[ExtractedStatement] = []
    section: str | None = None
    current: list[str] = []

    def flush() -> None:
        if not current:
            return
        statement_text = "".join(current).rstrip("\r\n")
        current.clear()
        if statement_text.strip():
            statements.append(
                ExtractedStatement(
                    text=statement_text,
                    requirement_key=extract_requirement_key(statement_text),
                    source_page=page,
                    source_section=section,
                )
            )

    for line in text.splitlines(keepends=True):
        line_content = line.rstrip("\r\n")
        if not line_content.strip():
            flush()
            continue
        if _is_heading(line_content):
            flush()
            section = MARKDOWN_HEADING_RE.sub("", line_content).strip()
            continue
        if LIST_ITEM_RE.match(line_content) and current:
            flush()
        current.append(line)
    flush()
    return statements


def extract_requirement_key(text: str) -> str | None:
    match = ALPHA_KEY_RE.match(text)
    if match:
        return match.group("key")
    match = NUMBERED_KEY_RE.match(text)
    return match.group("key") if match else None


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if MARKDOWN_HEADING_RE.match(line):
        return True
    if MODAL_RE.search(stripped):
        return False
    if len(stripped) <= 120 and stripped.isupper() and any(char.isalpha() for char in stripped):
        return True
    return bool(re.match(r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z0-9 /_-]{1,80}$", stripped))


def _extract_pdf(content: bytes) -> list[ExtractedStatement]:
    if not content.startswith(b"%PDF-"):
        raise DocumentInputError("The file does not have a valid PDF signature")
    statements: list[ExtractedStatement] = []
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentInputError("Password-protected PDFs are not supported")
        pdf_document = pymupdf.open(stream=content, filetype="pdf")
        if pdf_document.needs_pass and not pdf_document.authenticate(""):
            raise DocumentInputError("Password-protected PDFs are not supported")
        if len(pdf_document) != len(reader.pages):
            raise DocumentInputError("The PDF pages could not be read consistently")

        for page_number, (pdf_page, rendered_page) in enumerate(zip(reader.pages, pdf_document), start=1):
            native_text = pdf_page.extract_text() or ""
            image_text: list[str] = []
            has_images = bool(rendered_page.get_images(full=True))
            if has_images or not native_text.strip():
                image_text.extend(_ocr_pixmap(rendered_page, None))

            page_text = _combine_page_text(native_text, image_text)
            statements.extend(segment_text(page_text, page=page_number))
        pdf_document.close()
    except DocumentInputError:
        raise
    except Exception as error:
        raise DocumentInputError("The PDF could not be read") from error
    return statements


@lru_cache(maxsize=1)
def _ocr_engine() -> RapidOCR:
    return RapidOCR()


def _ocr_image_bytes(image_bytes: bytes) -> list[str]:
    try:
        result = _ocr_engine()(image_bytes)[0]
    except Exception as error:
        raise DocumentInputError(
            "OCR could not read text from the image. Check that the image is clear and upright."
        ) from error
    if not result:
        return []
    return [str(item[1]).strip() for item in result if len(item) > 1 and str(item[1]).strip()]


def _prepare_image_for_ocr(content: bytes) -> bytes:
    try:
        with Image.open(BytesIO(content)) as source:
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            if image.width * image.height > MAX_OCR_PIXELS:
                image.thumbnail(
                    (int(sqrt(MAX_OCR_PIXELS)), int(sqrt(MAX_OCR_PIXELS))),
                    Image.Resampling.LANCZOS,
                )
            output = BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise DocumentInputError("The uploaded image is not valid or could not be decoded") from error


def _extract_standalone_image(content: bytes, extension: str) -> list[ExtractedStatement]:
    try:
        with Image.open(BytesIO(content)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise DocumentInputError("The uploaded image is not valid or could not be decoded") from error

    ocr_lines = _ocr_image_bytes(_prepare_image_for_ocr(content))
    page_text = "\n".join(ocr_lines)
    return segment_text(page_text)


def _ocr_pixmap(page: pymupdf.Page, clip: pymupdf.Rect | None) -> list[str]:
    area = page.rect if clip is None else clip
    pixel_scale = min(3.0, sqrt(MAX_OCR_PIXELS / max(area.width * area.height, 1)))
    matrix = pymupdf.Matrix(max(pixel_scale, 0.8), max(pixel_scale, 0.8))
    image_bytes = page.get_pixmap(matrix=matrix, clip=clip, alpha=False).tobytes("png")
    return _ocr_image_bytes(image_bytes)


def _combine_page_text(native_text: str, image_text: list[str]) -> str:
    native_lines = [line.rstrip() for line in native_text.splitlines() if line.strip()]
    seen = {" ".join(line.casefold().split()) for line in native_lines}
    unique_image_lines = []
    for line in image_text:
        normalized = " ".join(line.casefold().split())
        if normalized and normalized not in seen:
            unique_image_lines.append(line)
            seen.add(normalized)
    return "\n".join([*native_lines, *unique_image_lines])


def _extract_docx(content: bytes) -> list[ExtractedStatement]:
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if "word/document.xml" not in archive.namelist():
                raise DocumentInputError("The file is not a valid DOCX document")
            if sum(item.file_size for item in archive.infolist()) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise DocumentInputError("The DOCX expands beyond the allowed processing size")
        document = Document(BytesIO(content))
    except DocumentInputError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
        raise DocumentInputError("The file is not a valid DOCX document or could not be read") from error
    except Exception as error:
        raise DocumentInputError("The file is not a valid DOCX document or could not be read") from error

    statements: list[ExtractedStatement] = []
    section: str | None = None
    for paragraph in document.paragraphs:
        paragraph_text = paragraph.text
        if not paragraph_text.strip():
            continue
        if paragraph.style and paragraph.style.name.lower().startswith("heading") and not MODAL_RE.search(paragraph_text):
            section = paragraph_text.strip()
            continue
        for statement in segment_text(paragraph_text):
            statements.append(
                ExtractedStatement(statement.text, statement.requirement_key, None, section)
            )
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if paragraph.text.strip():
                        statements.extend(
                            ExtractedStatement(item.text, item.requirement_key, None, section)
                            for item in segment_text(paragraph.text)
                        )
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            media_names = [
                name
                for name in archive.namelist()
                if name.lower().startswith("word/media/")
                and name.rsplit(".", 1)[-1].lower() in {"png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp"}
            ]
            for media_name in media_names:
                image_bytes = archive.read(media_name)
                try:
                    prepared = _prepare_image_for_ocr(image_bytes)
                except DocumentInputError:
                    continue
                image_lines = _ocr_image_bytes(prepared)
                if image_lines:
                    statements.extend(
                        ExtractedStatement(
                            item.text,
                            item.requirement_key,
                            None,
                            section,
                        )
                        for item in segment_text("\n".join(image_lines))
                    )
    except (zipfile.BadZipFile, KeyError, ValueError):
        pass
    return statements