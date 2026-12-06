import json
import logging
import smtplib
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr

from app.config import settings

log = logging.getLogger("uvicorn.error")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def send_mail(to: str, subject: str, text: str) -> None:
    # the first way that is configured wins: Brevo's HTTP API (Render free blocks SMTP ports),
    # an SMTP server (our own server later), or the log (local development)
    if settings.brevo_api_key:
        send_with_brevo(to, subject, text)
    elif settings.smtp_host:
        send_with_smtp(to, subject, text)
    else:
        log.info("Email to %s: %s\n%s", to, subject, text)


def send_with_brevo(to: str, subject: str, text: str) -> None:
    sender_name, sender_email = parseaddr(settings.mail_from)
    data = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
    }
    headers = {
        "api-key": settings.brevo_api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    request = urllib.request.Request(BREVO_URL, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 201:
            raise RuntimeError(f"Brevo API returned status {response.status}: {response.read().decode('utf-8')}")


def send_with_smtp(to: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = to
    message.set_content(text)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def send_reset_link(email: str, url: str) -> None:
    send_mail(
        email,
        "Reset your Dnipro Campus Hub password",
        "Hi,\n\n"
        "We got a request to reset the password for your Dnipro Campus Hub account.\n\n"
        "To choose a new password, open this link:\n"
        f"{url}\n\n"
        f"The link works for {settings.reset_token_minutes} minutes and only once.\n\n"
        "Didn't ask for this? You can safely ignore this email. Your password won't change.\n\n"
        "Best,\n"
        "The Dnipro Campus Hub team",
    )
