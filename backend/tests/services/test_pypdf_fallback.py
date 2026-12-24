import io
from unittest.mock import MagicMock

import pytest

from app.services import textract_service


def _make_pdf(page_texts: list[str]) -> bytes:
    """Build a small real PDF in memory: one page per string (an empty string gives a blank page)."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(page_texts)))
    font_id = 3 + 2 * len(page_texts)
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_texts)} >>".encode()
    )
    for i, text in enumerate(page_texts):
        content = f"BT /F1 18 Tf 72 700 Td ({text}) Tj ET".encode() if text else b""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        objects.append(
            f"<< /Length {len(content)} >>\nstream\n".encode()
            + content
            + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_at = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    )
    return out.getvalue()


@pytest.fixture
def s3_returning(monkeypatch):
    """Make the S3 client used by the fallback return the given bytes."""

    def _set(pdf_bytes: bytes) -> None:
        client = MagicMock()
        client.get_object.return_value = {"Body": io.BytesIO(pdf_bytes)}
        monkeypatch.setattr(textract_service, "_get_client", lambda service: client)

    return _set


class TestExtractViaPypdf:
    def test_extracts_text_from_every_page(self, s3_returning):
        s3_returning(_make_pdf(["Jane Doe - Python Developer", "Skills: AWS, FastAPI"]))
        text = textract_service._extract_via_pypdf("uploads/resume.pdf")
        assert text == "Jane Doe - Python Developer\nSkills: AWS, FastAPI"

    def test_blank_pdf_raises(self, s3_returning):
        s3_returning(_make_pdf([""]))
        with pytest.raises(RuntimeError, match="No text could be extracted"):
            textract_service._extract_via_pypdf("uploads/blank.pdf")

    def test_download_failure_raises(self, monkeypatch):
        client = MagicMock()
        client.get_object.side_effect = Exception("boom")
        monkeypatch.setattr(textract_service, "_get_client", lambda service: client)
        with pytest.raises(RuntimeError, match="Failed to download PDF from S3"):
            textract_service._extract_via_pypdf("uploads/missing.pdf")
