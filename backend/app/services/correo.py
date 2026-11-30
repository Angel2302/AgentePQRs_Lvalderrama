# ==============================================================================
# Envío de correo (SMTP) - Agente PQR
# Descripción: las credenciales NUNCA van en el dashboard: se leen del .env.
#   SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, SMTP_SEGURIDAD (starttls | ssl | ninguna)
# El remitente visible es el configurado en el dashboard (o SMTP_USER si no hay).
# ==============================================================================

import os
import ssl
import asyncio
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import List, Optional, Tuple

from app.services import horario

logger = logging.getLogger(__name__)


def smtp_configurado() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip() and os.getenv("SMTP_USER", "").strip() and os.getenv("SMTP_PASSWORD", ""))


def remitente() -> str:
    return horario.obtener_atencion().get("correo_remitente") or os.getenv("SMTP_USER", "").strip()


def _enviar_bloqueante(msg: EmailMessage) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    puerto = int(os.getenv("SMTP_PORT", "587"))
    seg = os.getenv("SMTP_SEGURIDAD", "starttls").strip().lower()
    timeout = float(os.getenv("SMTP_TIMEOUT", "20"))
    if seg == "ssl":
        servidor = smtplib.SMTP_SSL(host, puerto, timeout=timeout, context=ssl.create_default_context())
    else:
        servidor = smtplib.SMTP(host, puerto, timeout=timeout)
    try:
        servidor.ehlo()
        if seg == "starttls":
            servidor.starttls(context=ssl.create_default_context())
            servidor.ehlo()
        servidor.login(os.getenv("SMTP_USER", "").strip(), os.getenv("SMTP_PASSWORD", ""))
        servidor.send_message(msg)
    finally:
        try:
            servidor.quit()
        except Exception:
            pass


async def enviar_correo(destinatarios: List[str], asunto: str, cuerpo: str,
                        responder_a: Optional[str] = None) -> Tuple[bool, Optional[str]]:
    """Devuelve (True, None) si salió, o (False, motivo legible). Nunca lanza excepción."""
    destinatarios = [d.strip() for d in destinatarios if d and d.strip()]
    if not destinatarios:
        return False, "No hay destinatarios configurados."
    if not smtp_configurado():
        return False, "El servidor de correo no está configurado (faltan SMTP_HOST, SMTP_USER o SMTP_PASSWORD en el .env)."
    de = remitente()
    if not de:
        return False, "No hay correo remitente configurado."
    msg = EmailMessage()
    msg["From"] = formataddr(("Universidad de Cundinamarca - PQRS", de))
    msg["To"] = ", ".join(destinatarios)
    msg["Subject"] = asunto
    msg["Message-ID"] = make_msgid()
    if responder_a:
        msg["Reply-To"] = responder_a
    msg.set_content(cuerpo)
    try:
        await asyncio.to_thread(_enviar_bloqueante, msg)
        return True, None
    except smtplib.SMTPAuthenticationError:
        return False, "El servidor rechazó el usuario o la contraseña del correo (revisa SMTP_USER y SMTP_PASSWORD)."
    except (smtplib.SMTPException, OSError) as e:
        logger.error(f"[CORREO] Fallo de envío: {e}")
        return False, f"No se pudo enviar el correo: {e}"
