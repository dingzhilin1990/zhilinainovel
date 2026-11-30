"""数据库引擎与会话管理。"""

import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from src import config
from src.database.models import Base


def _prepare_sqlite(url: str) -> tuple[str, dict]:
    """确保 sqlite 文件目录存在，并允许跨线程使用。"""
    if not url.startswith("sqlite"):
        return url, {"pool_pre_ping": True}

    path = url.split("sqlite:///", 1)[-1]
    if path and path != ":memory:":
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
    return url, {"connect_args": {"check_same_thread": False}}


_url, _kwargs = _prepare_sqlite(config.DATABASE_URL)
engine = create_engine(_url, future=True, **_kwargs)

if _url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - 依赖真实 sqlite
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _migrate()


# 老库升级：create_all 只会建新表，不会给已有表加列。
# SQLite 加列是安全的（不锁表、不丢数据），所以这里按需 ALTER。
_ADDED_COLUMNS = {
    "gene_templates": [
        ("kind", "VARCHAR(20) DEFAULT 'genre'"),
        ("payload", "JSON"),
        ("source", "VARCHAR(100) DEFAULT ''"),
        ("uses", "INTEGER DEFAULT 0"),
        ("novel_id", "INTEGER"),
    ],
    "golden_sentences": [
        ("used_chapter", "INTEGER"),
    ],
    "chapters": [],
    "characters": [
        ("secrets", "TEXT"),
        ("reveal_chapter", "INTEGER DEFAULT 0"),
    ],
    "scheduler_state": [
        ("boot_id", "VARCHAR(40) DEFAULT ''"),
    ],
}


def _migrate() -> None:
    from sqlalchemy import text

    if not _url.startswith("sqlite"):
        return
    with engine.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            if not columns:
                continue
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
            if not existing:
                continue
            for name, ddl in columns:
                if name in existing:
                    continue
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def get_session():
    """FastAPI 依赖注入用。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
