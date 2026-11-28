# ==============================================================================
# Módulo de Auditoría - Agente PQR
# ------------------------------------------------------------------------------
# Expone, para la pantalla "Auditoría" del dashboard:
#   GET /auditoria/conversaciones          -> una fila por sesión de chat
#   GET /auditoria/respuestas-ia           -> una fila por pregunta respondida por el agente
#   GET /auditoria/respuestas-ia/csv       -> la misma matriz en CSV (para Excel)
#
# "Respuestas del agente" = pares pregunta del usuario -> respuesta del bot (RAG/LLM).
# Las intervenciones del asesor humano NO se incluyen.
#
# Se monta con:  app.include_router(auditoria.router, prefix="/api/v1/admin")
# ==============================================================================

import csv
import io
import re
import logging
from datetime import datetime, timedelta, timezone
from itertools import groupby
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select, func, case, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.models import Sesion, Mensaje

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auditoria", tags=["Auditoría"])

# Colombia no tiene horario de verano: UTC-5 fijo (evita depender de la base de zonas horarias).
ZONA_CO = timezone(timedelta(hours=-5))

PREFIJO_BLOQUEO = "[BLOQUEADO POR BAJA CONFIANZA"
FRASE_SIN_INFO = "no poseo información institucional verificada"
_RE_PREFIJO_BLOQUEO = re.compile(r"^\[BLOQUEADO POR BAJA CONFIANZA:[^\]]*\]\s*")

ETIQUETAS_ESTADO = {
    "atencion_bot": "Atención bot",
    "en_cola": "En cola",
    "atencion_humana": "Atención humana",
    "cerrada": "Cerrada",
    "ticket_asincrono": "Ticket asíncrono",
}


