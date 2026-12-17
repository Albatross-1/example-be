import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import exc
from sqlmodel import Session, select

from app import items
from app.core.config import settings
from app.core.db import engine
from app.models import Item, User

URL = f"{settings.API_V1_STR}/items/"


def submission(auth: dict[str, str]) -> dict[str, str]:
    return {**auth, "Idempotency-Key": str(uuid.uuid4())}


def matching_items(title: str) -> list[Item]:
    with Session(engine) as session:
        return list(session.exec(select(Item).where(Item.title == title)).all())


def test_concurrent_same_key_and_conflict(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    headers = submission(superuser_token_headers)
    data = {"title": str(uuid.uuid4()), "description": "same submission"}

    def send() -> dict[str, Any]:
        response = client.post(URL, headers=headers, json=data)
        assert response.status_code == 200
        saved = response.json()
        assert isinstance(saved, dict)
        return saved

    with ThreadPoolExecutor(max_workers=6) as pool:
        requests = [pool.submit(send) for _ in range(6)]
        results = [task.result() for task in requests]
    assert all(result == results[0] for result in results)
    assert results[0]["created_at"] is not None
    assert len(matching_items(data["title"])) == 1
    changed = {**data, "description": "changed"}
    assert client.post(URL, headers=headers, json=changed).status_code == 409
    assert send() == results[0]


def test_separate_users_and_intentional_new_submission(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
) -> None:
    first = submission(superuser_token_headers)
    other = {**normal_user_token_headers, "Idempotency-Key": first["Idempotency-Key"]}
    data = {"title": str(uuid.uuid4())}
    results = [
        client.post(URL, headers=headers, json=data).json()
        for headers in (
            first,
            other,
            submission(superuser_token_headers),
            superuser_token_headers,
            superuser_token_headers,
        )
    ]
    assert len({r["id"] for r in results}) == len(results)
    assert results[0]["owner_id"] != results[1]["owner_id"]
    assert len(matching_items(data["title"])) == len(results)


def test_disconnected_after_real_commit(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = Session.commit
    attempts = 0

    def lost_ack(session: Session) -> None:
        nonlocal attempts
        attempts += 1
        original(session)
        if attempts == 1:
            raise exc.OperationalError(None, None, psycopg.OperationalError("lost ACK"))

    monkeypatch.setattr(Session, "commit", lost_ack)
    body = {"title": str(uuid.uuid4())}
    headers = submission(superuser_token_headers)
    result = client.post(URL, headers=headers, json=body)
    assert result.status_code == 200
    assert attempts == 2
    assert client.post(URL, headers=headers, json=body).json() == result.json()
    assert len(matching_items(body["title"])) == 1


@pytest.mark.parametrize("method", ["POST", "GET"])
def test_failover_during_user_lookup(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
) -> None:
    original = Session.get
    sessions = []

    def broken(session: Session, entity: Any, *args: Any, **kwargs: Any) -> Any:
        if entity is User:
            sessions.append(session)
            if len(sessions) <= 2:
                raise exc.OperationalError(
                    None,
                    None,
                    psycopg.errors.ConnectionTimeout("internal database endpoint"),
                )
        return original(session, entity, *args, **kwargs)

    monkeypatch.setattr(Session, "get", broken)
    headers = submission(superuser_token_headers)
    body = {"title": str(uuid.uuid4())} if method == "POST" else None
    response = client.request(method, URL, headers=headers, json=body)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert "internal database" not in response.text
    assert len(sessions) == 2 and sessions[0] is not sessions[1]
    assert client.request(method, URL, headers=headers, json=body).status_code == 200
    if body:
        assert len(matching_items(body["title"])) == 1


def test_retry_only_temporary_failures(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    assert items._transient(
        exc.OperationalError(None, None, psycopg.errors.AdminShutdown())
    )
    assert items._transient(
        exc.OperationalError(None, None, psycopg.errors.ReadOnlySqlTransaction())
    )
    assert not items._transient(
        exc.OperationalError(None, None, psycopg.errors.InvalidPassword())
    )
    assert not items._transient(
        exc.IntegrityError(None, None, psycopg.errors.UniqueViolation())
    )
    data = {"title": "reject invalid headers"}
    assert (
        client.post(
            URL, headers={"Idempotency-Key": str(uuid.uuid4())}, json=data
        ).status_code
        == 401
    )
    assert (
        client.post(
            URL,
            headers={**superuser_token_headers, "Idempotency-Key": "bad-key"},
            json=data,
        ).status_code
        == 422
    )
