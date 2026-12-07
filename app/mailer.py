import html
import json
import logging
import smtplib
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr

from app.config import settings

log = logging.getLogger("uvicorn.error")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def send_mail(to: str, subject: str, text: str, html_body: str | None = None) -> None:
    # the first way that is configured wins: Brevo's HTTP API (Render free blocks SMTP ports),
    # an SMTP server (our own server later), or the log (local development).
    # text is always sent too: mail apps that don't show HTML fall back to it
    if settings.brevo_api_key:
        send_with_brevo(to, subject, text, html_body)
    elif settings.smtp_host:
        send_with_smtp(to, subject, text, html_body)
    else:
        log.info("Email to %s: %s\n%s", to, subject, text)


def send_with_brevo(to: str, subject: str, text: str, html_body: str | None = None) -> None:
    sender_name, sender_email = parseaddr(settings.mail_from)
    data = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
    }
    if html_body:
        data["htmlContent"] = html_body
    headers = {
        "api-key": settings.brevo_api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    request = urllib.request.Request(BREVO_URL, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 201:
            raise RuntimeError(f"Brevo API returned status {response.status}: {response.read().decode('utf-8')}")


def send_with_smtp(to: str, subject: str, text: str, html_body: str | None = None) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = to
    message.set_content(text)
    if html_body:
        message.add_alternative(html_body, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def send_reset_link(email: str, url: str) -> None:
    minutes = settings.reset_token_minutes
    text = (
        "Hi,\n\n"
        "We got a request to reset the password for your Dnipro Campus Hub account.\n\n"
        "To choose a new password, open this link:\n"
        f"{url}\n\n"
        f"The link works for {minutes} minutes and only once.\n\n"
        "Didn't ask for this? You can safely ignore this email. Your password won't change.\n\n"
        "Best,\n"
        "The Dnipro Campus Hub team"
    )
    link = html.escape(url)
    html_body = (
        "<p>Hi,</p>"
        "<p>We got a request to reset the password for your Dnipro Campus Hub account.</p>"
        f'<p>To choose a new password, open this <a href="{link}">link</a>.</p>'
        f"<p>The link works for {minutes} minutes and only once.</p>"
        "<p>Didn't ask for this? You can safely ignore this email. Your password won't change.</p>"
        "<p>Best,<br>The Dnipro Campus Hub team</p>"
    )
    send_mail(email, "Reset your Dnipro Campus Hub password", text, html_body)


def send_verification_link(email: str, url: str) -> None:
    hours = settings.verify_email_hours
    text = (
        "Hi,\n\n"
        "Thanks for joining Dnipro Campus Hub! Please confirm that this email is yours:\n"
        f"{url}\n\n"
        f"The link works for {hours} hours.\n\n"
        "Didn't create an account? You can safely ignore this email.\n\n"
        "Best,\n"
        "The Dnipro Campus Hub team"
    )
    link = html.escape(url)
    html_body = (
        "<p>Hi,</p>"
        f'<p>Thanks for joining Dnipro Campus Hub! Please <a href="{link}">confirm your email</a>.</p>'
        f"<p>The link works for {hours} hours.</p>"
        "<p>Didn't create an account? You can safely ignore this email.</p>"
        "<p>Best,<br>The Dnipro Campus Hub team</p>"
    )
    send_mail(email, "Confirm your Dnipro Campus Hub email", text, html_body)


def send_password_changed(email: str) -> None:
    # sent after every reset: if it wasn't the owner, they learn about it right away
    url = f"{settings.app_url}/forgot-password"
    text = (
        "Hi,\n\n"
        "The password for your Dnipro Campus Hub account was just changed.\n\n"
        "If it was you, there is nothing else to do.\n\n"
        "If it wasn't you, reset your password right away:\n"
        f"{url}\n\n"
        "Best,\n"
        "The Dnipro Campus Hub team"
    )
    link = html.escape(url)
    html_body = (
        "<p>Hi,</p>"
        "<p>The password for your Dnipro Campus Hub account was just changed.</p>"
        "<p>If it was you, there is nothing else to do.</p>"
        f'<p>If it wasn\'t you, <a href="{link}">reset your password</a> right away.</p>'
        "<p>Best,<br>The Dnipro Campus Hub team</p>"
    )
    send_mail(email, "Your Dnipro Campus Hub password was changed", text, html_body)


def send_account_deleted(email: str) -> None:
    text = (
        "Hi,\n\n"
        "Your Dnipro Campus Hub account was deleted, as you asked. "
        "Your name, email and memberships are gone. Posts you made are now signed \"Deleted user\".\n\n"
        "If you want to come back, you can register again with this email. You will start with a new account.\n\n"
        "Best,\n"
        "The Dnipro Campus Hub team"
    )
    html_body = (
        "<p>Hi,</p>"
        "<p>Your Dnipro Campus Hub account was deleted, as you asked. "
        "Your name, email and memberships are gone. Posts you made are now signed \"Deleted user\".</p>"
        "<p>If you want to come back, you can register again with this email. "
        "You will start with a new account.</p>"
        "<p>Best,<br>The Dnipro Campus Hub team</p>"
    )
    send_mail(email, "Your Dnipro Campus Hub account was deleted", text, html_body)