# ------------------------------------------------------------------------------
# Utilidades
# ------------------------------------------------------------------------------
def _local(dt: Optional[datetime]) -> Optional[datetime]:
    """Convierte a hora de Colombia. Un datetime sin zona se asume UTC (como se guarda)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZONA_CO)


def _fmt(dt: Optional[datetime]) -> str:
    d = _local(dt)
    return d.strftime("%Y-%m-%d %H:%M:%S") if d else ""


def _validar_fecha(valor: Optional[str], nombre: str) -> Optional[str]:
    if not valor:
        return None
    try:
        datetime.strptime(valor, "%Y-%m-%d")
        return valor
    except ValueError:
        raise HTTPException(status_code=400, detail=f"'{nombre}' debe tener formato AAAA-MM-DD.")


def _en_rango(fecha_texto: str, desde: Optional[str], hasta: Optional[str]) -> bool:
    dia = fecha_texto[:10]
    if desde and dia < desde:
        return False
    if hasta and dia > hasta:
        return False
    return True


def _num(valor) -> Optional[float]:
    return float(valor) if valor is not None else None


def _es_salida_ia(m: Mensaje) -> bool:
    """Mensaje producido por el agente: respuesta del bot o respuesta descartada por el umbral."""
    if m.emisor == "bot":
        return True
    return m.emisor == "sistema" and (m.contenido or "").startswith(PREFIJO_BLOQUEO)


def _clasificar(m: Mensaje) -> str:
    """Decisión del agente. Usa el valor guardado; si es un registro antiguo, lo deduce del texto."""
    guardada = getattr(m, "decision", None)
    if guardada:
        return guardada
    contenido = m.contenido or ""
    if m.emisor == "sistema" and contenido.startswith(PREFIJO_BLOQUEO):
        return "bloqueada_umbral"
    if FRASE_SIN_INFO in contenido:
        return "sin_informacion"
    return "respondida"


# ------------------------------------------------------------------------------
# Construcción de la matriz pregunta -> respuesta
# ------------------------------------------------------------------------------
async def _construir_interacciones(db: AsyncSession, desde: Optional[str], hasta: Optional[str]) -> List[Dict[str, Any]]:
    stmt = (
        select(Mensaje, Sesion)
        .join(Sesion, Sesion.id == Mensaje.sesion_id)
        .where(Mensaje.emisor.in_(["usuario", "bot", "sistema"]))
        .order_by(Mensaje.sesion_id, Mensaje.creado_en)
    )
    filas = (await db.execute(stmt)).all()

    salida: List[Dict[str, Any]] = []
    for _, grupo in groupby(filas, key=lambda f: f[0].sesion_id):
        pendiente: Optional[Mensaje] = None
        turno = 0
        for msg, ses in grupo:
            if msg.emisor == "usuario":
                texto = (msg.contenido or "").strip()
                if texto.startswith("/"):          # botones internos (/escalar_humano, /continuar)
                    continue
                pendiente = msg
                continue
            if not _es_salida_ia(msg) or pendiente is None:
                continue

            turno += 1
            decision = _clasificar(msg)
            sim = _num(msg.similitud_rag)
            umbral = _num(getattr(msg, "umbral_aplicado", None))
            confianza = round(sim * 100, 1) if sim is not None else None
            margen = round(confianza - umbral, 1) if (confianza is not None and umbral is not None) else None

            respuesta = _RE_PREFIJO_BLOQUEO.sub("", msg.contenido or "")
            fecha = _fmt(pendiente.creado_en)
            if not _en_rango(fecha, desde, hasta):
                pendiente = None
                continue

            segundos = None
            if pendiente.creado_en and msg.creado_en:
                segundos = round((_local(msg.creado_en) - _local(pendiente.creado_en)).total_seconds(), 1)

            salida.append({
                "fecha": fecha,
                "id_conversacion": str(ses.id),
                "turno": turno,
                "usuario": ses.nombre_usuario or "Anónimo",
                "perfil": ses.tipo_usuario or "",
                "sede": ses.sede or "",
                "pregunta": (pendiente.contenido or "").strip(),
                "respuesta": respuesta.strip(),
                "decision": decision,
                "similitud": sim,
                "confianza_pct": confianza,
                "umbral_pct": umbral,
                "margen_pct": margen,
                "segundos_respuesta": segundos,
                "fuente": msg.url_fuente or "",
                "estado_sesion": ses.estado,
            })
            pendiente = None

    salida.sort(key=lambda r: r["fecha"], reverse=True)
    return salida


# ------------------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------------------
@router.get("/respuestas-ia")
async def listar_respuestas_ia(desde: Optional[str] = None, hasta: Optional[str] = None,
                               db: AsyncSession = Depends(get_db)):
    desde, hasta = _validar_fecha(desde, "desde"), _validar_fecha(hasta, "hasta")
    return await _construir_interacciones(db, desde, hasta)


COLUMNAS_CSV = [
    ("fecha", "fecha_hora"),
    ("id_conversacion", "id_conversacion"),
    ("turno", "turno"),
    ("usuario", "usuario"),
    ("perfil", "perfil"),
    ("sede", "sede"),
    ("pregunta", "pregunta"),
    ("respuesta", "respuesta"),
    ("decision", "decision"),
    ("similitud", "similitud_0_1"),
    ("confianza_pct", "confianza_pct"),
    ("umbral_pct", "umbral_pct"),
    ("margen_pct", "margen_pct"),
    ("segundos_respuesta", "segundos_respuesta"),
    ("fuente", "fuente"),
    ("estado_sesion", "estado_final_sesion"),
]


def _celda_csv(valor) -> str:
    """Texto seguro para Excel: coma decimal (configuración regional de Colombia) y
    protección contra inyección de fórmulas (lo que escribe el usuario no debe ejecutarse)."""
    if valor is None:
        return ""
    if isinstance(valor, float):
        return str(valor).replace(".", ",")
    texto = str(valor)
    if texto[:1] in ("=", "+", "-", "@", "\t", "\r"):
        texto = "'" + texto
    return texto


@router.get("/respuestas-ia/csv")
async def descargar_respuestas_ia_csv(desde: Optional[str] = None, hasta: Optional[str] = None,
                                      db: AsyncSession = Depends(get_db)):
    desde, hasta = _validar_fecha(desde, "desde"), _validar_fecha(hasta, "hasta")
    filas = await _construir_interacciones(db, desde, hasta)

    buffer = io.StringIO()
    escritor = csv.writer(buffer, delimiter=",", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    escritor.writerow([cabecera for _, cabecera in COLUMNAS_CSV])
    for fila in filas:
        escritor.writerow([_celda_csv(fila[clave]) for clave, _ in COLUMNAS_CSV])

    # BOM UTF-8: Excel abre bien las tildes. Separador ';': Excel en español separa las columnas.
    contenido = "﻿" + buffer.getvalue()
    nombre = f"auditoria_respuestas_agente_{datetime.now(ZONA_CO).strftime('%Y-%m-%d_%H%M')}.csv"
    return Response(
        content=contenido.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.get("/conversaciones")
async def listar_conversaciones(desde: Optional[str] = None, hasta: Optional[str] = None,
                                db: AsyncSession = Depends(get_db)):
    desde, hasta = _validar_fecha(desde, "desde"), _validar_fecha(hasta, "hasta")

    es_pregunta = and_(Mensaje.emisor == "usuario", ~Mensaje.contenido.like("/%"))
    es_ia = or_(Mensaje.emisor == "bot",
                and_(Mensaje.emisor == "sistema", Mensaje.contenido.like(PREFIJO_BLOQUEO + "%")))
    es_sin_respuesta = or_(
        and_(Mensaje.emisor == "sistema", Mensaje.contenido.like(PREFIJO_BLOQUEO + "%")),
        and_(Mensaje.emisor == "bot", Mensaje.contenido.like("%" + FRASE_SIN_INFO + "%")),
    )

    agregados_stmt = select(
        Mensaje.sesion_id,
        func.sum(case((es_pregunta, 1), else_=0)).label("preguntas"),
        func.sum(case((es_ia, 1), else_=0)).label("respuestas_ia"),
        func.sum(case((es_sin_respuesta, 1), else_=0)).label("sin_respuesta"),
        func.sum(case((Mensaje.emisor == "asesor", 1), else_=0)).label("msgs_asesor"),
        func.max(Mensaje.creado_en).label("ultimo_mensaje"),
    ).group_by(Mensaje.sesion_id)
    agregados = {r.sesion_id: r for r in (await db.execute(agregados_stmt)).all()}

    sesiones = (await db.execute(select(Sesion).order_by(Sesion.creado_en.desc()))).scalars().all()

    salida = []
    for s in sesiones:
        creado = _fmt(s.creado_en)
        if not _en_rango(creado, desde, hasta):
            continue
        ag = agregados.get(s.id)
        fin = max([d for d in [_local(s.actualizado_en), _local(ag.ultimo_mensaje) if ag else None] if d],
                  default=_local(s.creado_en))
        minutos = max(1, round((fin - _local(s.creado_en)).total_seconds() / 60))
        salida.append({
            "id": str(s.id),
            "nombre": s.nombre_usuario or "Anónimo",
            "documento": s.documento_identidad or "",
            "correo": s.correo or "",
            "celular": s.celular or "",
            "sede": s.sede or "",
            "perfil": s.tipo_usuario or "",
            "estado": s.estado,
            "estado_etiqueta": ETIQUETAS_ESTADO.get(s.estado, s.estado),
            "creado": creado,
            "actualizado": fin.strftime("%Y-%m-%d %H:%M:%S"),
            "duracion_min": minutos,
            "preguntas": int(ag.preguntas or 0) if ag else 0,
            "respuestas_ia": int(ag.respuestas_ia or 0) if ag else 0,
            "sin_respuesta": int(ag.sin_respuesta or 0) if ag else 0,
            "con_asesor": bool((ag and (ag.msgs_asesor or 0) > 0) or s.estado in ("en_cola", "atencion_humana")),
        })
    return salida