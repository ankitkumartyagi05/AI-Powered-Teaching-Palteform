import html
import logging
import os
import smtplib
import ssl
import sys
import time
from email.message import EmailMessage
from typing import Dict, List, Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_mock_sent_emails: List[Dict[str, str]] = []


class EmailDeliveryError(RuntimeError):
    """Raised when Brevo cannot accept a transactional email."""


def is_mock_email_enabled() -> bool:
    return (
        "pytest" in sys.modules
        or os.environ.get("PYTEST_CURRENT_TEST") is not None
        or os.environ.get("MOCK_EMAIL", "").lower() in ("true", "1")
        or get_settings().APP_ENV.lower() in ("test", "testing")
    )


def get_mock_sent_emails() -> List[Dict[str, str]]:
    return list(_mock_sent_emails)


def clear_mock_sent_emails() -> None:
    _mock_sent_emails.clear()


def _capture_mock_email(to_email: str, subject: str, html_content: str, plain_text: str) -> None:
    _mock_sent_emails.append(
        {
            "to": to_email,
            "subject": subject,
            "html": html_content,
            "text": plain_text,
            "timestamp": str(time.time()),
        }
    )


def build_email_template(
    title: str,
    headline: str,
    greeting_name: str,
    lead_paragraph: str,
    otp_code: str,
    otp_label: str,
    action_button_url: Optional[str] = None,
    action_button_label: Optional[str] = None,
    footer_note: Optional[str] = None,
) -> str:
    escaped_title = html.escape(title)
    escaped_headline = html.escape(headline)
    escaped_name = html.escape(greeting_name or "Learner")
    escaped_lead = html.escape(lead_paragraph)
    escaped_otp = html.escape(otp_code)
    escaped_label = html.escape(otp_label)

    button_html = ""
    if action_button_url and action_button_label:
        button_html = f"""
          <tr>
            <td align="center" style="padding-bottom:28px;">
              <a href="{html.escape(action_button_url)}" style="display:inline-block; background-color:#0284c7; color:#ffffff; font-size:15px; font-weight:600; text-decoration:none; padding:12px 28px; border-radius:8px;">
                {html.escape(action_button_label)} &rarr;
              </a>
            </td>
          </tr>
        """

    footer_text = html.escape(footer_note or "This single-use code is valid for 5 minutes.")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escaped_title} — AI Teaching Platform</title>
</head>
<body style="margin:0; padding:0; background-color:#0f172a; font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color:#e2e8f0;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#0f172a; padding:40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width:540px; background-color:#1e293b; border-radius:16px; border:1px solid #334155; padding:32px;">
          <tr><td align="center" style="padding-bottom:24px;">
            <h1 style="margin:0; font-size:24px; color:#38bdf8;">AI Teaching Platform</h1>
          </td></tr>
          <tr><td style="color:#f1f5f9; font-size:16px; line-height:24px;">
            <p>Hello <strong>{escaped_name}</strong>,</p>
            <p style="color:#cbd5e1;">{escaped_lead}</p>
          </td></tr>
          <tr><td align="center" style="padding:16px 0 24px;">
            <div style="background-color:#0f172a; border:2px dashed #0284c7; border-radius:12px; padding:20px 24px;">
              <div style="font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:1.5px;">{escaped_label}</div>
              <div style="font-family:monospace; font-size:32px; font-weight:800; color:#38bdf8; letter-spacing:8px; margin:8px 0;">{escaped_otp}</div>
            </div>
          </td></tr>
          {button_html}
          <tr><td style="border-top:1px solid #334155; padding-top:20px; font-size:13px; line-height:20px; color:#94a3b8;">
            <p>{footer_text}</p>
            <p>If you did not request this, please ignore this email.</p>
            <p style="font-size:11px; color:#64748b;">AI Teaching Platform Security Team • Do not reply</p>
          </td></tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


