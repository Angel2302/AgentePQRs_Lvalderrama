# ==============================================================================
# Autenticación y gestión de usuarios del dashboard - Agente PQR
#   router_auth      -> /api/v1/auth/...           (login es público; el resto exige sesión)
#   router_usuarios  -> /api/v1/admin/usuarios/... (solo superadmin; lo valida proteger_admin)
# ==============================================================================

import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.seguridad import (
    ROLES_VALIDOS, ROL_SUPERADMIN,
    crear_token, hashear_password, limpiar_fallos, registrar_fallo, segundos_bloqueado,
    usuario_actual, validar_fortaleza, verificar_password,
)
from app.db.session import AsyncSessionLocal, engine, get_db
from app.models.models import UsuarioAdmin

logger = logging.getLogger(__name__)

router_auth = APIRouter()
router_usuarios = APIRouter()

PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _publico(u: UsuarioAdmin) -> dict:
    return {
        "id": str(u.id), "nombre": u.nombre, "correo": u.correo, "rol": u.rol,
        "activo": u.activo, "debe_cambiar_password": u.debe_cambiar_password,
        "creado_en": u.creado_en.isoformat() if u.creado_en else None,
        "ultimo_acceso": u.ultimo_acceso.isoformat() if u.ultimo_acceso else None,
    }


def _ip(request: Request) -> str:
    # Detrás de nginx llega en X-Forwarded-For; si no, la IP directa.
    reenviada = request.headers.get("x-forwarded-for", "")
    if reenviada:
        return reenviada.split(",")[0].strip()
    return request.client.host if request.client else "desconocida"


# ------------------------------------------------------------------------------
# Arranque: crea la tabla y el superadministrador inicial
# ------------------------------------------------------------------------------
@router_auth.on_event("startup")
async def preparar_usuarios():
    try:
        async with engine.begin() as conn:
            await conn.run_sync(UsuarioAdmin.__table__.create, checkfirst=True)
        async with AsyncSessionLocal() as db:
            hay = (await db.execute(
                select(func.count()).select_from(UsuarioAdmin).where(UsuarioAdmin.rol == ROL_SUPERADMIN)
            )).scalar()
            if hay:
                return
            correo = os.getenv("ADMIN_EMAIL", "").strip().lower()
            password = os.getenv("ADMIN_PASSWORD", "")
            generada = False
            if not correo or not PATRON_CORREO.match(correo):
                correo = "admin@ucundinamarca.edu.co"
            if not password or validar_fortaleza(password):
                password, generada = secrets.token_urlsafe(12) + "A1", True
            db.add(UsuarioAdmin(
                nombre="Superadministrador", correo=correo, rol=ROL_SUPERADMIN,
                password_hash=hashear_password(password),
                debe_cambiar_password=generada,
            ))
            await db.commit()
            if generada:
                logger.warning("=" * 70)
                logger.warning("[AUTH] SUPERADMINISTRADOR CREADO. Ingresa con:")
                logger.warning(f"[AUTH]   correo: {correo}")
                logger.warning(f"[AUTH]   contraseña temporal: {password}")
                logger.warning("[AUTH] (Se pedirá cambiarla en el primer ingreso. Para definirla tú,")
                logger.warning("[AUTH]  agrega ADMIN_EMAIL y ADMIN_PASSWORD al .env antes del primer arranque.)")
                logger.warning("=" * 70)
            else:
                logger.info(f"[AUTH] Superadministrador creado desde el .env: {correo}")
    except Exception as e:
        logger.error(f"[AUTH] No se pudo preparar la tabla de usuarios: {e}")


# ------------------------------------------------------------------------------
# Sesión
# ------------------------------------------------------------------------------
class LoginRequest(BaseModel):
    correo: str = Field(..., max_length=150)
    password: str = Field(..., max_length=200)


