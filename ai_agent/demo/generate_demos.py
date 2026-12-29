"""Generate the three AEGIS demonstration invoices plus OCR samples.

All data is simulated. No real supplier, bank account, or payment data is used.
Run from the project root:

    python -m ai_agent.demo.generate_demos
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DEMO_DIR = Path(__file__).resolve().parent
FONT_PATH = Path("C:/Windows/Fonts/arial.ttf")


# ---------------------------------------------------------------------------
# Minimal PDF writers (no extra dependency beyond Pillow)
# ---------------------------------------------------------------------------

def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_text_pdf(lines: list[str], title: str) -> bytes:
    """Create a one-page PDF with real, extractable text."""
    content_parts = ["BT", "/F1 11 Tf", "50 790 Td", "14 TL"]
    for i, line in enumerate(lines):
        if i:
            content_parts.append("T*")
        content_parts.append(f"({_pdf_escape(line)}) Tj")
    content_parts.append("ET")
    stream = "\n".join(content_parts).encode("latin-1", "replace")

    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
    )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
    )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode())
        out.write(body)
        out.write(b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R "
            f"/Info << /Title ({_pdf_escape(title)}) >> >>\nstartxref\n{xref}\n%%EOF\n"
        ).encode()
    )
    return out.getvalue()


def render_invoice_image(lines: list[str], title: str) -> Image.Image:
    width, height = 1240, 1754
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT_PATH), 38) if FONT_PATH.exists() else ImageFont.load_default()
    small = ImageFont.truetype(str(FONT_PATH), 24) if FONT_PATH.exists() else ImageFont.load_default()
    draw.rectangle([60, 60, width - 60, height - 60], outline="black", width=3)
    draw.text((100, 90), title, font=font, fill="black")
    y = 190
    for line in lines:
        draw.text((100, y), line, font=small, fill="black")
        y += 54
    return image


def make_scanned_pdf(image: Image.Image, title: str) -> bytes:
    """Create a one-page PDF that contains only a JPEG image (no text layer)."""
    jpeg = io.BytesIO()
    image.convert("RGB").save(jpeg, format="JPEG", quality=92)
    jpeg_bytes = jpeg.getvalue()
    width, height = image.size
    page_width, page_height = 595, 842

    content = (
        f"q {page_width} 0 0 {page_height} 0 0 cm /Im0 Do Q"
    ).encode()

    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>"
    )
    objects.append(
        b"<< /Type /XObject /Subtype /Image /Width "
        + str(width).encode()
        + b" /Height "
        + str(height).encode()
        + b" /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length "
        + str(len(jpeg_bytes)).encode()
        + b" >>\nstream\n"
        + jpeg_bytes
        + b"\nendstream"
    )
    objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode())
        out.write(body)
        out.write(b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R "
            f"/Info << /Title ({_pdf_escape(title)}) >> >>\nstartxref\n{xref}\n%%EOF\n"
        ).encode()
    )
    return out.getvalue()


# ---------------------------------------------------------------------------
# Demo invoices (simulated data only)
# ---------------------------------------------------------------------------

# Scenario 1: normal invoice - all fields present.
NORMAL_LINES = [
    "INVOICE",
    "",
    "Invoice Number: INV-2026-1001",
    "Invoice Date: 01 December 2026",
    "Supplier: ABC Suppliers Pvt Ltd",
    "Beneficiary: ABC Suppliers Pvt Ltd",
    "Bank Account: 0000-1111-2222 (simulated)",
    "Description: Office supplies",
    "",
    "Subtotal: INR 21,186.44",
    "Tax: INR 3,813.56",
    "Total Amount: INR 25,000.00",
    "Due Date: 30 December 2026",
]

# Scenario 2: beneficiary differs from the expected / authorised beneficiary.
# Expected beneficiary for the demo is "Orion Office Supplies Pvt Ltd".
MISMATCH_LINES = [
    "INVOICE",
    "",
    "Invoice Number: INV-2026-1002",
    "Supplier: Orion Office Supplies Pvt Ltd",
    "Beneficiary: Global Trade Services LLC",
    "Bank Account: 9999-8888-7777 (simulated)",
    "Description: Printer paper and toner",
    "Total Amount: INR 48,500.00",
    "Due Date: 15 January 2027",
]

# Scenario 3: incomplete and inconsistent invoice.
# - beneficiary is missing
# - two different totals conflict
# - two different due dates conflict
# - description is missing
INCOMPLETE_LINES = [
    "INVOICE",
    "",
    "Invoice Number: INV-2026-1003",
    "Supplier: Meridian Components",
    "Bank Account: 1234-5678-9012 (simulated)",
    "",
    "Subtotal: INR 9,500.00",
    "Total Amount: INR 11,500.00",
    "Total Due: INR 12,750.00",
    "Due Date: 05 January 2027",
    "Payment Due: 20 January 2027",
]


def main() -> None:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    samples = {
        "normal_invoice.pdf": ("INVOICE - ABC Suppliers", NORMAL_LINES),
        "beneficiary_mismatch.pdf": ("INVOICE - Orion Office Supplies", MISMATCH_LINES),
        "incomplete_invoice.pdf": ("INVOICE - Meridian Components", INCOMPLETE_LINES),
    }
    for name, (title, lines) in samples.items():
        (DEMO_DIR / name).write_bytes(make_text_pdf(lines, title))

    # Scanned PDF and PNG image versions of the normal invoice for OCR tests.
    image = render_invoice_image(NORMAL_LINES, "INVOICE - ABC Suppliers")
    (DEMO_DIR / "scanned_invoice.pdf").write_bytes(make_scanned_pdf(image, "Scanned invoice"))
    image.save(DEMO_DIR / "invoice_image.png", format="PNG")

    # Poor quality scan: heavy blur and low resolution (tests uncertainty).
    poor = image.resize((500, 707)).filter(__import__("PIL.ImageFilter", fromlist=["GaussianBlur"]).GaussianBlur(2.2))
    poor.save(DEMO_DIR / "poor_quality_scan.png", format="PNG")

    # Unsupported and unreadable files.
    (DEMO_DIR / "unsupported.txt").write_text("Invoice Number: INV-2026-9999\nTotal Amount: INR 100.00\n", encoding="utf-8")
    (DEMO_DIR / "broken.pdf").write_bytes(b"%PDF-1.4\nthis is not a real pdf")

    # Empty extraction: readable text, but no invoice fields.
    (DEMO_DIR / "not_an_invoice.pdf").write_bytes(
        make_text_pdf(["Meeting notes", "Project update", "Next steps"], "Notes")
    )
    print(f"Demo files written to {DEMO_DIR}")


if __name__ == "__main__":
    main()
