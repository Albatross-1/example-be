from hashlib import sha256

from fastapi import APIRouter, Depends, Response
from pydantic.networks import EmailStr
from sqlalchemy.exc import SQLAlchemyError

from app.api.deps import get_current_active_superuser
from app.core.config import settings
from app.core.db import engine
from app.models import Message
from app.utils import generate_test_email, send_email

router = APIRouter(prefix="/utils", tags=["utils"])


@router.post(
    "/test-email/",
    dependencies=[Depends(get_current_active_superuser)],
    status_code=201,
)
def test_email(email_to: EmailStr) -> Message:
    """
    Test emails.
    """
    email_data = generate_test_email(email_to=email_to)
    send_email(
        email_to=email_to,
        subject=email_data.subject,
        html_content=email_data.html_content,
    )
    return Message(message="Test email sent")


@router.get("/health-check/")
async def health_check(response: Response) -> bool:
    if settings.ALBATROSS_NODE_ID:
        response.headers["X-Albatross-Node"] = sha256(settings.ALBATROSS_NODE_ID.encode()).hexdigest()[:24]
        response.headers["Cache-Control"] = "no-store"
    if settings.ALBATROSS_RELEASE:
        response.headers["X-Albatross-Release"] = settings.ALBATROSS_RELEASE
        response.headers["Cache-Control"] = "no-store"
    return True


@router.get("/db-readiness/")
def database_readiness(response: Response) -> bool:
    response.headers["Cache-Control"] = "no-store"
    if settings.ALBATROSS_NODE_ID:
        response.headers["X-Albatross-Node"] = sha256(settings.ALBATROSS_NODE_ID.encode()).hexdigest()[:24]

    ready = False
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SET LOCAL statement_timeout = '1500ms'")
            address, writable, _ = connection.exec_driver_sql(
                "SELECT host(inet_server_addr()), "
                "NOT (pg_is_in_recovery() OR current_setting('transaction_read_only')::boolean), "
                "EXISTS (SELECT 1 FROM public.item)"
            ).one()
        ready = writable
    except SQLAlchemyError:
        address = None

    if not ready:
        response.status_code = 503
        response.headers["X-Albatross-Database"] = "unavailable"
        return False
    response.headers["X-Albatross-Database"] = sha256(address.encode()).hexdigest()[:24] if address else "unidentified"
    return True
