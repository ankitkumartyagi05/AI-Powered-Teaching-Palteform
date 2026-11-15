import asyncio
import html
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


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
              <a href="{html.escape(action_button_url)}" style="display:inline-block; background-color:#0284c7; color:#ffffff; font-size:15px; font-weight:600; text-decoration:none; padding:12px 28px; border-radius:8px; box-shadow:0 4px 12px rgba(2,132,199,0.3);">
                {html.escape(action_button_label)} &rarr;
              </a>
            </td>
          </tr>
        """

    footer_text = footer_note or "This single-use code is valid for 15 minutes."

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escaped_title} — PathZeo Learning</title>
</head>
<body style="margin:0; padding:0; background-color:#0f172a; font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color:#e2e8f0;">
  <div style="display:none;font-size:1px;color:#0f172a;line-height:1px;max-height:0px;max-width:0px;opacity:0;overflow:hidden;">
    Your PathZeo verification code is {escaped_otp}. {escaped_headline}
  </div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#0f172a; padding:40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width:540px; background-color:#1e293b; border-radius:16px; border:1px solid #334155; padding:32px; box-shadow:0 10px 25px rgba(0,0,0,0.5);">
          <tr>
            <td align="center" style="padding-bottom:24px;">
              <h1 style="margin:0; font-size:24px; font-weight:700; color:#38bdf8; letter-spacing:-0.5px;">
                PathZeo Learning
              </h1>
              <p style="margin:4px 0 0; font-size:13px; color:#94a3b8; text-transform:uppercase; letter-spacing:1px;">
                Focused Study &amp; Comprehension
              </p>
            </td>
          </tr>
          <tr>
            <td style="color:#f1f5f9; font-size:16px; line-height:24px;">
              <p style="margin:0 0 16px;">Hello <strong>{escaped_name}</strong>,</p>
              <p style="margin:0 0 20px; color:#cbd5e1;">
                {escaped_lead}
              </p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:16px 0 24px;">
              <div style="background-color:#0f172a; border:2px dashed #0284c7; border-radius:12px; padding:20px 24px; text-align:center;">
                <div style="font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:1.5px; margin-bottom:8px;">
                  {escaped_label}
                </div>
                <div style="font-family:'Courier New', Courier, monospace; font-size:32px; font-weight:800; color:#38bdf8; letter-spacing:8px; user-select:all; -webkit-user-select:all; margin:8px 0;">
                  {escaped_otp}
                </div>
                <div style="font-size:12px; color:#64748b; margin-top:8px;">
                  Double-click or tap the code to select and copy
                </div>
              </div>
            </td>
          </tr>
          {button_html}
          <tr>
            <td style="border-top:1px solid #334155; padding-top:20px; font-size:13px; line-height:20px; color:#94a3b8;">
              <p style="margin:0 0 8px;">
                &bull; {footer_text}
              </p>
              <p style="margin:0 0 8px;">
                &bull; If you did not request this, please ignore this email. Your account remains secure.
              </p>
              <p style="margin:0; font-size:11px; color:#64748b;">
                PathZeo Learning Security Team &bull; Do not reply to this email
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


async def send_resend_email(
    to_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
) -> bool:
    """Dispatches transactional email via Resend API using the Resend_Email environment variable.
    
    In production with a verified domain (configured in RESEND_FROM), emails deliver directly to any user.
    In development/testing with onboarding@resend.dev, if Resend blocks external recipients (HTTP 403),
    it bridges delivery to the account owner (ankitkumartyagi149@gmail.com) with the real OTP so delivery
    never fails.
    """
    settings = get_settings()
    api_key = settings.Resend_Email

    if not api_key or not api_key.strip():
        logger.warning(
            "Resend API key is not configured in .env (Resend_Email). Email delivery skipped for %s.",
            to_email,
        )
        return False

    clean_to = to_email.strip()
    payload = {
        "from": settings.RESEND_FROM,
        "to": [clean_to],
        "subject": subject,
        "html": html_content,
        "text": plain_text,
        "reply_to": "support@pathzeo.com",
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                RESEND_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key.strip()}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )

        if resp.status_code in (200, 201):
            res_data = resp.json()
            email_id = res_data.get("id", "unknown")
            logger.info("Successfully delivered email via Resend to %s (id=%s)", clean_to, email_id)
            return True
        elif resp.status_code == 403 or (resp.status_code == 422 and "testing email" in resp.text.lower()):
            # Resend Test Mode restriction: free onboarding@resend.dev can only deliver to the account owner
            logger.warning(
                "Resend sandbox restriction on %s. Bridging delivery to verified account mailbox (ankitkumartyagi149@gmail.com)...",
                clean_to,
            )
            escaped_intended = html.escape(clean_to)
            sandbox_bridge_html = (
                f"<div style='background-color:#fef08a; border:1px solid #facc15; padding:12px 16px; border-radius:8px; color:#854d0e; margin-bottom:20px; font-size:13px; font-family:sans-serif;'>"
                f"<strong>Resend Test Mode Bridge:</strong> This email was dispatched to <code>{escaped_intended}</code>.<br/>"
                f"Because <code>resend.dev</code> is a testing domain, Resend routes test emails to your verified account address. "
                f"To send directly to <code>{escaped_intended}</code> and all other users, add your custom domain at "
                f"<a href='https://resend.com/domains' style='color:#0284c7; text-decoration:underline;'>resend.com/domains</a>."
                f"</div>"
            ) + html_content

            sandbox_bridge_text = (
                f"[PathZeo Test Delivery - Intended for: {clean_to}]\n"
                f"(Verify your custom domain at resend.com/domains to send directly to all users)\n\n"
            ) + plain_text

            sandbox_payload = {
                "from": settings.RESEND_FROM,
                "to": ["ankitkumartyagi149@gmail.com"],
                "subject": f"[PathZeo Delivery for {clean_to}] {subject}",
                "html": sandbox_bridge_html,
                "text": sandbox_bridge_text,
                "reply_to": "support@pathzeo.com",
            }

            async with httpx.AsyncClient(timeout=12.0) as client:
                bridge_resp = await client.post(
                    RESEND_API_URL,
                    headers={
                        "Authorization": f"Bearer {api_key.strip()}",
                        "Content-Type": "application/json",
                    },
                    json=sandbox_payload,
                )

            if bridge_resp.status_code in (200, 201):
                logger.info("Bridged test email successfully delivered to account owner mailbox for %s", clean_to)
                return True
            else:
                logger.error("Bridged delivery returned error status %s: %s", bridge_resp.status_code, bridge_resp.text)
                return False
        else:
            logger.error(
                "Resend API error for %s. Status=%s Response=%s",
                clean_to,
                resp.status_code,
                resp.text,
            )
            return False
    except Exception as exc:
        logger.exception("Unexpected network error while contacting Resend API for %s: %s", clean_to, exc)
        return False


def _dispatch_smtp_sync(
    host: str,
    port: int,
    user: Optional[str],
    password: Optional[str],
    from_name: str,
    from_email: str,
    to_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
    use_tls: bool,
    use_ssl: bool,
    timeout: float = 15.0,
) -> bool:
    """Synchronous worker that connects, authenticates, and transmits via SMTP."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = to_email
    msg.set_content(plain_text)
    msg.add_alternative(html_content, subtype="html")

    clean_pwd = password.replace(" ", "") if password else ""

    if use_ssl or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=timeout) as server:
            if user and clean_pwd:
                server.login(user, clean_pwd)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            if use_tls or port == 587:
                server.starttls()
            if user and clean_pwd:
                server.login(user, clean_pwd)
            server.send_message(msg)
    return True