async def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
) -> None:
    """Send through Brevo, or fall back to configured SMTP."""
    clean_to = to_email.strip().lower()
    if is_mock_email_enabled():
        _capture_mock_email(clean_to, subject, html_content, plain_text)
        logger.info("Captured mocked transactional email for %s", clean_to)
        return

    settings = get_settings()
    api_url = settings.BREVO_API_URL.strip()
    api_key = settings.BREVO_API_KEY.strip()
    sender_email = (settings.BREVO_SENDER_EMAIL or getattr(settings, "SMTP_FROM_EMAIL", "") or getattr(settings, "SMTP_USER", "")).strip()
    if api_key:
        if not sender_email:
            raise EmailDeliveryError("Brevo sender email must be configured.")
        if not api_url.startswith("https://"):
            raise EmailDeliveryError("Brevo API URL must use HTTPS.")

        payload = {
            "sender": {"name": settings.BREVO_SENDER_NAME, "email": sender_email},
            "to": [{"email": clean_to}],
            "subject": subject,
            "htmlContent": html_content,
            "textContent": plain_text,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    api_url,
                    headers={
                        "api-key": api_key,
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            logger.error("Brevo rejected a transactional email (HTTP %s).", exc.response.status_code)
            raise EmailDeliveryError("Brevo rejected the transactional email.") from exc
        except httpx.RequestError as exc:
            logger.error("Could not reach the Brevo Transactional Email API.")
            raise EmailDeliveryError("Could not reach the Brevo Transactional Email API.") from exc
        return

    smtp_host = getattr(settings, "SMTP_HOST", "").strip()
    smtp_user = getattr(settings, "SMTP_USER", "").strip()
    smtp_password = getattr(settings, "SMTP_PASSWORD", "")
    if not (smtp_host and smtp_user and smtp_password and sender_email):
        raise EmailDeliveryError("Brevo or SMTP email credentials must be configured.")

    message = EmailMessage()
    message["From"] = f"{settings.BREVO_SENDER_NAME} <{sender_email}>"
    message["To"] = clean_to
    message["Subject"] = subject
    message.set_content(plain_text)
    message.add_alternative(html_content, subtype="html")

    try:
        port = int(getattr(settings, "SMTP_PORT", 587))
        context = ssl.create_default_context()
        if getattr(settings, "SMTP_USE_TLS", True):
            with smtplib.SMTP(smtp_host, port, timeout=15) as smtp:
                smtp.starttls(context=context)
                smtp.login(smtp_user, smtp_password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(smtp_host, port, timeout=15) as smtp:
                smtp.login(smtp_user, smtp_password)
                smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        logger.error("Could not deliver transactional email through SMTP.")
        raise EmailDeliveryError("Could not deliver transactional email.") from exc


async def send_community_response_email(
    to_email: str,
    recipient_name: str,
    response_title: str,
    response_text: str,
    context: str,
) -> None:
    safe_name = html.escape(recipient_name or "Learner")
    safe_title = html.escape(response_title)
    safe_response = html.escape(response_text).replace("\n", "<br>")
    safe_context = html.escape(context)
    html_content = f"""<!DOCTYPE html>
<html lang="en"><body style="margin:0;padding:32px;background:#0f172a;color:#e2e8f0;font-family:Arial,sans-serif;">
  <div style="max-width:600px;margin:auto;padding:28px;background:#1e293b;border:1px solid #334155;border-radius:14px;">
    <h1 style="color:#38bdf8;font-size:22px;">PathZeo Learning</h1>
    <p>Hello <strong>{safe_name}</strong>,</p>
    <p>Our team has responded to your {safe_context}:</p>
    <h2 style="font-size:17px;">{safe_title}</h2>
    <div style="padding:16px;background:#0f172a;border-left:4px solid #8b5cf6;border-radius:8px;line-height:1.6;">{safe_response}</div>
    <p style="color:#94a3b8;font-size:12px;margin-top:24px;">This is an automated notification from PathZeo Learning.</p>
  </div>
</body></html>"""
    plain_text = (
        f"Hello {recipient_name or 'Learner'},\n\n"
        f"Our team has responded to your {context}:\n\n"
        f"{response_title}\n\n{response_text}\n\n"
        "PathZeo Learning"
    )
    await send_email(to_email, f"Response to your PathZeo {context}", html_content, plain_text)


async def send_password_reset_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
) -> None:
    settings = get_settings()
    html_content = build_email_template(
        title="Reset Password",
        headline="Password Recovery Request",
        greeting_name=display_name or "Learner",
        lead_paragraph="Use this code to verify your password reset request.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Password Reset Code",
        footer_note=f"This recovery code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )
    plain_text = (
        f"AI Teaching Platform - Password Reset\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-digit password reset code is: {otp_code}\n\n"
        f"This code expires in {settings.OTP_EXPIRE_MINUTES} minutes. "
        "If you did not request this, please ignore this email."
    )
    await send_email(to_email, "Password reset verification code", html_content, plain_text)


async def send_registration_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
    action_button_url: Optional[str] = None,
) -> None:
    settings = get_settings()
    html_content = build_email_template(
        title="Verify Your Account",
        headline="Confirm Your Account Registration",
        greeting_name=display_name or "Learner",
        lead_paragraph="Use this code to verify your email address and activate your account.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Registration Code",
        action_button_url=action_button_url or f"{settings.FRONTEND_URL.rstrip('/')}/pages/login.html",
        action_button_label="Verify Account",
        footer_note=f"This verification code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )
    plain_text = (
        f"AI Teaching Platform - Email Verification\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-digit registration code is: {otp_code}\n\n"
        f"Verify with this link: {action_button_url or f'{settings.FRONTEND_URL.rstrip('/')}/pages/login.html'}\n\n"
        f"This code and link expire in {settings.OTP_EXPIRE_MINUTES} minutes."
    )
    await send_email(to_email, "Verify your AI Teaching Platform account", html_content, plain_text)


async def send_email_change_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
) -> None:
    settings = get_settings()
    html_content = build_email_template(
        title="Verify Email Address Change",
        headline="Email Change Verification",
        greeting_name=display_name or "Learner",
        lead_paragraph="Use this code to confirm the new email address for your account.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Confirmation Code",
        footer_note=f"This confirmation code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )
    plain_text = (
        f"AI Teaching Platform - Email Change\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-digit email change code is: {otp_code}\n\n"
        f"This code expires in {settings.OTP_EXPIRE_MINUTES} minutes."
    )
    await send_email(to_email, "Verify your new email address", html_content, plain_text)


async def send_security_alert_email(
    to_email: str,
    event_title: str,
    event_details: str,
    display_name: Optional[str] = None,
) -> None:
    escaped_title = html.escape(event_title)
    escaped_details = html.escape(event_details)
    escaped_name = html.escape(display_name or "Learner")
    html_content = (
        "<div style='font-family:sans-serif;max-width:600px;margin:auto;'>"
        "<h2>Security Notification</h2>"
        f"<p>Hello <strong>{escaped_name}</strong>,</p>"
        f"<p>{escaped_title}</p><p>{escaped_details}</p>"
        "<p>If this was not you, reset your password immediately.</p></div>"
    )
    plain_text = (
        f"AI Teaching Platform - Security Alert\n\nHello {display_name or 'Learner'},\n\n"
        f"{event_title}\n\n{event_details}\n\nIf this was not you, reset your password immediately."
    )
    await send_email(to_email, f"Security alert — {event_title}", html_content, plain_text)
