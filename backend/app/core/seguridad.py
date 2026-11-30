# ==============================================================================
# Seguridad - Agente PQR
# Descripción: contraseñas cifradas (scrypt), tokens firmados (HS256), control de
# acceso por rol y límite de intentos fallidos. Solo usa la librería estándar de
# Python (no requiere instalar paquetes ni reconstruir Docker).
# ==============================================================================

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.db.session import get_db

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------------
# Roles
#   superadmin     : todo, incluida la gestión de usuarios
#   administrador  : todo menos gestionar usuarios
#   asesor         : solo el Centro de Atención (bandeja y chat con usuarios)
# ------------------------------------------------------------------------------
ROL_SUPERADMIN = "superadmin"
ROL_ADMIN = "administrador"
ROL_ASESOR = "asesor"
ROLES_VALIDOS = (ROL_SUPERADMIN, ROL_ADMIN, ROL_ASESOR)

PREFIJO_ADMIN = "/api/v1/admin"
RUTAS_PUBLICAS_ADMIN = (f"{PREFIJO_ADMIN}/configuracion/politicas",)   # la usa el widget
PREFIJOS_ASESOR = (f"{PREFIJO_ADMIN}/sesiones", f"{PREFIJO_ADMIN}/tickets")                        # bandeja de atención
PREFIJOS_SUPERADMIN = (f"{PREFIJO_ADMIN}/usuarios",)                    # gestión de usuarios

HORAS_TOKEN = float(os.getenv("AUTH_TOKEN_HORAS", "8"))

# ------------------------------------------------------------------------------
# Clave de firma de los tokens
# ------------------------------------------------------------------------------
_RUTA_CLAVE = os.path.join("assets", "auth_secret.key")


def _obtener_clave() -> bytes:
    """Usa AUTH_SECRET_KEY del .env. Si no existe, genera una y la guarda en disco para que los
    tokens sigan siendo válidos tras reiniciar el contenedor."""
    clave = os.getenv("AUTH_SECRET_KEY", "").strip()
    if clave:
        return clave.encode("utf-8")
    try:
        with open(_RUTA_CLAVE, "r", encoding="utf-8") as f:
            guardada = f.read().strip()
        if guardada:
            return guardada.encode("utf-8")
    except FileNotFoundError:
        pass
    nueva = secrets.token_urlsafe(48)
    os.makedirs("assets", exist_ok=True)
    with open(_RUTA_CLAVE, "w", encoding="utf-8") as f:
        f.write(nueva)
    try:
        os.chmod(_RUTA_CLAVE, 0o600)
    except OSError:
        pass
    logger.warning("[AUTH] AUTH_SECRET_KEY no está definida en el .env: se generó una clave en assets/auth_secret.key")
    return nueva.encode("utf-8")


_CLAVE = _obtener_clave()

# ------------------------------------------------------------------------------
# Contraseñas (scrypt)
# ------------------------------------------------------------------------------
_N, _R, _P = 2 ** 14, 8, 1


def hashear_password(password: str) -> str:
    sal = os.urandom(16)
    h = hashlib.scrypt(password.encode("utf-8"), salt=sal, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(sal).decode(), base64.b64encode(h).decode()
    )


def verificar_password(password: str, guardado: str) -> bool:
    try:
        esquema, n, r, p, sal_b64, h_b64 = guardado.split("$")
        if esquema != "scrypt":
            return False
        sal = base64.b64decode(sal_b64)
        esperado = base64.b64decode(h_b64)
        calculado = hashlib.scrypt(password.encode("utf-8"), salt=sal, n=int(n), r=int(r), p=int(p), dklen=len(esperado))
        return hmac.compare_digest(calculado, esperado)
    except Exception:
        return False


def validar_fortaleza(password: str) -> Optional[str]:
    """Devuelve un mensaje de error si la contraseña es débil, o None si es aceptable."""
    if len(password) < 8:
        return "La contraseña debe tener al menos 8 caracteres."
    if password.lower() == password or password.upper() == password:
        return "La contraseña debe combinar mayúsculas y minúsculas."
    if not any(c.isdigit() for c in password):
        return "La contraseña debe incluir al menos un número."
    return None