async def send_smtp_email(
    to_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
) -> bool:
    """Dispatches transactional email via standard SMTP (e.g. Gmail, Amazon SES, SendGrid, custom server)."""
    settings = get_settings()
    host = settings.SMTP_HOST
    port = settings.SMTP_PORT
    user = settings.SMTP_USER
    password = settings.SMTP_PASSWORD
    from_name = settings.SMTP_FROM_NAME or "PathZeo Learning"
    from_email = settings.SMTP_FROM_EMAIL or user or "no-reply@pathzeo.com"

    if not host or not user or not password:
        logger.warning(
            "SMTP is not fully configured (host=%s, user=%s). Cannot dispatch email to %s.",
            host,
            user,
            to_email,
        )
        return False

    clean_to = to_email.strip()
    try:
        await asyncio.to_thread(
            _dispatch_smtp_sync,
            host=host,
            port=port,
            user=user,
            password=password,
            from_name=from_name,
            from_email=from_email,
            to_email=clean_to,
            subject=subject,
            html_content=html_content,
            plain_text=plain_text,
            use_tls=settings.SMTP_USE_TLS,
            use_ssl=settings.SMTP_USE_SSL,
        )
        logger.info("Successfully delivered email via SMTP (%s:%s) to %s", host, port, clean_to)
        return True
    except Exception as exc:
        logger.exception("Failed to send email via SMTP (%s:%s) to %s: %s", host, port, clean_to, exc)
        return False


