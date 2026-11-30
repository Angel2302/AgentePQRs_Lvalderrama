# ==============================================================================
# Entrypoint FastAPI - Agente PQR
# Descripción: Inicialización del servidor, middleware y registro de rutas
# ==============================================================================

import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Importación de los Controladores (Routers)
from app.api.endpoints import (
    chat,
    asesores,
    admin_scraping,
    configuracion,
    admin_documentos,
    faq,
    auditoria,
    auth,
    atencion,
    tickets,
    estadisticas,
)
from app.db.migraciones import aplicar_migraciones
from app.core.seguridad import proteger_admin

# Inicialización de la aplicación con metadatos para la documentación automática (Swagger)
app = FastAPI(
    title="API Orquestador PQR UdeC",
    description="Núcleo de enrutamiento cognitivo y gestión de sesiones de chat para la Universidad de Cundinamarca",
    version="1.0.0"
)

# ------------------------------------------------------------------------------
# Configuración de CORS (Cross-Origin Resource Sharing)
# ------------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    # En producción: CORS_ORIGINS=https://dominio-del-dashboard,https://www.ucundinamarca.edu.co
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()],
    allow_credentials=False,   # se usa token en la cabecera Authorization, no cookies
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],   # incluye Authorization
)

# ------------------------------------------------------------------------------
# Registro de Rutas REST
# ------------------------------------------------------------------------------
# Chat del usuario (REST + WebSocket): /api/v1/chat/...
app.include_router(chat.router, prefix="/api/v1/chat", tags=["Interacción Usuarios"])

# Rutas del Panel Administrativo para Gestión de Asesores
app.include_router(asesores.router, prefix="/api/v1/admin", tags=["Dashboard Asesores"], dependencies=[Depends(proteger_admin)])

# Gestión de Conocimiento (Scraping): /api/v1/admin/conocimiento/iniciar ...
app.include_router(admin_scraping.router, prefix="/api/v1/admin", tags=["Administración de Conocimiento"], dependencies=[Depends(proteger_admin)])

# Documentos adicionales (PDF/Word): /api/v1/admin/conocimiento/documentos ...
app.include_router(admin_documentos.router, prefix="/api/v1/admin", tags=["Documentos Adicionales"], dependencies=[Depends(proteger_admin)])

# Configuración Global (Políticas y umbral)
# /configuracion/politicas es pública (la usa el widget); proteger_admin la exceptúa por su ruta
app.include_router(configuracion.router, prefix="/api/v1/admin/configuracion", tags=["Configuración"], dependencies=[Depends(proteger_admin)])

# Preguntas frecuentes: público (widget) y administración (dashboard)
app.include_router(faq.router_publico, prefix="/api/v1/faq", tags=["FAQ Público"])
app.include_router(faq.router_admin, prefix="/api/v1/admin/faq", tags=["FAQ Administración"], dependencies=[Depends(proteger_admin)])

app.include_router(auditoria.router, prefix="/api/v1/admin", tags=["Auditoría"], dependencies=[Depends(proteger_admin)])

# Estadísticas (BI), consultas fuera de horario y configuración de atención
app.include_router(estadisticas.router, prefix="/api/v1/admin", tags=["Estadísticas"], dependencies=[Depends(proteger_admin)])
app.include_router(tickets.router, prefix="/api/v1/admin/tickets", tags=["Consultas fuera de horario"], dependencies=[Depends(proteger_admin)])
app.include_router(atencion.router, prefix="/api/v1/admin/atencion", tags=["Horario y correos"], dependencies=[Depends(proteger_admin)])

# Autenticación del dashboard (el login es público) y gestión de usuarios (solo superadmin)
app.include_router(auth.router_auth, prefix="/api/v1/auth", tags=["Autenticación"])
app.include_router(auth.router_usuarios, prefix="/api/v1/admin/usuarios", tags=["Usuarios"], dependencies=[Depends(proteger_admin)])

@app.on_event("startup")
async def preparar_base_de_datos():
    """Deja tablas y columnas al día (también en una base recién creada)."""
    await aplicar_migraciones()


# ------------------------------------------------------------------------------
# Endpoints Base de Monitoreo (Healthchecks)
# ------------------------------------------------------------------------------
@app.get("/", tags=["Health"])
async def root():
    return {
        "status": "online",
        "servicio": "Orquestador PQR Universidad de Cundinamarca",
        "motor_db": "PostgreSQL Async",
        "rutas_activas": ["/api/v1/chat/enviar", "/api/v1/admin/conocimiento/iniciar"]
    }