# ------------------------------------------------------------------------------
# Tokens (formato JWT HS256 estándar)
# ------------------------------------------------------------------------------
def _b64url(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _b64url_decode(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def crear_token(usuario_id: str, correo: str, rol: str) -> str:
    cabecera = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    ahora = int(time.time())
    carga = _b64url(json.dumps({
        "sub": usuario_id, "correo": correo, "rol": rol,
        "iat": ahora, "exp": ahora + int(HORAS_TOKEN * 3600),
    }).encode())
    firma = hmac.new(_CLAVE, f"{cabecera}.{carga}".encode(), hashlib.sha256).digest()
    return f"{cabecera}.{carga}.{_b64url(firma)}"


def leer_token(token: str) -> Optional[dict]:
    """Devuelve los datos del token si la firma es válida y no ha vencido; si no, None."""
    try:
        cabecera, carga, firma = token.split(".")
        esperada = hmac.new(_CLAVE, f"{cabecera}.{carga}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(esperada, _b64url_decode(firma)):
            return None
        datos = json.loads(_b64url_decode(carga))
        if datos.get("exp", 0) < time.time():
            return None
        return datos
    except Exception:
        return None


# ------------------------------------------------------------------------------
# Límite de intentos fallidos (en memoria): 5 fallos -> espera de 5 minutos
# ------------------------------------------------------------------------------
_MAX_INTENTOS = 5
_BLOQUEO_SEG = 300
_fallos: dict = {}


def _clave_intento(correo: str, ip: str) -> str:
    return f"{correo.lower()}|{ip}"


def segundos_bloqueado(correo: str, ip: str) -> int:
    reg = _fallos.get(_clave_intento(correo, ip))
    if not reg:
        return 0
    if reg["bloqueado_hasta"] > time.time():
        return int(reg["bloqueado_hasta"] - time.time()) + 1
    return 0


def registrar_fallo(correo: str, ip: str):
    k = _clave_intento(correo, ip)
    reg = _fallos.setdefault(k, {"n": 0, "bloqueado_hasta": 0})
    if reg["bloqueado_hasta"] and reg["bloqueado_hasta"] <= time.time():
        reg["n"], reg["bloqueado_hasta"] = 0, 0
    reg["n"] += 1
    if reg["n"] >= _MAX_INTENTOS:
        reg["bloqueado_hasta"] = time.time() + _BLOQUEO_SEG


def limpiar_fallos(correo: str, ip: str):
    _fallos.pop(_clave_intento(correo, ip), None)


# ------------------------------------------------------------------------------
# Dependencias de FastAPI
# ------------------------------------------------------------------------------
def _token_de(request: Request) -> Optional[str]:
    cab = request.headers.get("Authorization", "")
    if cab.lower().startswith("bearer "):
        return cab[7:].strip()
    return None


async def usuario_actual(request: Request, db: AsyncSession = Depends(get_db)):
    """Exige un token válido y devuelve el usuario activo correspondiente."""
    from app.models.models import UsuarioAdmin   # import tardío: evita ciclos

    token = _token_de(request)
    datos = leer_token(token) if token else None
    if not datos:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión no válida o vencida.",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        uid = uuid.UUID(str(datos["sub"]))
    except (ValueError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión no válida o vencida.")
    res = await db.execute(select(UsuarioAdmin).where(UsuarioAdmin.id == uid))
    usuario = res.scalars().first()
    if not usuario or not usuario.activo:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario desactivado o inexistente.")
    return usuario


def _roles_permitidos(ruta: str):
    if ruta.startswith(PREFIJOS_SUPERADMIN):
        return (ROL_SUPERADMIN,)
    if ruta.startswith(PREFIJOS_ASESOR):
        return (ROL_SUPERADMIN, ROL_ADMIN, ROL_ASESOR)
    return (ROL_SUPERADMIN, ROL_ADMIN)


async def proteger_admin(request: Request, db: AsyncSession = Depends(get_db)):
    """Se aplica a TODO lo que cuelga de /api/v1/admin: exige sesión y valida el rol según la ruta."""
    ruta = request.url.path
    if ruta in RUTAS_PUBLICAS_ADMIN:
        return None
    usuario = await usuario_actual(request, db)
    if usuario.rol not in _roles_permitidos(ruta):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permiso para esta acción.")
    return usuario


def validar_token_ws(token: Optional[str], roles=(ROL_SUPERADMIN, ROL_ADMIN, ROL_ASESOR)) -> bool:
    """Valida el token de un WebSocket (se envía como ?token=...)."""
    datos = leer_token(token) if token else None
    return bool(datos and datos.get("rol") in roles)
