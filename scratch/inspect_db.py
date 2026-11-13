import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.database import engine, init_db_with_fallback
from sqlalchemy import text

async def inspect():
    await init_db_with_fallback()
    async with engine.begin() as conn:
        res = await conn.execute(text("""
            SELECT table_name 
            FROM information_schema.tables 
            WHERE table_schema = 'public' 
            ORDER BY table_name;
        """))
        tables = [r[0] for r in res.fetchall()]
        print("Tables in public schema:", tables)
        for t in ['users', 'refresh_tokens', 'password_reset_tokens', 'email_change_requests']:
            if t in tables:
                cols = await conn.execute(text(f"""
                    SELECT column_name, data_type, is_nullable 
                    FROM information_schema.columns 
                    WHERE table_schema = 'public' AND table_name = '{t}'
                    ORDER BY ordinal_position;
                """))
                print(f"-- Table {t}:")
                for c in cols.fetchall():
                    print(f"   {c[0]}: {c[1]} (nullable: {c[2]})")
            else:
                print(f"Table {t} NOT FOUND!")

asyncio.run(inspect())

