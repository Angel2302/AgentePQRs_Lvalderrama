# ==============================================================================
# Estadísticas directivas - Agente PQR
# Rutas (administrador o superadministrador):
#   GET /api/v1/admin/estadisticas?desde=AAAA-MM-DD&hasta=AAAA-MM-DD   (por defecto, últimos 7 días)
#   GET /api/v1/admin/estadisticas/exportar?desde=...&hasta=...        (CSV para Excel)
# Los días se cuentan en hora de Colombia (UTC-5).
# ==============================================================================

import csv
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.db.session import get_db
from app.models.models import Sesion, Mensaje, TicketPendiente
from app.services import estadisticas_calculo as E
from app.services import horario

router = APIRouter()
LIMITE_SESIONES = 20000


def _periodo(desde: Optional[str], hasta: Optional[str]):
    hoy = horario.ahora().replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        h = datetime.strptime(hasta, "%Y-%m-%d").replace(tzinfo=E.ZONA) if hasta else hoy
        d = datetime.strptime(desde, "%Y-%m-%d").replace(tzinfo=E.ZONA) if desde else h - timedelta(days=6)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha inválido. Use AAAA-MM-DD.")
    if d > h:
        raise HTTPException(status_code=400, detail="La fecha inicial no puede ser posterior a la final.")
    if (h - d).days > 400:
        raise HTTPException(status_code=400, detail="El rango máximo es de 400 días.")
    return d, h


async def _cargar(db: AsyncSession, d: datetime, h: datetime):
    ini = d.astimezone(timezone.utc)
    fin = (h + timedelta(days=1)).astimezone(timezone.utc)
    sesiones = (await db.execute(
        select(Sesion).where(Sesion.creado_en >= ini, Sesion.creado_en < fin).order_by(Sesion.creado_en.asc()).limit(LIMITE_SESIONES)
    )).scalars().all()
    if not sesiones:
        return [], [], []
    ids = [s.id for s in sesiones]
    mensajes, tickets = [], []
    for i in range(0, len(ids), 500):   # por lotes: evita listas IN demasiado largas
        lote = ids[i:i + 500]
        mensajes += (await db.execute(select(Mensaje).where(Mensaje.sesion_id.in_(lote)))).scalars().all()
        tickets += (await db.execute(select(TicketPendiente).where(TicketPendiente.sesion_id.in_(lote)))).scalars().all()
    return sesiones, mensajes, tickets


