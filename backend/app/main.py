# ==============================================================================
# Entrypoint FastAPI - Agente PQR
# Descripción: Inicialización del servidor, middleware y registro de rutas
# ==============================================================================

from fastapi import FastAPI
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
)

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
    allow_origins=["*"], # En producción se debe restringir a los dominios de la universidad
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# ------------------------------------------------------------------------------
# Registro de Rutas REST
# ------------------------------------------------------------------------------
# Chat del usuario (REST + WebSocket): /api/v1/chat/...
app.include_router(chat.router, prefix="/api/v1/chat", tags=["Interacción Usuarios"])

# Rutas del Panel Administrativo para Gestión de Asesores
app.include_router(asesores.router, prefix="/api/v1/admin", tags=["Dashboard Asesores"])

# Gestión de Conocimiento (Scraping): /api/v1/admin/conocimiento/iniciar ...
app.include_router(admin_scraping.router, prefix="/api/v1/admin", tags=["Administración de Conocimiento"])

# Documentos adicionales (PDF/Word): /api/v1/admin/conocimiento/documentos ...
app.include_router(admin_documentos.router, prefix="/api/v1/admin", tags=["Documentos Adicionales"])

# Configuración Global (Políticas y umbral)
app.include_router(configuracion.router, prefix="/api/v1/admin/configuracion", tags=["Configuración"])

# Preguntas frecuentes: público (widget) y administración (dashboard)
app.include_router(faq.router_publico, prefix="/api/v1/faq", tags=["FAQ Público"])
app.include_router(faq.router_admin, prefix="/api/v1/admin/faq", tags=["FAQ Administración"])

app.include_router(auditoria.router, prefix="/api/v1/admin")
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