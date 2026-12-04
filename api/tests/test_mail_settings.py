"""Outgoing-mail settings loaded from the panel: storage, secrecy, test email and SMTP errors."""

import smtplib
import socket
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import SiteSetting
from app.services import mail, mail_config

PASSWORD = "abcd efgh ijkl mnop"
GMAIL: dict[str, object] = {
    "host": "smtp.gmail.com",
    "port": 587,
    "seguridad": "starttls",
    "usuario": "federico@example.com",
    "password": PASSWORD,
    "remitente_nombre": "S.E.I. Servicio Eléctrico Integral",
    "remitente_email": "federico@example.com",
    "avisos_a": "federico@example.com",
}


@pytest.fixture(autouse=True)
async def no_mail_setting() -> AsyncIterator[None]:
    async def clear() -> None:
        async with SessionLocal() as s:
            await s.execute(delete(SiteSetting).where(SiteSetting.clave == "mail"))
            await s.commit()

    await clear()
    yield
    await clear()


async def stored() -> dict[str, object]:
    async with SessionLocal() as s:
        row = await s.scalar(select(SiteSetting).where(SiteSetting.clave == "mail"))
        assert row is not None
        return row.valor  # type: ignore[no-any-return]


async def test_defaults_come_from_the_environment(admin_client: AsyncClient) -> None:
    res = await admin_client.get("/api/admin/settings/mail")
    assert res.status_code == 200
    body = res.json()
    assert body["origen"] == "entorno"
    assert body["avisos_a"] == "federico@example.com"
    assert "password" not in body


async def test_save_encrypts_and_never_returns_the_password(admin_client: AsyncClient) -> None:
    res = await admin_client.put("/api/admin/settings/mail", json=GMAIL)
    assert res.status_code == 200
    body = res.json()
    assert body["origen"] == "panel"
    assert body["password_guardada"] is True
    assert "password" not in body and "password_enc" not in body

    raw = await stored()
    assert "password" not in raw
    assert PASSWORD not in str(raw)
    assert mail_config.decrypt_password(raw["password_enc"]) == PASSWORD  # type: ignore[arg-type]

    # Saving again without a password keeps the stored one...
    res = await admin_client.put(
        "/api/admin/settings/mail",
        json={**GMAIL, "password": "", "remitente_nombre": "S.E.I.", "avisos_a": "x@example.com"},
    )
    assert res.json()["password_guardada"] is True
    cfg = await mail_config.load()
    assert (cfg.remitente_nombre, cfg.password) == ("S.E.I.", PASSWORD)

    # ...but not towards another server, account or weaker security.
    for change in ({"host": "smtp.otro.com"}, {"port": 465, "seguridad": "ssl"},
                   {"usuario": "otra@example.com"}, {"seguridad": "ninguna"}):  # fmt: skip
        res = await admin_client.put(
            "/api/admin/settings/mail", json={**GMAIL, "password": None, **change}
        )
        assert res.status_code == 422, change
        assert "password" in res.json()["error"]["fields"]
    res = await admin_client.put(
        "/api/admin/settings/mail",
        json={**GMAIL, "port": 465, "seguridad": "ssl", "password": "nueva"},
    )
    assert res.status_code == 200
    assert (await mail_config.load()).password == "nueva"

    # Without a user there is no password either.
    res = await admin_client.put(
        "/api/admin/settings/mail", json={**GMAIL, "usuario": "", "password": None}
    )
    assert res.json()["password_guardada"] is False


async def test_settings_are_not_public(admin_client: AsyncClient, client: AsyncClient) -> None:
    await admin_client.put("/api/admin/settings/mail", json=GMAIL)
    public = (await client.get("/api/settings/public")).json()["values"]
    assert "mail" not in public


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("port", 0),
        ("port", 8080),
        ("seguridad", "tls"),
        ("avisos_a", "no-es-un-email"),
        ("host", "smtp gmail"),
    ],
)
async def test_validation(admin_client: AsyncClient, field: str, value: object) -> None:
    res = await admin_client.put("/api/admin/settings/mail", json={**GMAIL, field: value})
    assert res.status_code == 422


async def test_test_email_goes_to_the_notification_address(
    admin_client: AsyncClient, outbox: list[mail.Mail]
) -> None:
    await admin_client.put(
        "/api/admin/settings/mail", json={**GMAIL, "avisos_a": "avisos@example.com"}
    )
    res = await admin_client.post("/api/admin/settings/mail/test", json={})
    assert res.status_code == 200
    assert res.json() == {"enviado_a": "avisos@example.com"}
    assert [m.to for m in outbox] == ["avisos@example.com"]

    res = await admin_client.post(
        "/api/admin/settings/mail/test", json={"para": "otro@example.com"}
    )
    assert outbox[-1].to == "otro@example.com"


async def test_lead_notifications_use_the_panel_address(
    admin_client: AsyncClient, outbox: list[mail.Mail]
) -> None:
    from app.models import Lead
    from app.services.lead_mail import send_lead_emails

    await admin_client.put(
        "/api/admin/settings/mail", json={**GMAIL, "avisos_a": "avisos@example.com"}
    )
    lead = Lead(contacto_nombre="Ana Pérez", email="ana@example.com", origen="contacto")
    await send_lead_emails(lead, 0)
    assert [m.to for m in outbox] == ["avisos@example.com", "ana@example.com"]


async def test_smtp_failure_is_explained(
    admin_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: mail.Mail, __: mail_config.MailConfig) -> None:
        raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    monkeypatch.setenv("MAIL_BACKEND", "smtp")
    monkeypatch.setattr(mail, "_send_smtp", refuse)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        await admin_client.put("/api/admin/settings/mail", json=GMAIL)
        res = await admin_client.post("/api/admin/settings/mail/test", json={})
    finally:
        get_settings.cache_clear()
    assert res.status_code == 502
    error = res.json()["error"]
    assert error["code"] == "smtp_error"
    assert "contraseña de aplicación" in error["message"]
    assert PASSWORD not in res.text


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (socket.gaierror(), "No se encontró el servidor"),
        (ConnectionRefusedError(), "rechazó la conexión"),
        (TimeoutError(), "no respondió a tiempo"),
        (smtplib.SMTPSenderRefused(553, b"no", "x@y"), "remitente"),
        (smtplib.SMTPDataError(550, b"rechazado"), "(550): rechazado"),
    ],
)
def test_explain(exc: BaseException, text: str) -> None:
    cfg = mail_config.from_stored({**GMAIL, "password_enc": None})
    assert text in mail.explain(exc, cfg)


def test_undecryptable_password_is_ignored() -> None:
    assert mail_config.decrypt_password("no-es-un-token") is None
