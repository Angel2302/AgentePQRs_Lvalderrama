# ==============================================================================
# Configuración de atención fuera de horario - Agente PQR
# Rutas (todas protegidas, administrador o superadministrador):
#   GET  /api/v1/admin/atencion              -> configuración actual + estado ahora
#   PUT  /api/v1/admin/atencion              -> guarda horario, festivos, correos y mensaje
#   POST /api/v1/admin/atencion/probar-correo-> envía un correo de prueba a los correos de aviso
# ==============================================================================

from typing import Dict, List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services import horario, correo

router = APIRouter()


class AtencionIn(BaseModel):
    activo: Optional[bool] = None
    dias: Optional[Dict[str, List[List[str]]]] = None
    festivos: Optional[List[str]] = None
    correos_aviso: Optional[List[str]] = None
    correo_remitente: Optional[str] = None
    mensaje_fuera: Optional[str] = None


def _respuesta():
    en, detalle = horario.estado_atencion()
    return {
        "config": horario.obtener_atencion(),
        "ahora": {"en_horario": en, "detalle": detalle, "hora_local": horario.ahora().strftime("%Y-%m-%d %H:%M")},
        "smtp_configurado": correo.smtp_configurado(),
    }


@router.get("")
async def obtener():
    return _respuesta()


@router.put("")
async def guardar(datos: AtencionIn):
    try:
        cfg = horario.validar_atencion(datos.model_dump(exclude_none=True) if hasattr(datos, "model_dump") else datos.dict(exclude_none=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    horario.guardar_atencion(cfg)
    return _respuesta()


@router.post("/probar-correo")
async def probar_correo():
    cfg = horario.obtener_atencion()
    destinos = cfg["correos_aviso"]
    if not destinos:
        raise HTTPException(status_code=400, detail="Primero guarda al menos un correo de aviso.")
    ok, error = await correo.enviar_correo(
        destinos, "Prueba de correo - Agente PQR",
        "Este es un correo de prueba del Agente PQR de la Universidad de Cundinamarca.\n"
        "Si lo recibes, los avisos de consultas fuera de horario llegarán a esta dirección.")
    if not ok:
        raise HTTPException(status_code=502, detail=error)
    return {"estado": "exito", "mensaje": f"Correo de prueba enviado a {', '.join(destinos)}."}
