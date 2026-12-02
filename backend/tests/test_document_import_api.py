from uuid import uuid4


from io import BytesIO

import pymupdf
from PIL import Image, ImageDraw, ImageFont


def make_project(client):
    response = client.post("/api/projects", json={"name": "Document import project"})
    assert response.status_code == 201
    return response.json()


def make_scanned_pdf(text: str) -> bytes:
    image = Image.new("RGB", (1800, 280), "white")
    drawing = ImageDraw.Draw(image)
    drawing.text((36, 82), text, fill="black", font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 56))
    png = BytesIO()
    image.save(png, format="PNG")

    document = pymupdf.open()
    page = document.new_page(width=900, height=300)
    page.insert_image(pymupdf.Rect(20, 70, 880, 204), stream=png.getvalue())
    result = document.tobytes()
    document.close()
    return result


def test_preview_warns_for_duplicates_and_confirm_import_keeps_all_segments(client):
    project = make_project(client)
    existing_text = "REQ-1: The system shall send a receipt."
    existing = client.post(
        f"/api/projects/{project['id']}/requirements",
        json={"text": existing_text, "requirement_key": "REQ-1"},
    ).json()
    source = (
        "# Billing\n"
        "REQ-1: The system shall send a receipt.\n"
        "REQ-1: The system shall send a receipt.\n"
        "2. The system shall store the payment result.\n"
    )

    preview_response = client.post(
        f"/api/projects/{project['id']}/documents/preview-text",
        json={"filename": "billing-spec.txt", "text": source},
    )
    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert len(preview["items"]) == 3
    assert preview["duplicate_count"] == 2
    assert preview["items"][0]["source_section"] == "Billing"
    assert preview["items"][0]["text"] == existing_text
    assert preview["items"][0]["duplicate_matches"]
    assert preview["items"][1]["duplicate_matches"]

    import_response = client.post(
        f"/api/projects/{project['id']}/documents/import",
        json={
            "source_document": preview["source_document"],
            "items": [
                {
                    "text": item["text"],
                    "requirement_key": item["requirement_key"],
                    "source_page": item["source_page"],
                    "source_section": item["source_section"],
                }
                for item in preview["items"]
            ],
        },
    )
    assert import_response.status_code == 201
    imported = import_response.json()
    assert imported["imported_count"] == 3
    assert imported["duplicate_count"] == 2
    assert len(imported["warnings"]) >= 2
    assert [item["original_text"] for item in imported["requirements"]] == [item["text"] for item in preview["items"]]
    assert all(item["source_document"] == "billing-spec.txt" for item in imported["requirements"])

    saved = client.get(f"/api/projects/{project['id']}/requirements").json()
    assert len(saved) == 4
    assert existing["id"] in {item["id"] for item in saved}
    imported_saved = [item for item in saved if item["id"] != existing["id"]]
    assert [item["source_section"] for item in imported_saved] == ["Billing"] * 3


def test_upload_preview_accepts_txt_and_rejects_bad_type_or_content(client):
    project = make_project(client)
    path = f"/api/projects/{project['id']}/documents/preview"

    valid = client.post(path, files={"file": ("spec.txt", b"The system shall retain the record.", "text/plain")})
    assert valid.status_code == 200
    assert valid.json()["items"][0]["text"] == "The system shall retain the record."

    unsupported = client.post(path, files={"file": ("spec.csv", b"a,b", "text/csv")})
    assert unsupported.status_code == 422
    assert unsupported.json()["error"]["code"] == "validation_error"

    malformed = client.post(path, files={"file": ("bad.pdf", b"not a pdf", "application/pdf")})
    assert malformed.status_code == 422


def test_upload_preview_ocr_extracts_text_embedded_in_pdf_image(client):
    project = make_project(client)
    pdf_content = make_scanned_pdf("REQ-901: The system shall approve payment within 5 seconds.")

    response = client.post(
        f"/api/projects/{project['id']}/documents/preview",
        files={"file": ("scanned-requirements.pdf", pdf_content, "application/pdf")},
    )

    assert response.status_code == 200
    preview = response.json()
    assert len(preview["items"]) == 1
    assert preview["items"][0]["requirement_key"] == "REQ-901"
    assert "approve payment within 5 seconds" in preview["items"][0]["text"].lower()
    assert preview["items"][0]["source_page"] == 1


def test_manual_preview_validates_empty_and_missing_project(client):
    project_id = str(uuid4())
    missing = client.post(
        f"/api/projects/{project_id}/documents/preview-text",
        json={"filename": "manual.txt", "text": "A requirement shall be recorded."},
    )
    assert missing.status_code == 404

    project = make_project(client)
    empty = client.post(
        f"/api/projects/{project['id']}/documents/preview-text",
        json={"filename": "manual.txt", "text": "   "},
    )
    assert empty.status_code == 422