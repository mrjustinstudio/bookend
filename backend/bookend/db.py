from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def _engine():
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    eng = create_engine(
        f"sqlite:///{settings.db_path}",
        future=True,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return eng


engine = _engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# The Bookend that last opened the database (the settings table), so the
# backup made before an upgrade can say which version it came from.
VERSION_KEY = "bookend.version"


def init_db(backup_first: bool = True) -> int:
    """Bring the database up to date (bookend/migrations.py); its version.
    With ``backup_first``, a backup is made before any upgrade runs
    (services/backups.before_upgrade). A restore passes False: the database
    it puts back is a backup already, and it made a fresh one first."""
    from . import __version__
    from .migrations import upgrade

    before = None
    if backup_first:
        from .services.backups import before_upgrade as before
    schema = upgrade(engine, before)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO settings (key, value) VALUES (:key, :value)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            ),
            {"key": VERSION_KEY, "value": __version__},
        )
    return schema


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
