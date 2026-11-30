# ==============================================================================
# Cálculo de estadísticas - Agente PQR
# Descripción: funciones puras (sin base de datos) que convierten sesiones, mensajes
# y tickets en los indicadores, hallazgos e informe que muestra el dashboard.
# Todo texto del análisis sale de reglas sobre cifras reales: nunca se inventa un dato.
# ==============================================================================

import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from app.services import horario

ZONA = horario.ZONA
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
TIPOS = ["Peticion", "Queja", "Reclamo", "Sugerencia", "Felicitacion"]
ESTADOS_ESCALADOS = ("en_cola", "atencion_humana", "ticket_asincrono")

CATEGORIAS = {
    "Calendario académico": ["calendario", "fecha", "fechas", "cronograma", "semestre", "periodo", "grado", "graduacion", "ceremonia", "vacaciones", "clases", "cierre", "inicio"],
    "Inscripciones y admisiones": ["inscripcion", "inscribir", "inscribirme", "admision", "admisiones", "aspirante", "cupo", "ingreso", "ingresar", "requisitos", "documentos"],
    "Costos y matrícula": ["costo", "costos", "valor", "pago", "pagar", "matricula", "derechos", "arancel", "tarifa", "descuento", "financiacion", "cuota"],
    "Becas y apoyo financiero": ["beca", "becas", "apoyo", "credito", "icetex", "subsidio", "monitoria"],
    "Certificados y trámites": ["certificado", "certificados", "constancia", "tramite", "tramites", "diploma", "homologacion", "homologar", "transferencia", "reintegro", "cancelacion", "paz"],
    "Programas y posgrados": ["programa", "programas", "carrera", "pregrado", "posgrado", "maestria", "especializacion", "doctorado", "pensum", "plan", "estudios"],
    "Contacto y horarios": ["horario", "horarios", "telefono", "correo", "direccion", "ubicacion", "oficina", "contacto", "atencion", "sede"],
    "Plataformas y soporte": ["plataforma", "usuario", "contrasena", "clave", "campus", "virtual", "moodle", "acceso", "sia"],
}
STOP = set("""para como cual cuales cuando donde quien quiero necesito saber puedo pueden hacer tengo tiene tienen sobre desde hasta entre esta este estos estas esto eso esos esas hola buenas buenos tardes dias noches favor gracias universidad cundinamarca udec informacion
quisiera podria podrian ayuda ayudar""".split())


