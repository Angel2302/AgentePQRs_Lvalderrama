# ==============================================================================
# Preguntas Frecuentes (FAQ) - Agente PQR
# ------------------------------------------------------------------------------
# Las preguntas frecuentes se muestran en la pantalla principal del chat y se
# responden con un texto oficial fijo, SIN consultar a Dify ni al modelo.
# Las administra la universidad desde el dashboard (Ajustes > Preguntas frecuentes).
#
# Persistencia: archivo JSON  assets/faq.json  (mismo patrón que configuracion.json).
# No requiere migraciones de base de datos.
#
# Dos routers:
#   router_publico -> GET  /api/v1/faq                       (lo consume el widget)
#   router_admin   -> CRUD /api/v1/admin/faq                 (lo consume el dashboard)
# ==============================================================================

import os
import json
import uuid
import logging
import threading
from typing import List, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

ASSETS_DIR = "assets"
os.makedirs(ASSETS_DIR, exist_ok=True)
FAQ_PATH = os.path.join(ASSETS_DIR, "faq.json")

MAX_PREGUNTA = 120      # caracteres: debe caber en un botón del chat
MAX_RESPUESTA = 1500    # caracteres
MAX_ACTIVAS = 8         # más de 8 botones saturan la pantalla del chat

_lock = threading.Lock()

router_publico = APIRouter()
router_admin = APIRouter()


# ------------------------------------------------------------------------------
# Esquemas
# ------------------------------------------------------------------------------
class FaqEntrada(BaseModel):
    pregunta: str = Field(..., description="Texto que ve el usuario en el botón")
    respuesta: str = Field(..., description="Respuesta oficial que se muestra al pulsarlo")
    activa: bool = True


class FaqOrden(BaseModel):
    ids: List[str]


# ------------------------------------------------------------------------------
# Persistencia (lectura/escritura atómica)
# ------------------------------------------------------------------------------
def _leer() -> list:
    if not os.path.exists(FAQ_PATH):
        return []
    try:
        with open(FAQ_PATH, "r", encoding="utf-8") as f:
            datos = json.load(f)
        items = datos.get("preguntas", []) if isinstance(datos, dict) else []
        return [i for i in items if isinstance(i, dict) and i.get("id")]
    except Exception as e:
        logger.error(f"No se pudo leer {FAQ_PATH}: {e}")
        return []


def _guardar(items: list) -> None:
    # Se escribe en un archivo temporal y se reemplaza: si el proceso se corta a mitad
    # de la escritura, faq.json anterior queda intacto.
    tmp = FAQ_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"preguntas": items}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FAQ_PATH)


def _limpiar(datos: FaqEntrada) -> dict:
    pregunta = " ".join(datos.pregunta.split())
    respuesta = datos.respuesta.strip()
    if not pregunta:
        raise HTTPException(status_code=422, detail="La pregunta no puede estar vacía.")
    if not respuesta:
        raise HTTPException(status_code=422, detail="La respuesta no puede estar vacía.")
    if len(pregunta) > MAX_PREGUNTA:
        raise HTTPException(status_code=422, detail=f"La pregunta supera {MAX_PREGUNTA} caracteres.")
    if len(respuesta) > MAX_RESPUESTA:
        raise HTTPException(status_code=422, detail=f"La respuesta supera {MAX_RESPUESTA} caracteres.")
    return {"pregunta": pregunta, "respuesta": respuesta, "activa": bool(datos.activa)}


def _verificar_limite_activas(items: list, excluir_id: Optional[str] = None) -> None:
    activas = [i for i in items if i.get("activa") and i["id"] != excluir_id]
    if len(activas) >= MAX_ACTIVAS:
        raise HTTPException(
            status_code=409,
            detail=f"Solo pueden estar activas {MAX_ACTIVAS} preguntas a la vez. "
                   f"Desactiva o elimina otra antes de activar esta.",
        )


# ------------------------------------------------------------------------------
# Público: lo que ve el widget
# ------------------------------------------------------------------------------
@router_publico.get("")
async def listar_faq_publicas():
    """Solo preguntas activas, en el orden definido por el administrador."""
    with _lock:
        items = _leer()
    return [
        {"id": i["id"], "pregunta": i["pregunta"], "respuesta": i["respuesta"]}
        for i in items if i.get("activa", True)
    ]


# ------------------------------------------------------------------------------
# Administración
# ------------------------------------------------------------------------------
@router_admin.get("")
async def listar_faq_admin():
    with _lock:
        items = _leer()
    return {"preguntas": items, "max_activas": MAX_ACTIVAS,
            "max_pregunta": MAX_PREGUNTA, "max_respuesta": MAX_RESPUESTA}


@router_admin.post("", status_code=status.HTTP_201_CREATED)
async def crear_faq(datos: FaqEntrada):
    nueva = _limpiar(datos)
    with _lock:
        items = _leer()
        if nueva["activa"]:
            _verificar_limite_activas(items)
        if any(i["pregunta"].lower() == nueva["pregunta"].lower() for i in items):
            raise HTTPException(status_code=409, detail="Ya existe una pregunta igual.")
        nueva["id"] = uuid.uuid4().hex[:12]
        items.append(nueva)
        _guardar(items)
    return nueva


@router_admin.put("/orden")
async def reordenar_faq(datos: FaqOrden):
    """Recibe la lista completa de ids en el nuevo orden."""
    with _lock:
        items = _leer()
        por_id = {i["id"]: i for i in items}
        if set(datos.ids) != set(por_id) or len(datos.ids) != len(por_id):
            raise HTTPException(status_code=409,
                                detail="La lista cambió mientras la ordenabas. Recarga e intenta de nuevo.")
        _guardar([por_id[i] for i in datos.ids])
    return {"estado": "exito"}


@router_admin.put("/{faq_id}")
async def actualizar_faq(faq_id: str, datos: FaqEntrada):
    nueva = _limpiar(datos)
    with _lock:
        items = _leer()
        actual = next((i for i in items if i["id"] == faq_id), None)
        if not actual:
            raise HTTPException(status_code=404, detail="La pregunta ya no existe.")
        if nueva["activa"] and not actual.get("activa"):
            _verificar_limite_activas(items, excluir_id=faq_id)
        if any(i["id"] != faq_id and i["pregunta"].lower() == nueva["pregunta"].lower() for i in items):
            raise HTTPException(status_code=409, detail="Ya existe una pregunta igual.")
        actual.update(nueva)
        _guardar(items)
    return actual


@router_admin.delete("/{faq_id}")
async def eliminar_faq(faq_id: str):
    with _lock:
        items = _leer()
        restantes = [i for i in items if i["id"] != faq_id]
        if len(restantes) == len(items):
            raise HTTPException(status_code=404, detail="La pregunta ya no existe.")
        _guardar(restantes)
    return {"estado": "exito"}