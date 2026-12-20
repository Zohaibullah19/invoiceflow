"""InvoiceFlow — bulk branded PDF invoices from a CSV/Excel of orders."""
from __future__ import annotations

import os
import secrets
import threading
import time
from decimal import Decimal, InvalidOperation

from dotenv import load_dotenv
from flask import (Flask, abort, flash, redirect, render_template, request, send_file,
                   url_for)
import io

from .core import (CURRENCY_SYMBOLS, BusinessSettings, SheetError, build_invoices,
                   bundle_zip, fmt_money, read_rows, safe_filename)
from .pdf import render_invoice
from . import mailer

load_dotenv()

MAX_UPLOAD_MB = 5
ALLOWED_LOGO = {"png", "jpg", "jpeg"}
JOB_TTL_SECONDS = 30 * 60


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(16),
        MAX_CONTENT_LENGTH=MAX_UPLOAD_MB * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    # In-memory store of generated batches: job_id -> dict. Nothing written to disk.
    jobs: dict[str, dict] = {}
    lock = threading.Lock()

    def cleanup():
        now = time.time()
        with lock:
            for k in [k for k, v in jobs.items() if now - v["created"] > JOB_TTL_SECONDS]:
                jobs.pop(k, None)

    @app.get("/")
    def index():
        return render_template("index.html", currencies=sorted(CURRENCY_SYMBOLS),
                               email_enabled=mailer.is_enabled())

    @app.get("/sample.csv")
    def sample():
        path = os.path.join(os.path.dirname(app.root_path), "sample_data", "orders_sample.csv")
        return send_file(path, as_attachment=True, download_name="orders_sample.csv")

    @app.post("/generate")
    def generate():
        cleanup()
        sheet = request.files.get("sheet")
        if not sheet or not sheet.filename:
            flash("Please choose a CSV or Excel file of orders.", "error")
            return redirect(url_for("index"))
        try:
            tax = Decimal((request.form.get("tax_rate") or "0").strip() or "0")
            if tax < 0 or tax > 100:
                raise InvalidOperation
        except InvalidOperation:
            flash("Tax rate must be a number between 0 and 100.", "error")
            return redirect(url_for("index"))
        logo = request.files.get("logo")
        logo_bytes = None
        if logo and logo.filename:
            ext = logo.filename.rsplit(".", 1)[-1].lower()
            if ext not in ALLOWED_LOGO:
                flash("Logo must be a PNG or JPG image.", "error")
                return redirect(url_for("index"))
            logo_bytes = logo.read()
        accent = request.form.get("accent") or "#4F46E5"
        biz = BusinessSettings(
            name=(request.form.get("business_name") or "My Business").strip(),
            address=(request.form.get("business_address") or "").strip(),
            email=(request.form.get("business_email") or "").strip(),
            currency=(request.form.get("currency") or "USD").strip().upper(),
            tax_rate=tax,
            accent=accent if len(accent) == 7 and accent.startswith("#") else "#4F46E5",
            notes=(request.form.get("notes") or "").strip(),
            logo_bytes=logo_bytes,
        )
        try:
            rows = read_rows(sheet.filename, sheet.read())
            invoices = build_invoices(rows)
        except SheetError as exc:
            flash(str(exc), "error")
            return redirect(url_for("index"))

        pdfs, summary = {}, []
        for inv in invoices:
            fname = f"Invoice_{safe_filename(inv.number)}_{safe_filename(inv.client_name)}.pdf"
            pdfs[fname] = render_invoice(inv, biz)
            summary.append({"number": inv.number, "client": inv.client_name,
                            "email": inv.client_email, "count": len(inv.items),
                            "total": fmt_money(inv.total(biz.tax_rate), biz.symbol),
                            "file": fname})
        job_id = secrets.token_urlsafe(12)
        with lock:
            jobs[job_id] = {"created": time.time(), "pdfs": pdfs, "summary": summary,
                            "business": biz.name, "sent": None}
        grand = sum((inv.total(biz.tax_rate) for inv in invoices), Decimal("0"))
        return render_template("results.html", job_id=job_id, summary=summary,
                               business=biz.name, grand_total=fmt_money(grand, biz.symbol),
                               email_enabled=mailer.is_enabled(), sent=None)

    def get_job(job_id):
        with lock:
            job = jobs.get(job_id)
        if not job:
            abort(404, "This batch has expired. Please generate the invoices again.")
        return job

    @app.get("/download/<job_id>.zip")
    def download_zip(job_id):
        job = get_job(job_id)
        return send_file(io.BytesIO(bundle_zip(job["pdfs"])), mimetype="application/zip",
                         as_attachment=True, download_name="invoices.zip")

    @app.get("/download/<job_id>/<path:fname>")
    def download_one(job_id, fname):
        job = get_job(job_id)
        if fname not in job["pdfs"]:
            abort(404)
        return send_file(io.BytesIO(job["pdfs"][fname]), mimetype="application/pdf",
                         as_attachment=request.args.get("inline") != "1", download_name=fname)

    @app.get("/preview/<job_id>/<path:fname>.png")
    def preview_png(job_id, fname):
        """Render page 1 of an invoice to PNG for the in-page preview."""
        job = get_job(job_id)
        if fname not in job["pdfs"]:
            abort(404)
        try:
            import pypdfium2 as pdfium
        except ImportError:  # optional dependency; the page falls back to an iframe
            abort(404)
        page = pdfium.PdfDocument(job["pdfs"][fname])[0]
        img = page.render(scale=1.6).to_pil()
        out = io.BytesIO()
        img.save(out, "PNG", optimize=True)
        out.seek(0)
        return send_file(out, mimetype="image/png")

    @app.post("/send/<job_id>")
    def send(job_id):
        job = get_job(job_id)
        if not mailer.is_enabled():
            flash("Email sending is turned off. Set SMTP_ENABLED=true and SMTP settings in .env.",
                  "error")
            return redirect(url_for("index"))
        cfg = mailer.smtp_config()
        msgs, skipped = [], []
        for row in job["summary"]:
            if not row["email"]:
                skipped.append(row["client"])
                continue
            msgs.append(mailer.build_message(cfg["sender"], row["email"], job["business"],
                                             row["number"], row["total"],
                                             job["pdfs"][row["file"]], row["file"]))
        try:
            results = mailer.send_all(msgs) if msgs else []
        except Exception as exc:
            flash(f"Could not connect to the email server: {exc}", "error")
            results = []
        sent = {"results": results, "skipped": skipped}
        return render_template("results.html", job_id=job_id, summary=job["summary"],
                               business=job["business"], grand_total=None,
                               email_enabled=True, sent=sent)

    @app.errorhandler(413)
    def too_large(_e):
        flash(f"File too large. Maximum upload size is {MAX_UPLOAD_MB} MB.", "error")
        return redirect(url_for("index"))

    return app


app = create_app()
