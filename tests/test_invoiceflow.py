import io
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest

from invoiceflow.app import create_app
from invoiceflow.core import (BusinessSettings, SheetError, build_invoices, read_rows)
from invoiceflow.pdf import render_invoice

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "orders_sample.csv"


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SECRET_KEY": "test"})
    return app.test_client()


def sample_rows():
    return read_rows("orders.csv", SAMPLE.read_bytes())


def test_groups_rows_into_invoices():
    invoices = build_invoices(sample_rows())
    assert [i.number for i in invoices] == ["INV-1001", "INV-1002", "INV-1003", "INV-1004", "INV-1005"]
    first = invoices[0]
    assert len(first.items) == 3
    assert first.subtotal() == Decimal("815.00")  # 650 + 3*15 + 120


def test_tax_and_total_rounding():
    inv = build_invoices(sample_rows())[0]
    assert inv.tax(Decimal("17")) == Decimal("138.55")
    assert inv.total(Decimal("17")) == Decimal("953.55")


def test_missing_due_date_defaults_to_14_days():
    inv = build_invoices(sample_rows())[1]  # INV-1002 has no due_date
    assert inv.issue_date == "2026-12-02"
    assert inv.due_date == "2026-12-16"


def test_missing_column_is_reported():
    data = b"invoice_no,client_name,item,quantity\nA1,Bob,Thing,1\n"
    with pytest.raises(SheetError, match="unit_price"):
        build_invoices(read_rows("x.csv", data))


def test_bad_number_is_reported_with_row():
    data = b"invoice_no,client_name,item,quantity,unit_price\nA1,Bob,Thing,two,5\n"
    with pytest.raises(SheetError, match="Row 2"):
        build_invoices(read_rows("x.csv", data))


def test_currency_symbol_in_price_is_accepted():
    data = "invoice_no,client_name,item,quantity,unit_price\nA1,Bob,Thing,2,\"$1,250.50\"\n".encode()
    inv = build_invoices(read_rows("x.csv", data))[0]
    assert inv.subtotal() == Decimal("2501.00")


def test_xlsx_input(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Invoice No", "Client Name", "Item", "Quantity", "Unit Price"])
    ws.append(["X-1", "Zed Co", "Logo design", 1, 80])
    ws.append(["X-1", "Zed Co", "Revisions", 2, 10.5])
    buf = io.BytesIO()
    wb.save(buf)
    inv = build_invoices(read_rows("orders.xlsx", buf.getvalue()))[0]
    assert inv.subtotal() == Decimal("101.00")


def test_unsupported_file_type():
    with pytest.raises(SheetError):
        read_rows("orders.txt", b"hello")


def test_pdf_renders():
    inv = build_invoices(sample_rows())[0]
    pdf = render_invoice(inv, BusinessSettings(name="Test Co", currency="EUR",
                                               tax_rate=Decimal("10")))
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 2000


def test_web_flow_generates_zip(client):
    resp = client.get("/")
    assert resp.status_code == 200 and b"InvoiceFlow" in resp.data
    resp = client.post("/generate", data={
        "business_name": "Acme Studio", "currency": "USD", "tax_rate": "5",
        "sheet": (io.BytesIO(SAMPLE.read_bytes()), "orders.csv"),
    }, content_type="multipart/form-data")
    assert resp.status_code == 200
    assert b"5 invoices ready" in resp.data
    html = resp.data.decode()
    job = html.split("/download/")[1].split(".zip")[0]
    z = client.get(f"/download/{job}.zip")
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.data)).namelist()
    assert len(names) == 5 and all(n.endswith(".pdf") for n in names)


def test_web_flow_shows_sheet_error(client):
    resp = client.post("/generate", data={
        "business_name": "Acme", "tax_rate": "0",
        "sheet": (io.BytesIO(b"foo,bar\n1,2\n"), "bad.csv"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert b"Missing required column" in resp.data


def test_email_button_hidden_when_smtp_off(client, monkeypatch):
    monkeypatch.setenv("SMTP_ENABLED", "false")
    assert b"Email sending is <b>off</b>" in client.get("/").data


def test_preview_png(client):
    resp = client.post("/generate", data={
        "business_name": "Acme", "tax_rate": "0",
        "sheet": (io.BytesIO(SAMPLE.read_bytes()), "orders.csv"),
    }, content_type="multipart/form-data")
    html = resp.data.decode()
    src = html.split('<img src="')[1].split('"')[0]
    img = client.get(src)
    assert img.status_code == 200 and img.data[:8] == b"\x89PNG\r\n\x1a\n"
