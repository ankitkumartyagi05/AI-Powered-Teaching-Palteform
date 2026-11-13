import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.database import AsyncSessionLocal, init_db_with_fallback
from app.services.auth_service import create_password_reset
from app.models import PasswordResetToken, User
from sqlalchemy import select

async def main():
    await init_db_with_fallback()
    print("Requesting password reset for ankitkumartyagi149@gmail.com...")
    async with AsyncSessionLocal() as session:
        res = await create_password_reset(session, "ankitkumartyagi149@gmail.com")
        print("API Response:", res)

        u = (await session.execute(select(User).where(User.email == "ankitkumartyagi149@gmail.com"))).scalar_one()
        prt = (await session.execute(
            select(PasswordResetToken)
            .where(PasswordResetToken.user_id == u.id, PasswordResetToken.used_at.is_(None))
            .order_by(PasswordResetToken.created_at.desc())
        )).scalars().first()

        print(f"Latest token in DB for {u.email}: id={prt.id}, expires_at={prt.expires_at}")

if __name__ == "__main__":
    asyncio.run(main())