@router_auth.post("/login")
async def iniciar_sesion(datos: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    correo = datos.correo.strip().lower()
    ip = _ip(request)

    espera = segundos_bloqueado(correo, ip)
    if espera:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Demasiados intentos fallidos. Intenta de nuevo en {max(1, espera // 60)} minuto(s).")

    res = await db.execute(select(UsuarioAdmin).where(func.lower(UsuarioAdmin.correo) == correo))
    usuario = res.scalars().first()

    # Mensaje único para correo inexistente o contraseña errónea: no revela qué usuarios existen
    if not usuario or not usuario.activo or not verificar_password(datos.password, usuario.password_hash):
        registrar_fallo(correo, ip)
        logger.warning(f"[AUTH] Ingreso fallido: {correo} desde {ip}")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Correo o contraseña incorrectos.")

    limpiar_fallos(correo, ip)
    usuario.ultimo_acceso = datetime.now(timezone.utc)
    await db.commit()
    logger.info(f"[AUTH] Ingreso: {correo} ({usuario.rol})")
    return {"token": crear_token(str(usuario.id), usuario.correo, usuario.rol), "usuario": _publico(usuario)}


@router_auth.get("/yo")
async def quien_soy(usuario: UsuarioAdmin = Depends(usuario_actual)):
    return _publico(usuario)


class CambioPassword(BaseModel):
    actual: str = Field(..., max_length=200)
    nueva: str = Field(..., max_length=200)


@router_auth.post("/cambiar-password")
async def cambiar_password(datos: CambioPassword, usuario: UsuarioAdmin = Depends(usuario_actual),
                           db: AsyncSession = Depends(get_db)):
    if not verificar_password(datos.actual, usuario.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta.")
    problema = validar_fortaleza(datos.nueva)
    if problema:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, problema)
    if datos.nueva == datos.actual:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La nueva contraseña debe ser distinta de la actual.")
    usuario.password_hash = hashear_password(datos.nueva)
    usuario.debe_cambiar_password = False
    await db.commit()
    return {"estado": "exito", "mensaje": "Contraseña actualizada."}


# ------------------------------------------------------------------------------
# Gestión de usuarios (solo superadmin)
# ------------------------------------------------------------------------------
class NuevoUsuario(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    correo: str = Field(..., max_length=150)
    rol: str = "asesor"
    password: str = Field(..., max_length=200)      # contraseña inicial que define el superadmin


class EdicionUsuario(BaseModel):
    nombre: Optional[str] = Field(None, min_length=2, max_length=120)
    rol: Optional[str] = None
    activo: Optional[bool] = None


class RestablecerPassword(BaseModel):
    password: str = Field(..., max_length=200)


async def _superadmins_activos(db: AsyncSession) -> int:
    return (await db.execute(
        select(func.count()).select_from(UsuarioAdmin)
        .where(UsuarioAdmin.rol == ROL_SUPERADMIN, UsuarioAdmin.activo.is_(True))
    )).scalar() or 0


async def _buscar_usuario(db: AsyncSession, usuario_id: str) -> UsuarioAdmin:
    try:
        uid = uuid.UUID(usuario_id)
    except ValueError:
        raise HTTPException(404, "Usuario no encontrado.")
    u = (await db.execute(select(UsuarioAdmin).where(UsuarioAdmin.id == uid))).scalars().first()
    if not u:
        raise HTTPException(404, "Usuario no encontrado.")
    return u


@router_usuarios.get("")
async def listar_usuarios(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(UsuarioAdmin).order_by(UsuarioAdmin.creado_en))
    return [_publico(u) for u in res.scalars().all()]


@router_usuarios.post("", status_code=status.HTTP_201_CREATED)
async def crear_usuario(datos: NuevoUsuario, db: AsyncSession = Depends(get_db)):
    correo = datos.correo.strip().lower()
    if not PATRON_CORREO.match(correo):
        raise HTTPException(400, "El correo no es válido.")
    if datos.rol not in ROLES_VALIDOS:
        raise HTTPException(400, "El rol no es válido.")
    problema = validar_fortaleza(datos.password)
    if problema:
        raise HTTPException(400, problema)
    existe = (await db.execute(select(UsuarioAdmin).where(func.lower(UsuarioAdmin.correo) == correo))).scalars().first()
    if existe:
        raise HTTPException(409, "Ya existe un usuario con ese correo.")
    u = UsuarioAdmin(
        nombre=datos.nombre.strip(), correo=correo, rol=datos.rol,
        password_hash=hashear_password(datos.password),
        debe_cambiar_password=True,          # la persona elige su propia contraseña al primer ingreso
    )
    db.add(u)
    await db.commit()
    return _publico(u)


@router_usuarios.put("/{usuario_id}")
async def editar_usuario(usuario_id: str, datos: EdicionUsuario, request: Request,
                         db: AsyncSession = Depends(get_db)):
    u = await _buscar_usuario(db, usuario_id)
    yo = await usuario_actual(request, db)
    if datos.rol is not None and datos.rol not in ROLES_VALIDOS:
        raise HTTPException(400, "El rol no es válido.")
    quita_superadmin = u.rol == ROL_SUPERADMIN and (
        (datos.rol is not None and datos.rol != ROL_SUPERADMIN) or datos.activo is False)
    if quita_superadmin and await _superadmins_activos(db) <= 1:
        raise HTTPException(400, "Debe existir al menos un superadministrador activo.")
    if str(yo.id) == str(u.id) and datos.activo is False:
        raise HTTPException(400, "No puedes desactivar tu propia cuenta.")
    if datos.nombre is not None:
        u.nombre = datos.nombre.strip()
    if datos.rol is not None:
        u.rol = datos.rol
    if datos.activo is not None:
        u.activo = datos.activo
    await db.commit()
    return _publico(u)


@router_usuarios.post("/{usuario_id}/restablecer")
async def restablecer_password(usuario_id: str, datos: RestablecerPassword, db: AsyncSession = Depends(get_db)):
    u = await _buscar_usuario(db, usuario_id)
    problema = validar_fortaleza(datos.password)
    if problema:
        raise HTTPException(400, problema)
    u.password_hash = hashear_password(datos.password)
    u.debe_cambiar_password = True
    await db.commit()
    return {"estado": "exito", "mensaje": "Contraseña restablecida. Deberá cambiarla al ingresar."}
