"""Fixed invented input for local verification. Never read a user's project."""

HEADING = "Collected: 2024-09-20"
TABLE = "Test;Result;Unit\nExample Alpha;12;u\nExample Beta;<0.5;u\n"
REPORT = "SYNTHETIC EXAMPLE\n" + HEADING + "\nReported: 2024-10-01\n" + TABLE


def example_pdf():
    """A small, text-only report using a PDF base font. No native generator required."""
    instructions = (
        "BT /F 18 Tf 42 310 Td 28 TL\n"
        + "".join(f"({line}) Tj T*\n" for line in REPORT.splitlines())
        + "ET\n"
    )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 540 360] /Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
        f"<< /Length {len(instructions)} >>\nstream\n{instructions}endstream",
    ]
    content = "%PDF-1.4\n"
    offsets = []
    for number, record in enumerate(objects, 1):
        offsets.append(len(content))
        content += f"{number} 0 obj\n{record}\nendobj\n"
    start = len(content)
    count = len(objects) + 1
    content += f"xref\n0 {count}\n0000000000 65535 f \n"
    content += "".join(f"{n:010d} 00000 n \n" for n in offsets)
    return (
        content + f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    ).encode("ascii")
