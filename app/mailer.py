import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger("uvicorn.error")


def send_reset_link(email: str, url: str) -> None:
    if not settings.smtp_host:
        # local development: no mail server, so show the link where the developer can see it
        log.info("Password reset link for %s: %s", email, url)
        return

    message = EmailMessage()
    message["Subject"] = "Reset your Campus Hub password"
    message["From"] = settings.mail_from
    message["To"] = email
    message.set_content(
        "Someone asked to reset the password for this account.\n\n"
        f"Open this link to choose a new password (valid for {settings.reset_token_minutes} minutes):\n"
        f"{url}\n\n"
        "If it wasn't you, ignore this email: your password stays the same."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
