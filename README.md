# InvoiceFlow

**Stop making invoices one by one.** InvoiceFlow turns a spreadsheet of orders into professional, branded PDF invoices, all at once.

![InvoiceFlow home](docs/screenshot-home.png)

## The problem

Freelancers, agencies and small shops usually make invoices by hand: copy the client name, type every line item, work out the tax, export a PDF, and repeat for each client. Doing that for every client can take hours, and a single typo can cost money.

## The solution

Export your orders to a CSV or Excel file (or use the sample), upload it, add your branding, and click **Generate**. InvoiceFlow groups the rows by invoice number, calculates subtotals, tax and totals, and produces one clean PDF per client. Download them all in one ZIP, or optionally email each client their invoice.

## Features

- **Bulk generation:** one invoice per `invoice_no`, as many line items as you need
- **CSV and Excel (.xlsx)** input with flexible headers (`Invoice No`, `invoice_no` and `invoice-no` all work)
- **Clear validation:** missing columns, bad numbers and conflicting clients are reported with the row number
- **Your branding:** business name, address, email, logo (PNG/JPG), brand colour, currency (USD, EUR, GBP, PKR, INR, AED, SAR, CAD, AUD) and tax rate
- **Professional PDF layout** made with ReportLab, with Unicode currency symbols
- Due date defaults to 14 days after the issue date when it is left empty
- **Download all as ZIP**, or view and download each PDF on its own, with a live preview of the first invoice
- **Optional email sending** over SMTP, off by default and configured in `.env`, with a gentle rate limit
- **Private by design:** uploaded files and generated PDFs stay in memory and expire after 30 minutes. Nothing is written to disk
- Responsive, modern UI with no frontend build step
- 13 automated tests with pytest

## Screenshots

| Fill in your details | Results |
|---|---|
| ![Form](docs/screenshot-form.png) | ![Results](docs/screenshot-results.png) |

Generated invoice ([sample PDF](docs/sample-invoice.pdf)):

<img src="docs/invoice-pdf.png" width="520" alt="Sample invoice">

Demo video: [docs/invoiceflow-demo-v2.mp4](docs/invoiceflow-demo-v2.mp4)

### Deploy free on Render
This repo includes `render.yaml`. On [Render](https://render.com) choose **New > Blueprint**, pick this repo, and it deploys on the free plan (the free instance sleeps when idle, so the first load can take about a minute).

## Quick start

```bash
git clone https://github.com/Zohaibullah19/invoiceflow.git
cd invoiceflow
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # optional, only needed for email sending
python run.py
```

Then open **http://127.0.0.1:5000**.

## Usage

1. Prepare a CSV or Excel file. Each row is one line item, and rows that share an `invoice_no` become one invoice.

| Column | Required | Example |
|---|---|---|
| `invoice_no` | yes | INV-1001 |
| `client_name` | yes | Bright Bakery |
| `item` | yes | Website redesign |
| `quantity` | yes | 1 |
| `unit_price` | yes | 650.00 (`$1,250.50` also works) |
| `client_email` | no | orders@brightbakery.example |
| `client_address` | no | 12 Baker Street, London |
| `date` | no | 2026-12-01 (defaults to today) |
| `due_date` | no | 2026-12-15 (defaults to date + 14 days) |

   A ready-to-use file is in [`sample_data/orders_sample.csv`](sample_data/orders_sample.csv). You can also download it from the app.

2. Enter your business details, then pick a currency, tax rate and brand colour, and add a logo if you want.
3. Click **Generate invoices**, then **Download all (ZIP)**.

### Emailing invoices (optional)

Set these values in `.env` (for Gmail, use an [App Password](https://support.google.com/accounts/answer/185833)):

```env
SMTP_ENABLED=true
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@example.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=you@example.com
```

An **Email to clients** button then appears on the results page. Rows without `client_email` are skipped and listed.

## Run the tests

```bash
pytest -q
```

## Tech stack

- **Backend:** Python 3, Flask
- **PDF:** ReportLab, with pypdfium2 for the in-browser preview
- **Spreadsheets:** csv and openpyxl
- **Email:** smtplib (standard library)
- **Frontend:** HTML, CSS and a little vanilla JavaScript
- **Tests:** pytest

## Project structure

```
invoiceflow/
├── invoiceflow/
│   ├── app.py          # Flask routes
│   ├── core.py         # parsing, validation, invoice maths, ZIP
│   ├── pdf.py          # ReportLab invoice layout
│   ├── mailer.py       # optional SMTP sending
│   ├── templates/      # HTML pages
│   └── static/         # CSS
├── sample_data/        # example orders CSV
├── tests/              # pytest suite
├── docs/               # screenshots, sample PDF, demo video
└── run.py
```

## Roadmap ideas

- Saved business profiles and invoice numbering
- Multiple invoice templates
- Paid/unpaid tracking dashboard
- Docker image

## License

MIT © 2026 Zohaib Ullah. See [LICENSE](LICENSE).

---

Built by **Zohaib Ullah**, Full-Stack Developer · [GitHub](https://github.com/Zohaibullah19) · [LinkedIn](https://www.linkedin.com/in/zohaib-ullah-224841413/)
