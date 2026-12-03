from unittest.mock import MagicMock

import pytest
from fastapi import Response
from sqlalchemy.exc import DisconnectionError

from app.api.routes import utils
from app.core.db import require_writer


@pytest.mark.parametrize(("state", "writable"), [(("off",), True), (("on",), False), (None, False)])
def test_checkout_keeps_only_writer_connections(state: tuple[str] | None, writable: bool) -> None:
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = state
    if writable:
        require_writer(connection, MagicMock(), MagicMock())
    else:
        with pytest.raises(DisconnectionError):
            require_writer(connection, MagicMock(), MagicMock())
    cursor.execute.assert_called_once_with("SHOW transaction_read_only")
    connection.rollback.assert_called_once()


@pytest.mark.parametrize(("writable", "status"), [(True, 200), (False, 503)])
def test_database_readiness_reports_the_writer(
    monkeypatch: pytest.MonkeyPatch, writable: bool, status: int,
) -> None:
    engine = MagicMock()
    query = engine.begin.return_value.__enter__.return_value.exec_driver_sql
    query.return_value.one.return_value = ("10.0.0.1", writable, False)
    monkeypatch.setattr(utils, "engine", engine)
    response = Response()
    assert utils.database_readiness(response) is writable
    assert response.status_code == status
    assert (response.headers["X-Albatross-Database"] != "unavailable") is writable
    assert "transaction_read_only" in query.call_args.args[0]
