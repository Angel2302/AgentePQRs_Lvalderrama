# ==============================================================================
# Migraciones automáticas - Agente PQR
# Descripción: al arrancar el backend deja la base de datos con todas las tablas y
# columnas que el código necesita. Es seguro ejecutarlo muchas veces (no borra nada).
# Sirve igual para una base nueva (después de `docker compose down -v`) o una existente.
# ==============================================================================

import logging
from sqlalchemy import text

from app.db.session import Base, engine
import app.models.models  # noqa: F401  (registra todas las tablas en Base.metadata)

logger = logging.getLogger(__name__)

# Columnas agregadas con el tiempo. (tabla, columna, definición SQL)
COLUMNAS = [
    ("mensajes", "umbral_aplicado", "NUMERIC(5,1)"),
    ("mensajes", "decision", "VARCHAR(30)"),
    ("sesiones", "escalada_en", "TIMESTAMP WITH TIME ZONE"),
    ("sesiones", "tomada_en", "TIMESTAMP WITH TIME ZONE"),
    ("sesiones", "cerrada_en", "TIMESTAMP WITH TIME ZONE"),
    ("sesiones", "fuera_horario", "BOOLEAN DEFAULT FALSE"),
    ("sesiones", "tipologia", "VARCHAR(30)"),
    ("sesiones", "atendido_por", "VARCHAR(150)"),
    ("tickets_pendientes", "asunto", "VARCHAR(200)"),
    ("tickets_pendientes", "respuesta", "TEXT"),
    ("tickets_pendientes", "respondido_por", "VARCHAR(150)"),
    ("tickets_pendientes", "correo_enviado_a", "VARCHAR(150)"),
    ("tickets_pendientes", "aviso_enviado", "BOOLEAN DEFAULT FALSE"),
    ("tickets_pendientes", "error_envio", "TEXT"),
]

INDICES = [
    "CREATE INDEX IF NOT EXISTS idx_sesiones_creado ON sesiones(creado_en)",
    "CREATE INDEX IF NOT EXISTS idx_mensajes_decision ON mensajes(decision)",
]


async def aplicar_migraciones() -> None:
    try:
        async with engine.begin() as conn:
            # 1) Tablas que falten (no toca las existentes)
            await conn.run_sync(Base.metadata.create_all, checkfirst=True)
            # 2) Columnas nuevas: solo PostgreSQL entiende ADD COLUMN IF NOT EXISTS
            if conn.dialect.name == "postgresql":
                for tabla, columna, definicion in COLUMNAS:
                    await conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN IF NOT EXISTS {columna} {definicion}"))
                for sentencia in INDICES:
                    await conn.execute(text(sentencia))
        logger.info("[MIGRACIONES] Base de datos al día.")
    except Exception as e:
        # No tumbamos el servidor: el error queda a la vista en el log.
        logger.error(f"[MIGRACIONES] No se pudo completar: {e}")
