from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import get_settings

class Base(DeclarativeBase):
    pass

settings = get_settings()
if settings.database_url.startswith("sqlite"):
    args = {"check_same_thread": False}
elif "psycopg" in settings.database_url:
    # Disable server-side prepared statements so PgBouncer/Supavisor transaction pooling works.
    args = {"prepare_threshold": None}
else:
    args = {}
# Serverless platforms (DATABASE_POOL=null) should not keep idle connections between invocations.
pool = {"poolclass": NullPool} if settings.database_pool == "null" else {"pool_pre_ping": True}
engine = create_engine(settings.database_url, connect_args=args, **pool)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
