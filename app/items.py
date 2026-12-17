"""Item 등록과 목록 조회의 DB 전환 처리."""

import logging
import time
import uuid
from collections.abc import Callable

from fastapi import HTTPException
from sqlalchemy import exc
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, func, select

from app.api.deps import get_current_user
from app.core.db import engine
from app.models import Item, ItemCreate, ItemPublic, ItemsPublic, User

logger = logging.getLogger(__name__)


def _transient(error: exc.SQLAlchemyError) -> bool:
    if isinstance(error, (exc.TimeoutError, exc.DisconnectionError)):
        return True
    if not isinstance(error, exc.DBAPIError):
        return False
    code = getattr(error.orig, "sqlstate", None)
    if code:
        # 연결 오류, 승격 직전 읽기 전용 노드, PostgreSQL 중지·시작 중.
        return code.startswith("08") or code in {"25006", "57P01", "57P02", "57P03"}
    # psycopg가 연결 자체를 맺지 못한 경우에는 SQLSTATE가 없다.
    return error.connection_invalidated or isinstance(error, exc.OperationalError)


def run_item_operation[T](token: str, operation: Callable[[Session, User], T]) -> T:
    """한 번만 짧게 재시도한다. 긴 전환은 클라이언트가 같은 키로 이어 간다."""
    started = time.monotonic()
    for attempt in range(2):
        try:
            with Session(engine) as session:
                try:
                    # 사용자 조회가 첫 DB 접근이다. 이 단계부터 새 세션으로 반복한다.
                    user = get_current_user(session, token)
                    return operation(session, user)
                except exc.DBAPIError as error:
                    if _transient(error):
                        session.invalidate()
                    raise
        except exc.SQLAlchemyError as error:
            if not _transient(error):
                raise
            logger.warning(
                "Item DB unavailable (attempt %d): %s",
                attempt + 1,
                type(error).__name__,
            )
            if attempt or time.monotonic() - started >= 1:
                break
            time.sleep(0.2)

    raise HTTPException(
        status_code=503,
        detail="Database temporarily unavailable. Please retry.",
        headers={"Retry-After": "1", "Cache-Control": "no-store"},
    )


def create_once(
    session: Session, user: User, key: uuid.UUID, data: ItemCreate
) -> ItemPublic:
    # 두 API 서버가 동시에 받아도 사용자와 요청 키가 같으면 같은 기본 키를 쓴다.
    item_id = uuid.uuid5(user.id, f"items/{key}")
    statement = (
        insert(Item)
        .values(id=item_id, owner_id=user.id, **data.model_dump())
        .on_conflict_do_nothing(index_elements=["id"])
        .returning(Item)
    )
    item = session.exec(statement).scalar_one_or_none()
    if item is None:
        item = session.get(Item, item_id)
        if (
            item is None
            or item.owner_id != user.id
            or item.title != data.title
            or item.description != data.description
        ):
            raise HTTPException(
                status_code=409,
                detail="Idempotency key already used for a different item.",
            )

    # COMMIT 응답이 사라져도 다음 요청은 기존 행을 돌려준다. 저장 후 별도 조회는 피한다.
    result = ItemPublic.model_validate(item)
    session.commit()
    return result


def list_items(
    session: Session, current_user: User, skip: int, limit: int
) -> ItemsPublic:
    count_query = select(func.count()).select_from(Item)
    items_query = select(Item)
    if not current_user.is_superuser:
        count_query = count_query.where(Item.owner_id == current_user.id)
        items_query = items_query.where(Item.owner_id == current_user.id)

    count = session.exec(count_query).one()
    items = session.exec(
        items_query.order_by(col(Item.created_at).desc()).offset(skip).limit(limit)
    ).all()
    return ItemsPublic(
        data=[ItemPublic.model_validate(item) for item in items], count=count
    )
