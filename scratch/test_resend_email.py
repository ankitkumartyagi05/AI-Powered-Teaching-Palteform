import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.services.email_service import send_password_reset_email

async def test_email():
    print("Testing send_password_reset_email via Resend...")
    res = await send_password_reset_email(
        to_email="ankitkumartyagi149@gmail.com",
        reset_token="PZ-RECOVERY-TOKEN-789012",
        display_name="Ankit Kumar Tyagi",
    )
    print("Email sent result:", res)

if __name__ == "__main__":
    asyncio.run(test_email())

