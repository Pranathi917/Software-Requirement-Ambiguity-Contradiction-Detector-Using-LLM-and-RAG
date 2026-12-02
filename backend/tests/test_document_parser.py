from io import BytesIO

import pytest
from docx import Document
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from backend.app.services import document_parser
from backend.app.services.document_parser import DocumentInputError, extract_statements


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Checkout", level=1)
    document.add_paragraph("REQ-17: The service shall authorize a payment.")
    document.add_paragraph("3.2 The system shall record the transaction.")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "REQ-19 The system shall return a receipt."
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_text_image(text: str) -> bytes:
    image = Image.new("RGB", (1800, 280), "white")
    drawing = ImageDraw.Draw(image)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 56)
    drawing.text((36, 82), text, fill="black", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_blank_image() -> bytes:
    image = Image.new("RGB", (1200, 300), "white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_image_pdf(image_bytes: bytes, native_text: str | None = None) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=900, height=300)
    if native_text:
        page.insert_text((36, 35), native_text, fontsize=18)
    page.insert_image(pymupdf.Rect(20, 70, 880, 204), stream=image_bytes)
    result = document.tobytes()
    document.close()
    return result


def test_txt_keeps_numbered_statement_text_keys_and_section():
    source = (
        "# Checkout\n\n"
        "REQ-12: The service shall respond within 2 seconds.\n"
        "1.2 The system shall log the response.\n"
        "- The system shall retain the event.\n"
    )

    items = extract_statements("spec.txt", source.encode(), "text/plain")

    assert [item.requirement_key for item in items] == ["REQ-12", "1.2", None]
    assert [item.source_section for item in items] == ["Checkout"] * 3
    assert items[0].text == "REQ-12: The service shall respond within 2 seconds."
    assert items[1].text == "1.2 The system shall log the response."
    assert items[2].text == "- The system shall retain the event."


def test_txt_paragraphs_and_unusual_numbering_are_not_dropped():
    source = "1.2.3)  The system shall store a value.\n\nThe operator shall review it.\n"

    items = extract_statements("unusual.txt", source.encode(), "text/plain")

    assert len(items) == 2
    assert items[0].requirement_key == "1.2.3"
    assert items[0].text == "1.2.3)  The system shall store a value."
    assert items[1].text == "The operator shall review it."


def test_docx_preserves_heading_and_paragraph_source():
    items = extract_statements("requirements.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    assert len(items) == 3
    assert items[0].source_section == "Checkout"
    assert items[0].requirement_key == "REQ-17"
    assert items[1].requirement_key == "3.2"
    assert items[2].text == "REQ-19 The system shall return a receipt."


def test_scanned_pdf_ocr_extracts_requirement_text_and_page_number():
    pdf_bytes = make_image_pdf(
        make_text_image("REQ-901: The system shall approve payment within 5 seconds.")
    )

    items = extract_statements("scanned.pdf", pdf_bytes, "application/pdf")

    assert len(items) == 1
    assert items[0].requirement_key == "REQ-901"
    assert "approve payment within 5 seconds" in items[0].text.lower()
    assert items[0].source_page == 1


def test_mixed_pdf_keeps_native_text_and_ocr_image_text():
    pdf_bytes = make_image_pdf(
        make_text_image("REQ-902: The service shall send an invoice."),
        native_text="Billing requirements",
    )

    items = extract_statements("mixed.pdf", pdf_bytes, "application/pdf")

    extracted = "\n".join(item.text for item in items)
    assert "Billing requirements" in extracted
    assert "REQ-902" in extracted
    assert "send an invoice" in extracted
    assert all(item.source_page == 1 for item in items)


def test_standalone_png_ocr_extracts_requirement_text():
    items = extract_statements(
        "requirement.png",
        make_text_image("REQ-903: The system shall lock the account after failed attempts."),
        "image/png",
    )

    assert len(items) == 1
    assert items[0].requirement_key == "REQ-903"
    assert "lock the account" in items[0].text.lower()


@pytest.mark.parametrize(
    ("filename", "content", "content_type", "message"),
    [
        ("empty.txt", b"", "text/plain", "empty"),
        ("bad.txt", b"\xff", "text/plain", "UTF-8"),
        ("bad.pdf", b"not a PDF", "application/pdf", "signature"),
        ("bad.docx", b"not a zip", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "valid DOCX"),
        ("report.csv", b"a,b", "text/csv", "Unsupported"),
        ("report.txt", b"Some text", "application/pdf", "does not match"),
    ],
)
def test_rejects_empty_unreadable_or_mismatched_files(filename, content, content_type, message):
    with pytest.raises(DocumentInputError, match=message):
        extract_statements(filename, content, content_type)


def test_rejects_oversized_file_before_parsing():
    content = b"x" * (document_parser.MAX_DOCUMENT_BYTES + 1)

    with pytest.raises(DocumentInputError, match="10 MB"):
        extract_statements("large.txt", content, "text/plain")


def test_rejects_more_segments_than_limit_without_truncating():
    source = "\n".join(f"REQ-{index} The system shall store item {index}." for index in range(501))

    with pytest.raises(DocumentInputError, match="more than 500 segments"):
        extract_statements("many.txt", source.encode(), "text/plain")


def test_blank_image_pdf_without_ocr_text_is_not_reported_as_importable():
    pdf_bytes = make_image_pdf(make_blank_image())
    with pytest.raises(DocumentInputError, match="No readable requirement text"):
        extract_statements("scan.pdf", pdf_bytes, "application/pdf")