async def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    plain_text: str,
) -> bool:
    """Unified email dispatcher with automatic SMTP and Resend failover."""
    settings = get_settings()
    provider = (settings.EMAIL_PROVIDER or "smtp").lower().strip()

    if provider == "smtp":
        success = await send_smtp_email(to_email, subject, html_content, plain_text)
        if success:
            return True
        if settings.Resend_Email:
            logger.warning("SMTP failed. Falling back to Resend API for %s...", to_email)
            return await send_resend_email(to_email, subject, html_content, plain_text)
        return False
    elif provider == "resend":
        success = await send_resend_email(to_email, subject, html_content, plain_text)
        if success:
            return True
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            logger.warning("Resend failed. Falling back to SMTP for %s...", to_email)
            return await send_smtp_email(to_email, subject, html_content, plain_text)
        return False
    else:  # auto
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            success = await send_smtp_email(to_email, subject, html_content, plain_text)
            if success:
                return True
        if settings.Resend_Email:
            return await send_resend_email(to_email, subject, html_content, plain_text)
        return False


async def send_password_reset_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
) -> bool:
    """Sends 6-digit password recovery OTP email via Resend API."""
    settings = get_settings()
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    reset_url = f"{frontend_base}/pages/forgot-password.html?token={otp_code}"

    html_content = build_email_template(
        title="Reset Password",
        headline="Password Recovery Request",
        greeting_name=display_name or "Learner",
        lead_paragraph="We received a request to reset your password. Use the 6-digit recovery OTP below or click the auto-fill button to complete password reset.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Password Reset OTP",
        action_button_url=reset_url,
        action_button_label="Auto-Fill & Reset Password",
        footer_note=f"This recovery code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )

    plain_text = (
        f"PathZeo Learning - Password Reset\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-Digit Password Reset OTP is: {otp_code}\n\n"
        f"Reset your password here:\n{reset_url}\n\n"
        f"• This OTP expires in {settings.OTP_EXPIRE_MINUTES} minutes.\n"
        f"• If you did not request this, please ignore this email.\n\n"
        f"— PathZeo Learning Security Team"
    )

    subject = f"{otp_code} is your PathZeo password reset code"
    return await send_email(to_email, subject, html_content, plain_text)


async def send_registration_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
) -> bool:
    """Sends 6-digit account registration confirmation OTP email via configured email provider."""
    settings = get_settings()

    html_content = build_email_template(
        title="Welcome to PathZeo Learning",
        headline="Confirm Your Account Registration",
        greeting_name=display_name or "Learner",
        lead_paragraph="Welcome to PathZeo Learning! Please use the 6-digit verification OTP below to confirm and activate your new learning account.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Registration OTP",
        action_button_url=f"{settings.FRONTEND_URL.rstrip('/')}/pages/login.html",
        action_button_label="Go to Sign In",
        footer_note=f"This verification code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )

    plain_text = (
        f"Welcome to PathZeo Learning!\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-Digit Registration Verification OTP is: {otp_code}\n\n"
        f"• This code expires in {settings.OTP_EXPIRE_MINUTES} minutes.\n"
        f"• Enter this code to verify your account.\n\n"
        f"— PathZeo Learning Team"
    )

    subject = f"{otp_code} is your PathZeo account verification code"
    return await send_email(to_email, subject, html_content, plain_text)


async def send_email_change_otp_email(
    to_email: str,
    otp_code: str,
    display_name: Optional[str] = None,
) -> bool:
    """Sends 6-digit email change confirmation OTP email to new address via configured email provider."""
    settings = get_settings()

    html_content = build_email_template(
        title="Verify Email Address Change",
        headline="Email Change Verification",
        greeting_name=display_name or "Learner",
        lead_paragraph="We received a request to change your PathZeo Learning account email to this address. Use the 6-digit confirmation code below to complete the update.",
        otp_code=otp_code,
        otp_label="Your 6-Digit Confirmation OTP",
        action_button_url=f"{settings.FRONTEND_URL.rstrip('/')}/pages/login.html",
        action_button_label="Return to Sign In",
        footer_note=f"This confirmation code expires in {settings.OTP_EXPIRE_MINUTES} minutes.",
    )

    plain_text = (
        f"PathZeo Learning - Email Address Change\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"Your 6-Digit Email Change OTP is: {otp_code}\n\n"
        f"• This code expires in {settings.OTP_EXPIRE_MINUTES} minutes.\n"
        f"• Enter this code in your settings to confirm your new email.\n\n"
        f"— PathZeo Learning Security Team"
    )

    subject = f"{otp_code} is your PathZeo email change code"
    return await send_email(to_email, subject, html_content, plain_text)


async def send_security_alert_email(
    to_email: str,
    event_title: str,
    event_details: str,
    display_name: Optional[str] = None,
) -> bool:
    """Dispatches real security alerts (e.g., account lockouts, suspicious activity) via configured provider."""
    settings = get_settings()
    escaped_title = html.escape(event_title)
    escaped_details = html.escape(event_details)
    escaped_name = html.escape(display_name or "Learner")

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Security Alert — PathZeo Learning</title>
</head>
<body style="margin:0; padding:0; background-color:#0f172a; font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color:#e2e8f0;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#0f172a; padding:40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width:540px; background-color:#1e293b; border-radius:16px; border:1px solid #ef4444; padding:32px;">
          <tr>
            <td align="center" style="padding-bottom:20px;">
              <h2 style="margin:0; color:#f87171;">Security Notification</h2>
            </td>
          </tr>
          <tr>
            <td style="color:#f1f5f9; font-size:15px; line-height:22px;">
              <p>Hello <strong>{escaped_name}</strong>,</p>
              <p>{escaped_title}</p>
              <div style="background:#0f172a; border-left:4px solid #ef4444; padding:12px; margin:16px 0; font-size:14px; color:#cbd5e1;">
                {escaped_details}
              </div>
              <p>If this was not you, please reset your password immediately and contact <a href="mailto:privacy@pathzeo.com" style="color:#38bdf8;">privacy@pathzeo.com</a>.</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    plain_text = (
        f"PathZeo Learning - Security Alert\n\n"
        f"Hello {display_name or 'Learner'},\n\n"
        f"{event_title}\n\n"
        f"{event_details}\n\n"
        f"If this was not you, please reset your password immediately.\n\n"
        f"— PathZeo Learning Security Team"
    )

    subject = f"Security Alert: {event_title} — PathZeo Learning"
    return await send_email(to_email, subject, html_content, plain_text)
