"""
SQLAlchemy model + engine/session setup. SQLite by default; swapping
DATABASE_URL for Postgres later is a config change, not a rewrite. Sync
SQLAlchemy — FastAPI runs sync route functions in a threadpool
automatically, so this doesn't need an async ORM for a project this size.
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get_settings

Base = declarative_base()


class InvestigationRecord(Base):
    __tablename__ = "investigations"

    id = Column(String, primary_key=True)
    dataset_id = Column(String, nullable=False)
    dataset_filename = Column(String, nullable=False)
    question = Column(String, nullable=False)
    status = Column(String, nullable=False, default="running")
    final_report = Column(JSON, nullable=True)
    events = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {"check_same_thread": False} if "sqlite" in settings.database_url else {}
        _engine = create_engine(settings.database_url, connect_args=connect_args)
        Base.metadata.create_all(_engine)
    return _engine


def get_session():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine())
    return _SessionLocal()
