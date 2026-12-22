"""Deterministic vector artwork at 110 x 40 mm; QR has its full 4-module quiet zone."""

from io import BytesIO
from xml.sax.saxutils import escape

import qrcode
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


def render(url, format, *, review=False):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    title = "SCAN TO REVIEW" if review else "SCAN TO APPLY"
    tagline = "Tell us about your experience." if review else "Loans designed for your success."
    # mm coordinates shared by SVG/PDF/PNG; no raster QR stretching.
    rects = [
        (3 + x * 34 / n, 3 + y * 34 / n, 34 / n)
        for y, row in enumerate(matrix)
        for x, on in enumerate(row)
        if on
    ]
    if format == "svg":
        blocks = "".join(
            f'<rect x="{x:.6f}" y="{y:.6f}" width="{s:.6f}" height="{s:.6f}"/>' for x, y, s in rects
        )
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="110mm" height="40mm" viewBox="0 0 110 40"><rect width="110" height="40" fill="white"/><g fill="black" shape-rendering="crispEdges">{blocks}</g><g font-family="Arial,sans-serif"><text x="41" y="13" font-size="5" font-weight="bold" fill="#ff7900">{title}</text><text x="41" y="21" font-size="3.8" font-weight="bold">Ashapura Financial Services</text><text x="41" y="28" font-size="3.1">{escape(tagline)}</text></g></svg>"""
        return svg.encode(), "image/svg+xml"
    out = BytesIO()
    pdf = canvas.Canvas(out, pagesize=(110 * mm, 40 * mm), invariant=1)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(0, 0, 110 * mm, 40 * mm, fill=1, stroke=0)
    pdf.setFillColorRGB(0, 0, 0)
    for x, y, size in rects:
        pdf.rect(x * mm, (40 - y - size) * mm, size * mm, size * mm, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 0.475, 0)
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(41 * mm, 27 * mm, title)
    pdf.setFillColorRGB(0, 0, 0)
    pdf.setFont("Helvetica-Bold", 10)
    pdf.drawString(41 * mm, 19 * mm, "Ashapura Financial Services")
    pdf.setFont("Helvetica", 8.5)
    pdf.drawString(41 * mm, 12 * mm, tagline)
    pdf.save()
    if format == "pdf":
        return out.getvalue(), "application/pdf"
    if format == "png":
        import pymupdf

        document = pymupdf.open(stream=out.getvalue(), filetype="pdf")
        pix = document[0].get_pixmap(dpi=300, alpha=False)
        from PIL import Image

        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        png = BytesIO()
        image.save(png, format="PNG", dpi=(300, 300))
        document.close()
        return png.getvalue(), "image/png"
    raise ValueError("Unsupported artwork format")
