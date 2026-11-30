# ==============================================================================
# Horario de atención y parámetros de "fuera de horario" - Agente PQR
# Descripción: lee y guarda en assets/configuracion.json (clave "atencion") el horario,
# los festivos, los correos de aviso y el mensaje al usuario. Es la ÚNICA fuente.
# ==============================================================================

import os
import json
import copy
import logging
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Tuple

logger = logging.getLogger(__name__)

CONFIG_PATH = os.path.join("assets", "configuracion.json")
# Colombia no tiene horario de verano: UTC-5 fijo (no depende de la base de zonas horarias).
ZONA = timezone(timedelta(hours=-5))
NOMBRES_DIA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

MENSAJE_POR_DEFECTO = (
    "En este momento nuestros asesores no están disponibles. Tu consulta quedó registrada y te "
    "responderemos al correo que indicaste, lo antes posible."
)

POR_DEFECTO = {
    "activo": False,      # interruptor general: apagado = siempre se atiende en vivo (útil para pruebas)
    "dias": {
        "0": [["08:00", "12:00"], ["14:00", "18:00"]],
        "1": [["08:00", "12:00"], ["14:00", "18:00"]],
        "2": [["08:00", "12:00"], ["14:00", "18:00"]],
        "3": [["08:00", "12:00"], ["14:00", "18:00"]],
        "4": [["08:00", "12:00"], ["14:00", "17:00"]],
        "5": [],
        "6": [],
    },
    "festivos": [],
    "correos_aviso": [],
    "correo_remitente": "",
    "mensaje_fuera": MENSAJE_POR_DEFECTO,
}


def ahora() -> datetime:
    return datetime.now(ZONA)


def _leer_json() -> dict:
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"[HORARIO] No se pudo leer {CONFIG_PATH}: {e}")
    return {}


def obtener_atencion() -> dict:
    cfg = copy.deepcopy(POR_DEFECTO)
    guardado = _leer_json().get("atencion")
    if isinstance(guardado, dict):
        cfg.update({k: v for k, v in guardado.items() if k in POR_DEFECTO})
        if isinstance(guardado.get("dias"), dict):
            cfg["dias"] = {str(i): guardado["dias"].get(str(i), []) for i in range(7)}
    return cfg


def _hora_valida(h) -> bool:
    try:
        datetime.strptime(h, "%H:%M")
        return True
    except (TypeError, ValueError):
        return False


def validar_atencion(datos: dict) -> dict:
    """Limpia y valida lo que llega del dashboard. Lanza ValueError con un mensaje claro."""
    cfg = obtener_atencion()
    if "activo" in datos:
        cfg["activo"] = bool(datos["activo"])
    if "dias" in datos:
        dias = {}
        for i in range(7):
            franjas = (datos["dias"] or {}).get(str(i), [])
            limpias = []
            for fr in franjas:
                if not (isinstance(fr, (list, tuple)) and len(fr) == 2 and _hora_valida(fr[0]) and _hora_valida(fr[1])):
                    raise ValueError(f"Hora inválida en {NOMBRES_DIA[i]}. Usa el formato HH:MM.")
                if fr[0] >= fr[1]:
                    raise ValueError(f"En {NOMBRES_DIA[i]} la hora de inicio debe ser menor que la de cierre.")
                limpias.append([fr[0], fr[1]])
            limpias.sort()
            for a, b in zip(limpias, limpias[1:]):
                if b[0] < a[1]:
                    raise ValueError(f"En {NOMBRES_DIA[i]} hay franjas que se cruzan.")
            dias[str(i)] = limpias
        cfg["dias"] = dias
    if "festivos" in datos:
        fest = []
        for f in datos["festivos"] or []:
            f = str(f).strip()
            if not f:
                continue
            try:
                datetime.strptime(f, "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"Festivo inválido: «{f}». Usa AAAA-MM-DD.")
            fest.append(f)
        cfg["festivos"] = sorted(set(fest))
    if "correos_aviso" in datos:
        correos = [c.strip().lower() for c in (datos["correos_aviso"] or []) if c and c.strip()]
        for c in correos:
            if "@" not in c or " " in c or len(c) > 150:
                raise ValueError(f"Correo inválido: «{c}».")
        cfg["correos_aviso"] = correos[:2]
    if "correo_remitente" in datos:
        c = (datos["correo_remitente"] or "").strip().lower()
        if c and ("@" not in c or " " in c):
            raise ValueError("El correo remitente no es válido.")
        cfg["correo_remitente"] = c
    if "mensaje_fuera" in datos:
        m = (datos["mensaje_fuera"] or "").strip()
        if len(m) < 10:
            raise ValueError("El mensaje al usuario es muy corto.")
        if len(m) > 1000:
            raise ValueError("El mensaje al usuario no puede superar 1000 caracteres.")
        cfg["mensaje_fuera"] = m
    return cfg


def guardar_atencion(cfg: dict) -> None:
    """Escritura atómica: o queda el archivo viejo completo o el nuevo completo."""
    todo = _leer_json()
    todo["atencion"] = cfg
    os.makedirs(os.path.dirname(CONFIG_PATH) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CONFIG_PATH) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(todo, f, ensure_ascii=False, indent=4)
        os.replace(tmp, CONFIG_PATH)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def estado_atencion(momento: datetime = None) -> Tuple[bool, str]:
    """(hay atención ahora, explicación corta para mostrar en el dashboard)."""
    cfg = obtener_atencion()
    m = (momento or ahora()).astimezone(ZONA)
    if not cfg["activo"]:
        return True, "El control de horario está apagado: todas las solicitudes pasan a un asesor en vivo."
    fecha = m.strftime("%Y-%m-%d")
    if fecha in cfg["festivos"]:
        return False, f"{NOMBRES_DIA[m.weekday()]} {m.day}: día festivo o de cierre."
    franjas = cfg["dias"].get(str(m.weekday()), [])
    hhmm = m.strftime("%H:%M")
    for ini, fin in franjas:
        if ini <= hhmm < fin:
            return True, f"{NOMBRES_DIA[m.weekday()]}: atención de {ini} a {fin}."
    if not franjas:
        return False, f"{NOMBRES_DIA[m.weekday()]}: sin atención."
    return False, f"{NOMBRES_DIA[m.weekday()]}: fuera de las franjas de atención ({', '.join(a + ' a ' + b for a, b in franjas)})."


def en_horario(momento: datetime = None) -> bool:
    return estado_atencion(momento)[0]
