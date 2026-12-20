"""Run InvoiceFlow locally:  python run.py  ->  http://127.0.0.1:5000"""
import os

from invoiceflow.app import app

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
