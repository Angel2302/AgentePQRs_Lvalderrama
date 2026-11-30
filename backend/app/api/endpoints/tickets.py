# ==============================================================================
# Consultas fuera de horario (tickets) - Agente PQR
# Rutas bajo /api/v1/admin/tickets (asesor, administrador y superadministrador):
#   GET  ""                 -> lista (?estado=abierto|resuelto|todos)
#   GET  "/conteo"          -> cuántas hay abiertas y hace cuánto espera la más antigua (campana)
#   GET  "/{id}"            -> ficha + conversación
#   POST "/{id}/responder"  -> envía la respuesta por correo y cierra el caso
# ==============================================================================

import re
import unicodedata
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func

from app.db.session import get_db
from app.models.models import Sesion, Mensaje, TicketPendiente
from app.core.seguridad import usuario_actual
from app.services import correo

logger = logging.getLogger(__name__)
router = APIRouter()

TIPOLOGIAS = {"peticion": "Peticion", "queja": "Queja", "reclamo": "Reclamo",
              "sugerencia": "Sugerencia", "felicitacion": "Felicitacion"}
PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower().strip()


def _aware(d):
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _horas_espera(ticket) -> float:
    fin = _aware(ticket.resuelto_en) or datetime.now(timezone.utc)
    return round((fin - _aware(ticket.creado_en)).total_seconds() / 3600, 1)


def _uuid(valor: str) -> UUID:
    try:
        return UUID(valor)
    except ValueError:
        raise HTTPException(status_code=404, detail="La consulta no existe.")


def _resumen_item(t: TicketPendiente, s: Sesion) -> dict:
    return {
        "id": str(t.id),
        "sesion_id": str(t.sesion_id),
        "estado": t.estado,
        "nombre": s.nombre_usuario or "Anónimo",
        "perfil": s.tipo_usuario or "N/D",
        "sede": s.sede or "N/D",
        "correo": s.correo or t.correo_contacto,
        "documento": s.documento_identidad or "N/D",
        "celular": s.celular or "N/D",
        "resumen": t.resumen_problema,
        "creado_en": _aware(t.creado_en).isoformat(),
        "resuelto_en": _aware(t.resuelto_en).isoformat() if t.resuelto_en else None,
        "horas_espera": _horas_espera(t),
        "respondido_por": t.respondido_por,
        "aviso_enviado": bool(t.aviso_enviado),
    }


@router.get("/conteo")
async def conteo(db: AsyncSession = Depends(get_db)):
    filas = (await db.execute(select(TicketPendiente).where(TicketPendiente.estado != "resuelto"))).scalars().all()
    mas_antiguo = max((_horas_espera(t) for t in filas), default=0)
    return {"abiertos": len(filas), "horas_mas_antiguo": mas_antiguo}


@router.get("")
async def listar(estado: str = "abierto", db: AsyncSession = Depends(get_db)):
    q = select(TicketPendiente, Sesion).join(Sesion, Sesion.id == TicketPendiente.sesion_id)
    if estado == "abierto":
        q = q.where(TicketPendiente.estado != "resuelto")
    elif estado == "resuelto":
        q = q.where(TicketPendiente.estado == "resuelto")
    elif estado != "todos":
        raise HTTPException(status_code=400, detail="Estado no válido.")
    filas = (await db.execute(q.order_by(TicketPendiente.creado_en.asc()))).all()
    return [_resumen_item(t, s) for t, s in filas]


async def _cargar(db: AsyncSession, ticket_id: str):
    fila = (await db.execute(
        select(TicketPendiente, Sesion).join(Sesion, Sesion.id == TicketPendiente.sesion_id)
        .where(TicketPendiente.id == _uuid(ticket_id))
    )).first()
    if not fila:
        raise HTTPException(status_code=404, detail="La consulta no existe.")
    return fila


@router.get("/{ticket_id}")
async def detalle(ticket_id: str, db: AsyncSession = Depends(get_db)):
    t, s = await _cargar(db, ticket_id)
    mensajes = (await db.execute(
        select(Mensaje).where(Mensaje.sesion_id == s.id).order_by(Mensaje.creado_en.asc())
    )).scalars().all()
    item = _resumen_item(t, s)
    item["conversacion"] = [{"emisor": m.emisor, "contenido": m.contenido} for m in mensajes
                            if m.emisor in ("usuario", "bot", "asesor")]
    item["respuesta"] = t.respuesta
    item["asunto"] = t.asunto
    item["correo_enviado_a"] = t.correo_enviado_a
    item["tipologia"] = s.tipologia
    item["remitente"] = correo.remitente()
    return item


class RespuestaIn(BaseModel):
    respuesta: str
    asunto: str = "Respuesta a tu consulta - Universidad de Cundinamarca"
    tipologia: str
    para: Optional[str] = None


@router.post("/{ticket_id}/responder")
async def responder(ticket_id: str, datos: RespuestaIn, db: AsyncSession = Depends(get_db), usuario=Depends(usuario_actual)):
    t, s = await _cargar(db, ticket_id)
    if t.estado == "resuelto":
        raise HTTPException(status_code=400, detail="Esta consulta ya fue respondida.")
    texto = datos.respuesta.strip()
    if len(texto) < 10:
        raise HTTPException(status_code=400, detail="Escribe una respuesta de al menos 10 caracteres.")
    tip = TIPOLOGIAS.get(_sin_tildes(datos.tipologia))
    if not tip:
        raise HTTPException(status_code=400, detail="Elige una clasificación válida.")
    para = (datos.para or s.correo or t.correo_contacto or "").strip()
    if not PATRON_CORREO.match(para):
        raise HTTPException(status_code=400, detail="El correo del destinatario no es válido.")
    asunto = (datos.asunto or "").strip()[:200] or "Respuesta a tu consulta - Universidad de Cundinamarca"

    cuerpo = (f"Hola {s.nombre_usuario or ''},\n\n{texto}\n\n"
              f"Atentamente,\n{usuario.nombre}\nUniversidad de Cundinamarca - Atención PQRS\n\n"
              "Este mensaje responde a la consulta que registraste en nuestro asistente virtual.")
    ok, error = await correo.enviar_correo([para], asunto, cuerpo, responder_a=correo.remitente() or None)
    if not ok:
        t.error_envio = error
        await db.commit()
        # El caso sigue abierto para poder reintentar
        raise HTTPException(status_code=502, detail=error)

    ahora = datetime.now(timezone.utc)
    t.estado = "resuelto"
    t.resuelto_en = ahora
    t.respuesta = texto
    t.asunto = asunto
    t.respondido_por = usuario.nombre
    t.correo_enviado_a = para
    t.error_envio = None
    s.estado = "cerrada"
    s.cerrada_en = ahora
    s.tipologia = tip
    s.atendido_por = usuario.nombre
    db.add(Mensaje(sesion_id=s.id, emisor="asesor", contenido=f"[RESPUESTA POR CORREO a {para}] {texto}"))
    db.add(Mensaje(sesion_id=s.id, emisor="sistema",
                   contenido=f"[RESOLUCIÓN] Caso cerrado por asesor. || TIPOLOGIA: {tip.lower()} || Notas adicionales: respuesta enviada por correo"))
    await db.commit()
    return {"estado": "exito", "mensaje": f"Respuesta enviada a {para} y caso cerrado."}
