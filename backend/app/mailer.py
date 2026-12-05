"""Send email through Resend's HTTP API (not SMTP: many hosts block SMTP ports).

Without RESEND_API_KEY (local dev) the email is written to the log instead, so you can
copy the code from the terminal.
"""
import logging

import requests

from app.config import settings

log = logging.getLogger(__name__)


class EmailError(Exception):
    pass


def send_email(to: str, subject: str, text: str) -> None:
    if not settings.resend_api_key:
        log.warning("RESEND_API_KEY not set, email NOT sent. To %s | %s\n%s", to, subject, text)
        return
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={"from": settings.email_from, "to": [to], "subject": subject, "text": text},
            timeout=10,
        )
    except requests.RequestException as e:
        log.error("Email to %s failed: %s", to, e)
        raise EmailError from e
    if r.status_code >= 300:
        log.error("Email to %s failed: %s %s", to, r.status_code, r.text[:300])
        raise EmailError(r.status_code)
