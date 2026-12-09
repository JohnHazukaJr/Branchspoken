"""Sending email, like password reset links.

Set MAIL_SERVER (and the other MAIL_ settings in .env.example) to send for real.
Without it, emails are printed in the terminal running Flask, which is enough
to try things out on your own computer.
"""

import os
import smtplib
from email.message import EmailMessage


def configured():
    """True once MAIL_SERVER is set, so emails really go out."""
    return bool(os.environ.get("MAIL_SERVER", "").strip())


def send(to, subject, body):
    server = os.environ.get("MAIL_SERVER", "").strip()
    if not server:
        print(f"\n----- Email to {to} (MAIL_SERVER isn't set, so it's shown here) -----\n"
              f"Subject: {subject}\n\n{body}\n-----\n", flush=True)
        return

    username = os.environ.get("MAIL_USERNAME", "")
    message = EmailMessage()
    message["From"] = os.environ.get("MAIL_FROM") or username
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(server, int(os.environ.get("MAIL_PORT", "587")), timeout=15) as smtp:
        smtp.starttls()
        if username:
            smtp.login(username, os.environ.get("MAIL_PASSWORD", ""))
        smtp.send_message(message)
