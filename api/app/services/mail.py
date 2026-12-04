"""Outgoing email. Never attaches lead files: notifications only link to the admin panel."""

import logging
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

import anyio

from app.config import get_settings
from app.services import mail_config
from app.services.mail_config import MailConfig

log = logging.getLogger(__name__)

SMTP_TIMEOUT = 20


@dataclass
class Mail:
    to: str
    subject: str
    text: str
    reply_to: str | None = None


# Used by MAIL_BACKEND=memory (tests).
outbox: list[Mail] = []


class MailError(Exception):
    """A delivery failure explained in Spanish, safe to show in the panel."""


def _send_smtp(mail: Mail, cfg: MailConfig) -> None:
    msg = EmailMessage()
    msg["From"] = cfg.from_header
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    if mail.reply_to:
        msg["Reply-To"] = mail.reply_to
    msg.set_content(mail.text)
    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if cfg.seguridad == "ssl":
        smtp = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=SMTP_TIMEOUT, context=context)
    else:
        smtp = smtplib.SMTP(cfg.host, cfg.port, timeout=SMTP_TIMEOUT)
    with smtp:
        if cfg.seguridad == "starttls":
            smtp.starttls(context=context)
        if cfg.usuario and cfg.password:
            smtp.login(cfg.usuario, cfg.password)
        smtp.send_message(msg)


def explain(exc: BaseException, cfg: MailConfig) -> str:
    """Human explanation of an SMTP failure. Never includes the password."""
    where = f"{cfg.host}:{cfg.port}"
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (
            "El servidor de correo rechazó el usuario o la contraseña. Si usás Gmail, tiene que "
            "ser una contraseña de aplicación (no la contraseña normal de la cuenta)."
        )
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return "El servidor no acepta ese tipo de seguridad. Probá con otra opción de seguridad."
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return (
            "El servidor no acepta ese email de remitente. En Gmail, el remitente tiene que ser la "
            "misma cuenta con la que se ingresa."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "El servidor rechazó la dirección de destino."
    if isinstance(exc, socket.gaierror):
        return f"No se encontró el servidor {cfg.host}. Revisá que esté bien escrito."
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return f"El servidor {where} no respondió a tiempo. Revisá el puerto."
    if isinstance(exc, ssl.SSLError):
        return (
            f"Falló la conexión segura con {where}. Revisá que la seguridad coincida con el puerto "
            "(587 con STARTTLS, 465 con SSL)."
        )
    if isinstance(exc, ConnectionRefusedError):
        return f"El servidor {where} rechazó la conexión. Revisá el puerto."
    if isinstance(exc, smtplib.SMTPResponseException):
        raw = exc.smtp_error
        detail = (raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw))[:200]
        return f"El servidor de correo respondió con un error ({exc.smtp_code}): {detail}"
    if isinstance(exc, (smtplib.SMTPException, OSError)):
        return f"No se pudo enviar por {where}: {type(exc).__name__}."
    return "No se pudo enviar el correo."


async def send(mail: Mail, cfg: MailConfig | None = None) -> None:
    """Send one email. Raises MailError (with a Spanish explanation) when delivery fails."""
    backend = get_settings().mail_backend
    if backend == "memory":
        outbox.append(mail)
        return
    if backend == "console":
        log.info("mail (console backend) subject=%r", mail.subject)
        return
    cfg = cfg or await mail_config.load()
    try:
        await anyio.to_thread.run_sync(_send_smtp, mail, cfg)
    except Exception as exc:
        raise MailError(explain(exc, cfg)) from exc
