import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException

from app.api.deps import CurrentUser, SessionDep, TokenDep
from app.items import create_once, list_items, run_item_operation
from app.models import Item, ItemCreate, ItemPublic, ItemsPublic, ItemUpdate, Message

router = APIRouter(prefix="/items", tags=["items"])


@router.get(
    "/",
    response_model=ItemsPublic,
    responses={503: {"description": "Database temporarily unavailable"}},
)
def read_items(token: TokenDep, skip: int = 0, limit: int = 100) -> ItemsPublic:
    """Retrieve items."""
    return run_item_operation(
        token, lambda session, user: list_items(session, user, skip, limit)
    )


@router.get("/{id}", response_model=ItemPublic)
def read_item(session: SessionDep, current_user: CurrentUser, id: uuid.UUID) -> Any:
    """
    Get item by ID.
    """
    item = session.get(Item, id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if not current_user.is_superuser and (item.owner_id != current_user.id):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    return item


@router.post(
    "/",
    response_model=ItemPublic,
    responses={
        409: {"description": "Idempotency key already used with a different item"},
        503: {
            "description": "Database temporarily unavailable. Retry with the same key."
        },
    },
)
def create_item(
    *,
    token: TokenDep,
    item_in: ItemCreate,
    idempotency_key: Annotated[
        uuid.UUID | None, Header(alias="Idempotency-Key")
    ] = None,
) -> ItemPublic:
    """Create an item. Reuse the same key for retries of one submission."""
    # 기존 클라이언트도 한 HTTP 요청 안에서는 같은 키로 재시도한다.
    key = idempotency_key or uuid.uuid4()
    return run_item_operation(
        token, lambda session, user: create_once(session, user, key, item_in)
    )


@router.put("/{id}", response_model=ItemPublic)
def update_item(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    item_in: ItemUpdate,
) -> Any:
    """
    Update an item.
    """
    item = session.get(Item, id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if not current_user.is_superuser and (item.owner_id != current_user.id):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    update_dict = item_in.model_dump(exclude_unset=True)
    item.sqlmodel_update(update_dict)
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.delete("/{id}")
def delete_item(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Message:
    """
    Delete an item.
    """
    item = session.get(Item, id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    if not current_user.is_superuser and (item.owner_id != current_user.id):
        raise HTTPException(status_code=403, detail="Not enough permissions")
    session.delete(item)
    session.commit()
    return Message(message="Item deleted successfully")
