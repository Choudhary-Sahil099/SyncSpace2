
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.config import settings
from app.models import Base

engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True
)

Session = async_sessionmaker(
    engine,
    expire_on_commit=False
)


async def init_db():
    async with engine.begin() as conn:
        await conn.execute(
            text("SELECT pg_advisory_xact_lock(724156839)")
        )
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    async with Session() as db:
        yield db
