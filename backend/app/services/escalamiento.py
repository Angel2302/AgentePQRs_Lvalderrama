# ==============================================================================
# Escalamiento a asesor - Agente PQR
# Descripción: decide si la solicitud va a la cola en vivo (hay atención) o se convierte
# en una consulta por correo (fuera de horario), y registra los hitos para estadísticas.
# ==============================================================================

import os
import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.models.models import Sesion, Mensaje, TicketPendiente
from app.services import horario, correo
from app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)

MENSAJE_COLA = "Te he puesto en la cola de atención. Un asesor humano se conectará contigo en breve."
ESTADOS_YA_ESCALADOS = ("en_cola", "atencion_humana", "ticket_asincrono", "cerrada")


def _resumen(mensajes) -> str:
    consultas = [m.contenido.strip() for m in mensajes if m.emisor == "usuario" and not m.contenido.startswith("/")]
    if not consultas:
        return "El usuario pidió hablar con un asesor sin escribir una consulta previa."
    return "Consultas del usuario:\n" + "\n".join(f"- {c[:500]}" for c in consultas[-5:])


async def escalar(db: AsyncSession, sesion_id: UUID) -> dict:
    """Devuelve {"fuera_horario": bool, "mensaje": str}. Es idempotente: pedirlo dos veces no duplica nada."""
    sesion = (await db.execute(select(Sesion).where(Sesion.id == sesion_id))).scalars().first()
    if not sesion:
        return {"fuera_horario": False, "mensaje": MENSAJE_COLA}

    cfg = horario.obtener_atencion()
    if sesion.estado in ESTADOS_YA_ESCALADOS:
        return {"fuera_horario": sesion.estado == "ticket_asincrono",
                "mensaje": cfg["mensaje_fuera"] if sesion.estado == "ticket_asincrono" else MENSAJE_COLA}

    ahora = datetime.now(timezone.utc)
    if horario.en_horario():
        sesion.estado = "en_cola"
        sesion.escalada_en = ahora
        sesion.fuera_horario = False
        db.add(Mensaje(sesion_id=sesion.id, emisor="sistema", contenido="[ALERTA] Sesión escalada a atención humana."))
        await db.commit()
        return {"fuera_horario": False, "mensaje": MENSAJE_COLA}

    # ---- Fuera de horario: se guarda como consulta por correo ----
    mensajes = (await db.execute(
        select(Mensaje).where(Mensaje.sesion_id == sesion.id).order_by(Mensaje.creado_en.asc())
    )).scalars().all()
    sesion.estado = "ticket_asincrono"
    sesion.escalada_en = ahora
    sesion.fuera_horario = True
    existente = (await db.execute(select(TicketPendiente).where(TicketPendiente.sesion_id == sesion.id))).scalars().first()
    if not existente:
        db.add(TicketPendiente(
            sesion_id=sesion.id,
            correo_contacto=(sesion.correo or "")[:100],
            documento_identidad=sesion.documento_identidad,
            resumen_problema=_resumen(mensajes),
            estado="abierto",
        ))
    db.add(Mensaje(sesion_id=sesion.id, emisor="sistema",
                   contenido="[ALERTA] Consulta recibida fuera de horario. Queda pendiente de respuesta por correo."))
    await db.commit()

    # El aviso por correo no debe demorar ni romper la respuesta al usuario
    asyncio.create_task(_avisar(sesion.id))
    return {"fuera_horario": True, "mensaje": cfg["mensaje_fuera"]}


async def _avisar(sesion_id: UUID) -> None:
    try:
        async with AsyncSessionLocal() as db:
            sesion = (await db.execute(select(Sesion).where(Sesion.id == sesion_id))).scalars().first()
            ticket = (await db.execute(select(TicketPendiente).where(TicketPendiente.sesion_id == sesion_id))).scalars().first()
            if not sesion or not ticket:
                return
            cfg = horario.obtener_atencion()
            destinos = cfg["correos_aviso"]
            if not destinos:
                ticket.error_envio = "No hay correos de aviso configurados."
                await db.commit()
                return
            consola = os.getenv("CONSOLA_URL", "").rstrip("/")
            cuerpo = (
                "Llegó una consulta fuera del horario de atención.\n\n"
                f"Nombre: {sesion.nombre_usuario or 'Anónimo'}\n"
                f"Perfil: {sesion.tipo_usuario or 'N/D'}   Sede: {sesion.sede or 'N/D'}\n"
                f"Correo: {sesion.correo or 'N/D'}   Celular: {sesion.celular or 'N/D'}\n\n"
                f"{ticket.resumen_problema}\n\n"
                "Respóndela desde la consola, en Centro de Atención > Fuera de horario"
                + (f":\n{consola}/admin/bandeja" if consola else ".")
            )
            ok, error = await correo.enviar_correo(
                destinos, f"Nueva consulta fuera de horario - {sesion.nombre_usuario or 'Anónimo'}", cuerpo)
            ticket.aviso_enviado = ok
            ticket.error_envio = None if ok else error
            await db.commit()
            if not ok:
                logger.warning(f"[ESCALAMIENTO] Aviso por correo no enviado: {error}")
    except Exception as e:
        logger.error(f"[ESCALAMIENTO] Error enviando aviso: {e}")
