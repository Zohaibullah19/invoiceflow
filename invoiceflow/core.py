"""Core logic: parse order sheets, group into invoices, render PDFs, bundle ZIP."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Iterable

REQUIRED_COLUMNS = ["invoice_no", "client_name", "item", "quantity", "unit_price"]
OPTIONAL_COLUMNS = ["client_email", "client_address", "date", "due_date"]

CURRENCY_SYMBOLS = {
    "USD": "$", "EUR": "€", "GBP": "£", "PKR": "Rs ", "INR": "₹",
    "AED": "AED ", "SAR": "SAR ", "CAD": "C$", "AUD": "A$",
}


class SheetError(ValueError):
    """Raised when an uploaded sheet cannot be turned into invoices."""


@dataclass
class LineItem:
    description: str
    quantity: Decimal
    unit_price: Decimal

    @property
    def amount(self) -> Decimal:
        return money(self.quantity * self.unit_price)


@dataclass
class Invoice:
    number: str
    client_name: str
    client_email: str = ""
    client_address: str = ""
    issue_date: str = ""
    due_date: str = ""
    items: list[LineItem] = field(default_factory=list)

    def subtotal(self) -> Decimal:
        return money(sum((i.amount for i in self.items), Decimal("0")))

    def tax(self, rate_percent: Decimal) -> Decimal:
        return money(self.subtotal() * rate_percent / Decimal("100"))

    def total(self, rate_percent: Decimal) -> Decimal:
        return money(self.subtotal() + self.tax(rate_percent))


@dataclass
class BusinessSettings:
    name: str = "My Business"
    address: str = ""
    email: str = ""
    currency: str = "USD"
    tax_rate: Decimal = Decimal("0")
    accent: str = "#4F46E5"
    notes: str = "Thank you for your business!"
    logo_bytes: bytes | None = None

    @property
    def symbol(self) -> str:
        return CURRENCY_SYMBOLS.get(self.currency.upper(), self.currency.upper() + " ")


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal, symbol: str) -> str:
    return f"{symbol}{value:,.2f}"


def _to_decimal(raw, column: str, row_no: int) -> Decimal:
    text = str(raw if raw is not None else "").strip().replace(",", "")
    text = re.sub(r"^[^\d\-.]+", "", text)  # drop leading currency symbols
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise SheetError(f"Row {row_no}: '{column}' must be a number (got '{raw}').")
    if value < 0:
        raise SheetError(f"Row {row_no}: '{column}' cannot be negative.")
    return value


def _norm_header(h) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")


def _cell_to_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def read_rows(filename: str, data: bytes) -> list[dict]:
    """Read a CSV or XLSX file into a list of dicts with normalised headers."""
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # corrupt / not a real xlsx
            raise SheetError(f"Could not read Excel file: {exc}")
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            raise SheetError("The sheet is empty.")
        headers = [_norm_header(h) for h in rows[0]]
        out = []
        for r in rows[1:]:
            if r is None or all(c in (None, "") for c in r):
                continue
            out.append({headers[i]: _cell_to_str(c) for i, c in enumerate(r) if i < len(headers)})
        return out
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise SheetError("The CSV has no header row.")
        out = []
        for r in reader:
            row = {_norm_header(k): (v or "").strip() for k, v in r.items() if k is not None}
            if any(row.values()):
                out.append(row)
        return out
    raise SheetError("Please upload a .csv or .xlsx file.")


def build_invoices(rows: Iterable[dict], default_due_days: int = 14) -> list[Invoice]:
    """Group order rows by invoice number into Invoice objects."""
    rows = list(rows)
    if not rows:
        raise SheetError("No order rows found in the file.")
    missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
    if missing:
        raise SheetError("Missing required column(s): " + ", ".join(missing)
                         + ". Required: " + ", ".join(REQUIRED_COLUMNS))
    invoices: "OrderedDict[str, Invoice]" = OrderedDict()
    today = date.today()
    for idx, row in enumerate(rows, start=2):  # row 1 is the header
        number = row.get("invoice_no", "").strip()
        client = row.get("client_name", "").strip()
        item = row.get("item", "").strip()
        if not number or not client or not item:
            raise SheetError(f"Row {idx}: invoice_no, client_name and item are required.")
        qty = _to_decimal(row.get("quantity"), "quantity", idx)
        price = _to_decimal(row.get("unit_price"), "unit_price", idx)
        inv = invoices.get(number)
        if inv is None:
            issue = row.get("date", "").strip() or today.isoformat()
            due = row.get("due_date", "").strip()
            if not due:
                try:
                    due = (date.fromisoformat(issue) + timedelta(days=default_due_days)).isoformat()
                except ValueError:
                    due = ""
            inv = Invoice(number=number, client_name=client,
                          client_email=row.get("client_email", "").strip(),
                          client_address=row.get("client_address", "").strip(),
                          issue_date=issue, due_date=due)
            invoices[number] = inv
        elif inv.client_name != client:
            raise SheetError(f"Row {idx}: invoice {number} has two different clients "
                             f"('{inv.client_name}' and '{client}').")
        inv.items.append(LineItem(item, qty, price))
    return list(invoices.values())


def safe_filename(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "invoice"


def bundle_zip(pdfs: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in pdfs.items():
            zf.writestr(name, data)
    return buf.getvalue()
