"""Render a branded, professional invoice PDF with reportlab."""
from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (Image, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .core import BusinessSettings, Invoice, fmt_money

try:  # Unicode font so symbols like €, £, ₹ render correctly
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
    FONT, FONT_BOLD = "DejaVu", "DejaVu-Bold"
except Exception:  # pragma: no cover - fallback when DejaVu is not installed
    FONT, FONT_BOLD = "Helvetica", "Helvetica-Bold"


def _esc(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _lines(text: str) -> str:
    return "<br/>".join(_esc(l) for l in (text or "").splitlines() if l.strip())


def render_invoice(inv: Invoice, biz: BusinessSettings) -> bytes:
    buf = io.BytesIO()
    accent = colors.HexColor(biz.accent if biz.accent.startswith("#") else "#4F46E5")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Invoice {inv.number}", author=biz.name)
    ss = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=ss["Normal"], fontName=FONT, fontSize=9.5, leading=13,
                          textColor=colors.HexColor("#334155"))
    small = ParagraphStyle("small", parent=base, fontSize=8.5, textColor=colors.HexColor("#64748B"))
    label = ParagraphStyle("label", parent=base, fontName=FONT_BOLD, fontSize=8,
                           textColor=colors.HexColor("#94A3B8"))
    bizname = ParagraphStyle("biz", parent=base, fontName=FONT_BOLD, fontSize=16, leading=20,
                             textColor=colors.HexColor("#0F172A"))
    title = ParagraphStyle("title", parent=base, fontName=FONT_BOLD, fontSize=26, leading=30,
                           textColor=accent, alignment=TA_RIGHT)
    right = ParagraphStyle("right", parent=base, alignment=TA_RIGHT)
    sym = biz.symbol
    story = []

    # Header: logo + business on the left, INVOICE + meta on the right
    left = []
    if biz.logo_bytes:
        try:
            img = ImageReader(io.BytesIO(biz.logo_bytes))
            w, h = img.getSize()
            max_h = 16 * mm
            left.append(Image(io.BytesIO(biz.logo_bytes), width=max_h * w / h, height=max_h,
                              hAlign="LEFT"))
            left.append(Spacer(1, 3 * mm))
        except Exception:
            pass
    left.append(Paragraph(_esc(biz.name), bizname))
    contact = "<br/>".join(x for x in [_lines(biz.address), _esc(biz.email)] if x)
    if contact:
        left.append(Paragraph(contact, small))
    meta = [Paragraph("INVOICE", title), Spacer(1, 2 * mm),
            Paragraph(f"<b>No.</b> {_esc(inv.number)}", right),
            Paragraph(f"<b>Issued</b> {_esc(inv.issue_date)}", right)]
    if inv.due_date:
        meta.append(Paragraph(f"<b>Due</b> {_esc(inv.due_date)}", right))
    header = Table([[left, meta]], colWidths=[96 * mm, 74 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [header, Spacer(1, 6 * mm)]

    bar = Table([[""]], colWidths=[170 * mm], rowHeights=[1.6 * mm])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), accent)]))
    story += [bar, Spacer(1, 6 * mm)]

    # Bill to
    bill = [Paragraph("BILL TO", label), Spacer(1, 1 * mm),
            Paragraph(f"<b>{_esc(inv.client_name)}</b>", base)]
    extra = "<br/>".join(x for x in [_lines(inv.client_address), _esc(inv.client_email)] if x)
    if extra:
        bill.append(Paragraph(extra, small))
    story += bill + [Spacer(1, 7 * mm)]

    # Items table
    head = ParagraphStyle("head", parent=base, fontName=FONT_BOLD, textColor=colors.white)
    head_r = ParagraphStyle("headr", parent=head, alignment=TA_RIGHT)
    data = [[Paragraph("Description", head), Paragraph("Qty", head_r),
             Paragraph("Unit price", head_r), Paragraph("Amount", head_r)]]
    for it in inv.items:
        qty = f"{it.quantity.normalize():f}"
        data.append([Paragraph(_esc(it.description), base), Paragraph(qty, right),
                     Paragraph(fmt_money(it.unit_price, sym), right),
                     Paragraph(fmt_money(it.amount, sym), right)])
    items = Table(data, colWidths=[88 * mm, 20 * mm, 31 * mm, 31 * mm], repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), accent),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
             ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#E2E8F0"))]
    for r in range(1, len(data)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F8FAFC")))
    items.setStyle(TableStyle(style))
    story += [items, Spacer(1, 5 * mm)]

    # Totals
    rate = biz.tax_rate
    tot_style = ParagraphStyle("tot", parent=right, fontName=FONT_BOLD, fontSize=12,
                               textColor=colors.white)
    rows = [[Paragraph("Subtotal", right), Paragraph(fmt_money(inv.subtotal(), sym), right)]]
    if rate:
        rows.append([Paragraph(f"Tax ({rate.normalize():f}%)", right),
                     Paragraph(fmt_money(inv.tax(rate), sym), right)])
    rows.append([Paragraph("Total due", tot_style),
                 Paragraph(fmt_money(inv.total(rate), sym), tot_style)])
    totals = Table(rows, colWidths=[40 * mm, 36 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("BACKGROUND", (0, -1), (-1, -1), accent),
                                ("TOPPADDING", (0, 0), (-1, -1), 5),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [totals, Spacer(1, 12 * mm)]

    if biz.notes:
        story += [Paragraph("NOTES", label), Spacer(1, 1 * mm), Paragraph(_lines(biz.notes), small)]

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.drawCentredString(A4[0] / 2, 9 * mm,
                                 f"{biz.name} · Invoice {inv.number} · Generated with InvoiceFlow")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
