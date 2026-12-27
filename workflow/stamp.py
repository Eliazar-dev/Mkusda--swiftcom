"""Adds the green APPROVED stamp and QR code to a letter."""
import io

import qrcode
import requests
from django.conf import settings
from django.utils import timezone
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

GREEN = (0.09, 0.47, 0.30)


def verify_url(req):
    return f"{settings.FRONTEND_URL}/verify/{req.reference}"


def _overlay(req, size):
    buf = io.BytesIO()
    w, h = size
    c = canvas.Canvas(buf, pagesize=(w, h))
    bw, bh = 270, 96
    x, y = w - bw - 30, 30
    c.saveState()
    c.translate(x + bw / 2, y + bh / 2)
    c.rotate(2.5)
    c.translate(-bw / 2, -bh / 2)
    c.setStrokeColorRGB(*GREEN)
    c.setFillColorRGB(*GREEN)
    c.setLineWidth(3)
    c.roundRect(0, 0, bw, bh, 9)
    c.setLineWidth(1)
    c.roundRect(4, 4, bw - 8, bh - 8, 7)
    qr = qrcode.make(verify_url(req))
    q = io.BytesIO()
    qr.save(q, format="PNG")
    q.seek(0)
    c.drawImage(ImageReader(q), 10, 10, 76, 76)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(98, bh - 34, "APPROVED")
    c.setFont("Helvetica", 8.5)
    when = timezone.localtime(req.closed_at).strftime("%d %b %Y, %H:%M")
    for i, line in enumerate([f"{req.approved_by_name}", req.approved_by_title, when, f"Ref {req.reference}"]):
        c.drawString(98, bh - 50 - i * 11, line[:42])
    c.restoreState()
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def _cover(req):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, 770, req.organisation.display_name or req.organisation.name)
    c.setFont("Helvetica", 12)
    c.drawString(60, 740, f"{req.get_kind_display()}: {req.title}")
    c.drawString(60, 720, f"From: {req.origin_unit.name}")
    if req.event_date:
        c.drawString(60, 700, f"Event date: {req.event_date:%d %b %Y}")
    c.save()
    buf.seek(0)
    return PdfReader(buf)


def stamped_pdf(req):
    """Returns PDF bytes: the sender's letter with the stamp on its last page, or a cover page if
    the uploaded file is not a PDF."""
    reader = None
    if req.file_url:
        try:
            data = requests.get(req.file_url, timeout=15).content
            if data[:4] == b"%PDF":
                reader = PdfReader(io.BytesIO(data))
        except Exception:
            reader = None
    reader = reader or _cover(req)
    pages = list(reader.pages)
    last = pages[-1]
    last.merge_page(_overlay(req, (float(last.mediabox.width), float(last.mediabox.height))))
    writer = PdfWriter()
    for p in pages:
        writer.add_page(p)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
