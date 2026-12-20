"""Optional SMTP sending. Disabled unless SMTP_ENABLED=true in .env."""
from __future__ import annotations

import os
import smtplib
import ssl
import time
from email.message import EmailMessage


def smtp_config() -> dict:
    return {
        "enabled": os.getenv("SMTP_ENABLED", "false").strip().lower() in ("1", "true", "yes"),
        "host": os.getenv("SMTP_HOST", ""),
        "port": int(os.getenv("SMTP_PORT", "587") or 587),
        "user": os.getenv("SMTP_USER", ""),
        "password": os.getenv("SMTP_PASSWORD", ""),
        "sender": os.getenv("SMTP_FROM", "") or os.getenv("SMTP_USER", ""),
        "use_ssl": os.getenv("SMTP_SSL", "false").strip().lower() in ("1", "true", "yes"),
        "delay": float(os.getenv("SMTP_DELAY_SECONDS", "1") or 1),
    }


def is_enabled() -> bool:
    cfg = smtp_config()
    return cfg["enabled"] and bool(cfg["host"]) and bool(cfg["sender"])


def build_message(sender: str, to: str, business: str, number: str, total: str,
                  pdf: bytes, filename: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = f"Invoice {number} from {business}"
    msg.set_content(f"Hello,\n\nPlease find attached invoice {number} for {total}.\n\n"
                    f"Thank you,\n{business}\n")
    msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=filename)
    return msg


def send_all(messages: list[EmailMessage]) -> list[tuple[str, str]]:
    """Send messages; returns list of (recipient, 'sent' | 'error: ...')."""
    cfg = smtp_config()
    results = []
    ctx = ssl.create_default_context()
    server_cls = smtplib.SMTP_SSL if cfg["use_ssl"] else smtplib.SMTP
    kwargs = {"context": ctx} if cfg["use_ssl"] else {}
    with server_cls(cfg["host"], cfg["port"], timeout=30, **kwargs) as server:
        if not cfg["use_ssl"]:
            server.starttls(context=ctx)
        if cfg["user"]:
            server.login(cfg["user"], cfg["password"])
        for i, msg in enumerate(messages):
            try:
                server.send_message(msg)
                results.append((msg["To"], "sent"))
            except Exception as exc:  # keep going for other clients
                results.append((msg["To"], f"error: {exc}"))
            if i < len(messages) - 1:
                time.sleep(cfg["delay"])  # gentle rate limit
    return results
