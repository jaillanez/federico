"""Outgoing-mail (SMTP) configuration.

Federico loads it from the panel (site_settings key "mail"); until he does, the environment
variables (SMTP_*, MAIL_FROM, MAIL_LEADS_TO) apply. The password is stored encrypted with a key
derived from SECRET_KEY, so a database dump alone does not reveal it. Rotating SECRET_KEY makes the
stored password unreadable: it then has to be entered again in the panel.
"""

import base64
import hashlib
import logging
from dataclasses import dataclass
from email.utils import formataddr, parseaddr
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import SiteSetting

log = logging.getLogger(__name__)

SETTING_KEY = "mail"
Security = Literal["starttls", "ssl", "ninguna"]


@dataclass(frozen=True)
class MailConfig:
    host: str
    port: int
    seguridad: Security
    usuario: str | None
    password: str | None
    remitente_nombre: str
    remitente_email: str
    avisos_a: str
    origen: Literal["panel", "entorno"]

    @property
    def from_header(self) -> str:
        return formataddr((self.remitente_nombre, self.remitente_email))


def _fernet() -> Fernet:
    secret = get_settings().secret_key.get_secret_value().encode()
    key = hashlib.sha256(b"sei-mail-config:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_password(password: str) -> str:
    return _fernet().encrypt(password.encode()).decode()


def decrypt_password(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        log.warning("stored SMTP password cannot be decrypted (SECRET_KEY changed?)")
        return None


def from_env() -> MailConfig:
    s = get_settings()
    name, email = parseaddr(s.mail_from)
    return MailConfig(
        host=s.smtp_host,
        port=s.smtp_port,
        seguridad="starttls" if s.smtp_starttls else "ninguna",
        usuario=s.smtp_user,
        password=s.smtp_password.get_secret_value() if s.smtp_password else None,
        remitente_nombre=name or "S.E.I. Servicio Eléctrico Integral",
        remitente_email=email or s.mail_from,
        avisos_a=s.mail_leads_to,
        origen="entorno",
    )


def from_stored(valor: dict[str, object]) -> MailConfig:
    return MailConfig(
        host=str(valor["host"]),
        port=int(str(valor["port"])),
        seguridad=valor.get("seguridad", "starttls"),  # type: ignore[arg-type]
        usuario=(str(valor["usuario"]) if valor.get("usuario") else None),
        password=decrypt_password(valor.get("password_enc")),  # type: ignore[arg-type]
        remitente_nombre=str(valor["remitente_nombre"]),
        remitente_email=str(valor["remitente_email"]),
        avisos_a=str(valor["avisos_a"]),
        origen="panel",
    )


async def stored_value(session: AsyncSession) -> dict[str, object] | None:
    row = await session.scalar(select(SiteSetting).where(SiteSetting.clave == SETTING_KEY))
    return row.valor if row and isinstance(row.valor, dict) else None


async def load(session: AsyncSession | None = None) -> MailConfig:
    """Panel configuration if there is one, otherwise the environment."""
    if session is None:
        from app.db import SessionLocal

        async with SessionLocal() as own:
            return await load(own)
    try:
        valor = await stored_value(session)
    except Exception:
        log.exception("could not read the mail configuration; using the environment")
        return from_env()
    return from_stored(valor) if valor else from_env()