@router.get("/estadisticas")
async def estadisticas(desde: Optional[str] = None, hasta: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    d, h = _periodo(desde, hasta)
    dias = (h - d).days + 1
    sesiones, mensajes, tickets = await _cargar(db, d, h)
    filas = E.construir_filas(sesiones, mensajes, tickets)
    k = E.kpis(filas)

    # Periodo anterior de la misma duración, para comparar
    h0, d0 = d - timedelta(days=1), d - timedelta(days=dias)
    s0, m0, t0 = await _cargar(db, d0, h0)
    kp = E.kpis(E.construir_filas(s0, m0, t0))

    # Calidad del agente
    decs = Counter(m.decision for m in mensajes if getattr(m, "decision", None))
    sin_info = decs.get("sin_informacion", 0) + decs.get("bloqueada_umbral", 0)
    total_resp = sum(decs.values())
    sin_resp = E.temas_sin_respuesta(mensajes)
    temas = Counter(E.categoria_de(m.contenido) for m in mensajes if m.emisor == "usuario" and not m.contenido.startswith("/")
                    and not E.categoria_de(m.contenido) == "Otros temas")
    calidad = {
        "decisiones": [
            {"name": "Respondida con fuentes", "value": decs.get("respondida", 0), "clave": "respondida"},
            {"name": "Sin información en la base", "value": sin_info, "clave": "sin_info"},
            {"name": "Pidió asesor", "value": sum(1 for f in filas if f["escalada"]), "clave": "asesor"},
            {"name": "Cortesía o saludo", "value": decs.get("cortesia", 0), "clave": "cortesia"},
        ],
        "total_respuestas": total_resp,
        "pct_respondidas": E.pct(decs.get("respondida", 0), total_resp),
        "sin_info_total": sin_info,
        "pct_sin_info": E.pct(sin_info, total_resp),
        "sin_respuesta": sin_resp,
        "temas_frecuentes": [{"name": n, "value": v} for n, v in temas.most_common(8)],
        "insistencia": E.insistencia(mensajes),
        "umbral_actual": _umbral(),
    }

    cerradas = [f for f in filas if f["tipologia"]]
    cruce = defaultdict(lambda: {t: 0 for t in E.TIPOS})
    for f in cerradas:
        cruce[f["sede"]][f["tipologia"]] += 1
    publico = {
        "perfil": E.distribucion(filas, "perfil"),
        "sede": E.distribucion(filas, "sede"),
        "tipologia": E.distribucion(cerradas, "tipologia"),
        "tipologia_sede": [{"name": s, **v} for s, v in sorted(cruce.items(), key=lambda x: -sum(x[1].values()))],
        # Cubo de datos: el dashboard lo agrupa y filtra sin volver a consultar al servidor
        "cubo": [{"perfil": p, "sede": se, "tipologia": t, "n": n}
                 for (p, se, t), n in Counter((f["perfil"], f["sede"], f["tipologia"]) for f in filas).items()],
        "perfiles_tipologia": [{"name": p, **{t: sum(1 for f in cerradas if f["perfil"] == p and f["tipologia"] == t) for t in E.TIPOS}}
                               for p in sorted({f["perfil"] for f in cerradas})],
    }

    asesores = defaultdict(list)
    for f in filas:
        if f["asesor"]:
            asesores[f["asesor"]].append(f)
    operacion = {
        "estados": E.distribucion(filas, "estado_final"),
        "asesores": sorted([{
            "nombre": n, "casos": len(v),
            "espera_media_min": E.media([x["espera"] for x in v if x["espera"] is not None]),
            "duracion_media_min": E.media([x["atencion"] for x in v if x["atencion"] is not None]),
        } for n, v in asesores.items()], key=lambda x: -x["casos"]),
    }

    hall = E.hallazgos(k, kp if kp["conversaciones"] else None, calidad, filas, publico)
    informe = {
        "titulo": f"Informe de gestión · {_fecha(d)} al {_fecha(h)}",
        "resumen": (f"Se atendieron {k['conversaciones']} conversaciones. El agente resolvió sin intervención humana el "
                    f"{_n(k['pct_resueltas'])}% ({k['resueltas_agente']}). Un asesor atendió en vivo el {_n(k['pct_asesor'])}% "
                    f"({k['atendidas_asesor']}) y el {_n(k['pct_fuera'])}% ({k['fuera_horario']}) llegó fuera del horario de atención."),
        "hallazgos": [x["texto"] for x in hall],
        "recomendaciones": E.recomendaciones(k, calidad),
    }
    return {
        "periodo": {"desde": d.strftime("%Y-%m-%d"), "hasta": h.strftime("%Y-%m-%d"), "dias": dias,
                    "anterior": {"desde": d0.strftime("%Y-%m-%d"), "hasta": h0.strftime("%Y-%m-%d")}},
        "kpis": k, "anterior": kp, "calidad": calidad, "publico": publico, "operacion": operacion,
        "tendencia": E.tendencia(filas, d, h), "por_hora": E.por_hora(filas),
        "hallazgos": hall, "informe": informe,
    }


def _n(v):
    return f"{v:.1f}".replace(".", ",")


def _fecha(d):
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{d.day} de {meses[d.month - 1]} de {d.year}"


def _umbral():
    try:
        from app.services.routing_engine import obtener_umbral_dinamico
        return obtener_umbral_dinamico()
    except Exception:
        return None


COLUMNAS = ["ID_Caso", "Fecha", "Hora", "Dia_Semana", "Sede", "Perfil", "Estado_Final", "Atendido_Por", "Pidio_Asesor",
            "Fuera_de_Horario", "Tipologia", "Tema_Principal", "Preguntas_Usuario", "Respuestas_Sin_Informacion",
            "Espera_Asesor_Min", "Atencion_Min", "Respuesta_Fuera_Horario_Horas", "Asesor"]


@router.get("/estadisticas/exportar")
async def exportar(desde: Optional[str] = None, hasta: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    d, h = _periodo(desde, hasta)
    sesiones, mensajes, tickets = await _cargar(db, d, h)
    filas = E.construir_filas(sesiones, mensajes, tickets)
    sal = io.StringIO()
    w = csv.writer(sal, delimiter=";", quoting=csv.QUOTE_MINIMAL)   # ';' y BOM: Excel en español lo abre bien
    w.writerow(COLUMNAS)
    num = lambda v: "" if v is None else str(v).replace(".", ",")
    for f in sorted(filas, key=lambda x: x["creado"]):
        w.writerow([f["id"], f["creado"].strftime("%Y-%m-%d"), f["creado"].strftime("%H:%M"), E.DIAS[f["creado"].weekday()].capitalize(),
                    f["sede"], f["perfil"], f["estado_final"], f["tipo"], "Si" if f["escalada"] else "No", "Si" if f["fuera"] else "No",
                    f["tipologia"] or "", f["tema"], f["preguntas"], f["sin_info"], num(f["espera"]), num(f["atencion"]),
                    num(f["resp_fuera_h"]), f["asesor"]])
    nombre = f"estadisticas_pqr_{d.strftime('%Y%m%d')}_{h.strftime('%Y%m%d')}.csv"
    return Response("﻿" + sal.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})
