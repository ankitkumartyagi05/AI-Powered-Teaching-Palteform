import html
import logging
from typing import Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


def build_password_reset_html(
    display_name: Optional[str],
    reset_token: str,
    reset_url: str,
) -> str:
    escaped_name = html.escape(display_name or "Learner")
    escaped_token = html.escape(reset_token)
    escaped_url = html.escape(reset_url)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Reset Your Password — PathZeo Learning</title>
</head>
<body style="margin:0; padding:0; background-color:#0f172a; font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color:#e2e8f0;">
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
                We received a request to reset the password for your PathZeo Learning account. Use the recovery token below or click the button to reset your password.
              </p>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:16px 0 24px;">
              <div style="background-color:#0f172a; border:2px dashed #0284c7; border-radius:12px; padding:18px 24px; text-align:center;">
                <div style="font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:1.5px; margin-bottom:8px;">
                  Your Recovery Token / OTP
                </div>
                <div style="font-family:'Courier New', Courier, monospace; font-size:20px; font-weight:700; color:#38bdf8; word-break:break-all; letter-spacing:1px;">
                  {escaped_token}
                </div>
              </div>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding-bottom:28px;">
              <a href="{escaped_url}" style="display:inline-block; background-color:#0284c7; color:#ffffff; font-size:15px; font-weight:600; text-decoration:none; padding:12px 28px; border-radius:8px; box-shadow:0 4px 12px rgba(2,132,199,0.3);">
                Reset Password Now &rarr;
              </a>
            </td>
          </tr>
          <tr>
            <td style="border-top:1px solid #334155; padding-top:20px; font-size:13px; line-height:20px; color:#94a3b8;">
              <p style="margin:0 0 8px;">
                &bull; This single-use recovery token is valid for <strong>15 minutes</strong>.
              </p>
              <p style="margin:0 0 8px;">
                &bull; If you did not request this password reset, please ignore this email. Your account remains secure.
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


async def send_password_reset_email(
    to_email: str,
    reset_token: str,
    display_name: Optional[str] = None,
) -> bool:
    """Sends a password recovery email containing the token/OTP via Resend API."""
    settings = get_settings()
    api_key = settings.effective_resend_api_key

    if not api_key:
        logger.warning(
            "Resend API key not configured in .env (Resend_Email / RESEND_API_KEY). "
            "Password reset email skipped for %s.",
            to_email,
        )
        return False

    frontend_base = settings.FRONTEND_URL.rstrip("/")
    reset_url = f"{frontend_base}/pages/forgot-password.html?token={reset_token}"
    html_content = build_password_reset_html(display_name, reset_token, reset_url)

    payload = {
        "from": settings.RESEND_FROM,
        "to": [to_email],
        "subject": "PathZeo Learning — Password Recovery Token",
        "html": html_content,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                RESEND_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )

        if resp.status_code in (200, 201):
            res_data = resp.json()
            email_id = res_data.get("id", "unknown")
            logger.info("Successfully sent password reset email via Resend to %s (id=%s)", to_email, email_id)
            return True
        else:
            logger.error(
                "Failed to send email via Resend to %s. Status=%s Response=%s",
                to_email,
                resp.status_code,
                resp.text,
            )
            return False
    except Exception as exc:
        logger.exception("Unexpected error while sending email via Resend to %s: %s", to_email, exc)
        return False