def sin_tildes(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def tokens(t: str) -> set:
    palabras = re.findall(r"[a-z0-9ñ]+", sin_tildes(t))
    return {p[:-1] if p.endswith("s") and len(p) > 4 else p for p in palabras if len(p) >= 4 and p not in STOP}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def aware(d: Optional[datetime]) -> Optional[datetime]:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def local(d: datetime) -> datetime:
    return aware(d).astimezone(ZONA)


def minutos(a, b) -> Optional[float]:
    if a is None or b is None:
        return None
    v = (aware(b) - aware(a)).total_seconds() / 60
    return v if v >= 0 else None


def media(v: List[float]) -> Optional[float]:
    return round(sum(v) / len(v), 1) if v else None


def mediana(v: List[float]) -> Optional[float]:
    return round(statistics.median(v), 1) if v else None


def pct(a: int, b: int) -> float:
    return round(a / b * 100, 1) if b else 0.0


def tipologia_de(sesion, resolucion: Optional[str]) -> Optional[str]:
    if getattr(sesion, "tipologia", None):
        return sesion.tipologia
    if not resolucion:
        return None
    m = re.search(r"\|\|\s*TIPOLOGIA:\s*([^|]+)", resolucion)
    t = sin_tildes(m.group(1)).strip() if m else sin_tildes(resolucion)
    for clave in TIPOS:
        if sin_tildes(clave) in t:
            return clave
    return None


def categoria_de(texto: str) -> str:
    tk = tokens(texto)
    mejor, puntos = "Otros temas", 0
    for nombre, claves in CATEGORIAS.items():
        n = len(tk & set(claves))
        if n > puntos:
            mejor, puntos = nombre, n
    return mejor


# ------------------------------------------------------------------------------
# Resumen por conversación (una fila por sesión con al menos un mensaje del usuario)
# ------------------------------------------------------------------------------
def construir_filas(sesiones, mensajes, tickets) -> List[dict]:
    por_sesion: Dict[str, list] = defaultdict(list)
    for m in sorted(mensajes, key=lambda x: aware(x.creado_en)):
        por_sesion[str(m.sesion_id)].append(m)
    tk = {str(t.sesion_id): t for t in tickets}
    filas = []
    for s in sesiones:
        ms = por_sesion.get(str(s.id), [])
        preguntas = [m for m in ms if m.emisor == "usuario" and not m.contenido.startswith("/")]
        if not [m for m in ms if m.emisor == "usuario"]:
            continue  # abrió el formulario pero nunca escribió
        resolucion = next((m.contenido for m in ms if m.emisor == "sistema" and m.contenido.startswith("[RESOLUCIÓN]")), None)
        alerta = any(m.emisor == "sistema" and m.contenido.startswith("[ALERTA] Sesión escalada") for m in ms)
        fuera = bool(getattr(s, "fuera_horario", False)) or s.estado == "ticket_asincrono"
        escalada = fuera or s.escalada_en is not None or s.estado in ESTADOS_ESCALADOS or alerta
        t = tk.get(str(s.id))
        decisiones = Counter(m.decision for m in ms if getattr(m, "decision", None))
        espera = minutos(s.escalada_en, s.tomada_en) if (escalada and not fuera) else None
        atencion = minutos(s.tomada_en, s.cerrada_en) if (escalada and not fuera) else None
        resp_fuera = None
        if t and t.resuelto_en:
            resp_fuera = round(minutos(t.creado_en, t.resuelto_en) / 60, 1)
        if fuera:
            resolucion_tipo = "Fuera de horario"
        elif escalada:
            resolucion_tipo = "Asesor en vivo"
        else:
            resolucion_tipo = "Agente"
        if s.estado == "cerrada" and escalada:
            estado_final = "Cerrada por asesor"
        elif fuera:
            estado_final = "Fuera de horario respondida" if (t and t.estado == "resuelto") else "Fuera de horario pendiente"
        elif s.estado in ("en_cola", "atencion_humana"):
            estado_final = "En cola" if s.estado == "en_cola" else "En atención"
        else:
            estado_final = "Resuelta por el agente"
        l = local(s.creado_en)
        filas.append({
            "id": str(s.id), "creado": l, "sede": s.sede or "No definida", "perfil": s.tipo_usuario or "No definido",
            "escalada": escalada, "fuera": fuera, "tipo": resolucion_tipo, "estado_final": estado_final,
            "tipologia": tipologia_de(s, resolucion), "preguntas": len(preguntas),
            "sin_info": decisiones.get("sin_informacion", 0) + decisiones.get("bloqueada_umbral", 0),
            "espera": espera, "atencion": atencion, "resp_fuera_h": resp_fuera,
            "tema": categoria_de(preguntas[0].contenido) if preguntas else "Otros temas",
            "asesor": s.atendido_por or (t.respondido_por if t else None) or "",
            "ticket_abierto": bool(t and t.estado != "resuelto"),
            "ticket_horas": round(minutos(t.creado_en, datetime.now(timezone.utc)) / 60, 1) if (t and t.estado != "resuelto") else None,
        })
    return filas


# ------------------------------------------------------------------------------
# Indicadores de un periodo
# ------------------------------------------------------------------------------
def kpis(filas: List[dict]) -> dict:
    total = len(filas)
    esc = [f for f in filas if f["escalada"]]
    fuera = [f for f in filas if f["fuera"]]
    vivo = [f for f in esc if not f["fuera"]]
    resueltas = total - len(esc)
    esperas = [f["espera"] for f in vivo if f["espera"] is not None]
    atenc = [f["atencion"] for f in vivo if f["atencion"] is not None]
    resp = [f["resp_fuera_h"] for f in fuera if f["resp_fuera_h"] is not None]
    abiertos = [f["ticket_horas"] for f in fuera if f["ticket_abierto"] and f["ticket_horas"] is not None]
    return {
        "conversaciones": total, "resueltas_agente": resueltas, "pct_resueltas": pct(resueltas, total),
        "atendidas_asesor": len(vivo), "pct_asesor": pct(len(vivo), total),
        "fuera_horario": len(fuera), "pct_fuera": pct(len(fuera), total),
        "fuera_pendientes": len(abiertos), "fuera_mas_antigua_h": round(max(abiertos), 1) if abiertos else 0,
        "espera_media_min": media(esperas), "espera_mediana_min": mediana(esperas), "espera_max_min": round(max(esperas), 1) if esperas else None,
        "duracion_media_min": media(atenc), "respuesta_fuera_h": media(resp), "fuera_respondidas": len(resp),
    }


def distribucion(filas, campo, limite=None):
    c = Counter(f[campo] for f in filas)
    res = [{"name": k, "value": v} for k, v in c.most_common(limite)]
    return res


def temas_sin_respuesta(mensajes) -> List[dict]:
    """Agrupa las preguntas que el agente no pudo responder (por parecido de palabras)."""
    por_sesion = defaultdict(list)
    for m in sorted(mensajes, key=lambda x: aware(x.creado_en)):
        por_sesion[str(m.sesion_id)].append(m)
    preguntas = []
    for ms in por_sesion.values():
        ultima = None
        for m in ms:
            if m.emisor == "usuario" and not m.contenido.startswith("/"):
                ultima = m.contenido.strip()
            elif getattr(m, "decision", None) in ("sin_informacion", "bloqueada_umbral") and ultima:
                preguntas.append((ultima, m.decision))
                ultima = None
    grupos = []  # cada grupo: {"tk": set, "items": [texto], "bloq": n}
    for texto, dec in preguntas:
        t = tokens(texto)
        destino = next((g for g in grupos if jaccard(t, g["tk"]) >= 0.5), None)
        if destino is None:
            destino = {"tk": set(t), "items": [], "bloq": 0}
            grupos.append(destino)
        destino["tk"] |= t
        destino["items"].append(texto)
        destino["bloq"] += 1 if dec == "bloqueada_umbral" else 0
    res = []
    for g in grupos:
        rep = Counter(g["items"]).most_common(1)[0][0]
        rep = rep if len(rep) <= 110 else rep[:107] + "..."
        causa = "Información parcial o poco clara" if g["bloq"] * 2 > len(g["items"]) else "No está en la base"
        res.append({"tema": rep, "veces": len(g["items"]), "causa": causa})
    return sorted(res, key=lambda r: -r["veces"])[:8]


def insistencia(mensajes) -> int:
    por_sesion = defaultdict(list)
    for m in mensajes:
        if m.emisor == "usuario" and not m.contenido.startswith("/"):
            por_sesion[str(m.sesion_id)].append(tokens(m.contenido))
    n = 0
    for lista in por_sesion.values():
        if any(jaccard(a, b) >= 0.6 for i, a in enumerate(lista) for b in lista[i + 1:]):
            n += 1
    return n


def por_hora(filas) -> List[dict]:
    res = [{"hora": h, "dentro": 0, "fuera": 0} for h in range(24)]
    cfg_activo = horario.obtener_atencion()["activo"]
    for f in filas:
        dentro = horario.en_horario(f["creado"]) if cfg_activo else True
        res[f["creado"].hour]["dentro" if dentro else "fuera"] += 1
    return res


def tendencia(filas, desde: datetime, hasta: datetime) -> List[dict]:
    c = Counter(f["creado"].strftime("%Y-%m-%d") for f in filas)
    dias, d = [], desde.date()
    while d <= hasta.date():
        k = d.strftime("%Y-%m-%d")
        dias.append({"fecha": k, "total": c.get(k, 0), "finde": d.weekday() >= 5})
        d += timedelta(days=1)
    return dias


# ------------------------------------------------------------------------------
# Hallazgos e informe (texto a partir de cifras)
# ------------------------------------------------------------------------------
def _n(v, dec=1):
    return f"{v:.{dec}f}".replace(".", ",") if isinstance(v, float) else str(v)


def hallazgos(k, kp, calidad, filas, publico) -> List[dict]:
    h = []
    if k["conversaciones"] == 0:
        return [{"nivel": "info", "texto": "No hay conversaciones en el periodo seleccionado."}]
    delta = ""
    if kp and kp["conversaciones"] > 0:
        d = round(k["pct_resueltas"] - kp["pct_resueltas"], 1)
        if abs(d) >= 0.1:
            delta = f", {_n(abs(d))} puntos {'más' if d > 0 else 'menos'} que el periodo anterior"
    nivel = "ok" if k["pct_resueltas"] >= 60 else "warn"
    h.append({"nivel": nivel, "texto": f"El agente resolvió {k['resueltas_agente']} de {k['conversaciones']} conversaciones ({_n(k['pct_resueltas'])}%){delta}."})
    sin = calidad["sin_info_total"]
    if sin:
        top = calidad["sin_respuesta"][0] if calidad["sin_respuesta"] else None
        extra = f" El tema más repetido fue «{top['tema']}» ({top['veces']} {'vez' if top['veces'] == 1 else 'veces'}). Agregarlo a la base de conocimiento o a una pregunta frecuente reduciría estos casos." if top else ""
        h.append({"nivel": "warn", "texto": f"{sin} preguntas ({_n(calidad['pct_sin_info'])}% de las respuestas) no tuvieron información en la base.{extra}"})
    if k["fuera_horario"]:
        fuera = [f for f in filas if f["fuera"]]
        pico = Counter((f["creado"].weekday(), f["creado"].hour) for f in fuera).most_common(1)[0]
        (dia, hora), veces = pico
        txt = f"El {_n(k['pct_fuera'])}% de las conversaciones ({k['fuera_horario']}) llegó fuera del horario de atención."
        if k["fuera_horario"] >= 3 and veces >= 2:
            txt += f" El mayor movimiento fue el {DIAS[dia]} entre las {hora:02d}:00 y las {hora + 1:02d}:00."
        h.append({"nivel": "warn", "texto": txt})
    if k["fuera_pendientes"]:
        h.append({"nivel": "bad", "texto": f"Hay {k['fuera_pendientes']} consulta{'s' if k['fuera_pendientes'] != 1 else ''} fuera de horario sin responder; la más antigua lleva {_n(k['fuera_mas_antigua_h'])} horas."})
    if k["espera_media_min"] is not None:
        extra = ""
        if kp and kp.get("espera_media_min") is not None:
            d = round(k["espera_media_min"] - kp["espera_media_min"], 1)
            if abs(d) >= 0.5:
                extra = f", {_n(abs(d))} min {'más' if d > 0 else 'menos'} que el periodo anterior"
        h.append({"nivel": "warn" if k["espera_media_min"] > 10 else "ok", "texto": f"Un usuario espera en promedio {_n(k['espera_media_min'])} minutos hasta que un asesor toma su caso{extra}."})
    if publico["sede"]:
        s = publico["sede"][0]
        p = publico["perfil"][0]
        txt = f"{s['name']} concentra el {_n(pct(s['value'], k['conversaciones']))}% de las conversaciones y el perfil principal es {p['name'].lower()} ({_n(pct(p['value'], k['conversaciones']))}%)."
        if publico["tipologia"]:
            t = publico["tipologia"][0]
            txt += f" El tipo de caso más frecuente entre los clasificados es {t['name'].lower()} ({t['value']})."
        h.append({"nivel": "info", "texto": txt})
    return h


def recomendaciones(k, calidad) -> List[str]:
    r = []
    if calidad["sin_respuesta"]:
        top = calidad["sin_respuesta"][0]
        r.append(f"Publicar o cargar la información sobre «{top['tema']}» en la base de conocimiento.")
    if k["fuera_pendientes"]:
        r.append(f"Responder las {k['fuera_pendientes']} consultas fuera de horario que siguen pendientes.")
    if k["pct_fuera"] >= 10:
        r.append("Evaluar cobertura de asesores o ampliar el horario en las franjas donde más escribe la gente.")
    if k["espera_media_min"] is not None and k["espera_media_min"] > 10:
        r.append("Revisar la cantidad de asesores conectados: la espera promedio supera los 10 minutos.")
    if not r:
        r.append("Sin acciones urgentes en este periodo.")
    return r
