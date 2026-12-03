from typing import Any

from psycopg import Connection, Error
from sqlalchemy import event
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.pool import ConnectionPoolEntry, PoolProxiedConnection
from sqlmodel import Session, create_engine, select

from app import crud
from app.core.config import settings
from app.models import User, UserCreate

engine = create_engine(
    str(settings.DATABASE_URL),
    pool_pre_ping=True,
    connect_args=(
        {"connect_timeout": 3, "target_session_attrs": "read-write"}
        if settings.DATABASE_REQUIRE_WRITER else {}
    ),
)


def require_writer(
    connection: Connection[Any],
    _record: ConnectionPoolEntry,
    _proxy: PoolProxiedConnection,
) -> None:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            state = cursor.fetchone()
        connection.rollback()
    except Error as exc:
        raise DisconnectionError("Cannot verify the PostgreSQL writer") from exc
    if state != ("off",):
        raise DisconnectionError("The PostgreSQL connection no longer points to a writer")


if settings.DATABASE_REQUIRE_WRITER:
    event.listen(engine, "checkout", require_writer)


# make sure all SQLModel models are imported (app.models) before initializing DB
# otherwise, SQLModel might fail to initialize relationships properly
# for more details: https://github.com/fastapi/full-stack-fastapi-template/issues/28


def init_db(session: Session) -> None:
    # Tables should be created with Alembic migrations
    # But if you don't want to use migrations, create
    # the tables un-commenting the next lines
    # from sqlmodel import SQLModel

    # This works because the models are already imported and registered from app.models
    # SQLModel.metadata.create_all(engine)

    user = session.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).first()
    if not user:
        user_in = UserCreate(
            email=settings.FIRST_SUPERUSER,
            password=settings.FIRST_SUPERUSER_PASSWORD,
            is_superuser=True,
        )
        user = crud.create_user(session=session, user_create=user_in)
