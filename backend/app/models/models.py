# ==============================================================================
# Modelos ORM - Agente PQR
# Descripción: Mapeo estricto de las tablas PostgreSQL a clases de Python
# ==============================================================================

import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, Numeric, ForeignKey, DateTime, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.db.session import Base

def ahora_utc() -> datetime:
    """Hora actual CON zona (UTC). datetime.utcnow() devuelve una hora "sin zona" y el controlador de
    PostgreSQL la interpreta con la zona del contenedor (America/Bogota): los registros quedaban 5 horas
    adelantados y las estadísticas del día de hoy salían vacías."""
    return datetime.now(timezone.utc)


class Asesor(Base):
    __tablename__ = 'asesores'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre = Column(String(100), nullable=False)
    correo = Column(String(100), unique=True, nullable=False)
    rol = Column(String(50), default='asesor')
    estado = Column(String(20), default='offline')
    creado_en = Column(DateTime(timezone=True), default=ahora_utc)

    # Relación bidireccional
    sesiones = relationship("Sesion", back_populates="asesor_asignado")
    tickets_resueltos = relationship("TicketPendiente", back_populates="asesor_resolucion")


class Sesion(Base):
    __tablename__ = 'sesiones'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    estudiante_id = Column(String(100), nullable=True) # Se usará para guardar la Cédula/NIT
    
    # --- NUEVOS CAMPOS DE CAPTURA DE PERFIL PQR ---
    nombre_usuario = Column(String(150), nullable=True)
    documento_identidad = Column(String(50), nullable=True)
    correo = Column(String(150), nullable=True)
    celular = Column(String(50), nullable=True)
    sede = Column(String(100), nullable=True)
    tipo_usuario = Column(String(50), nullable=True)
    politicas_aceptadas = Column(Boolean, default=False)
    # ----------------------------------------------

    estado = Column(String(50), default='atencion_bot')
    asesor_asignado_id = Column(UUID(as_uuid=True), ForeignKey('asesores.id', ondelete='SET NULL'), nullable=True)
    creado_en = Column(DateTime(timezone=True), default=ahora_utc)
    actualizado_en = Column(DateTime(timezone=True), default=ahora_utc, onupdate=ahora_utc)

    # --- Hitos para estadísticas (se llenan cuando ocurre cada cosa) ---
    escalada_en = Column(DateTime(timezone=True), nullable=True)    # el usuario pidió asesor (o falló el agente)
    tomada_en = Column(DateTime(timezone=True), nullable=True)      # un asesor escribió por primera vez
    cerrada_en = Column(DateTime(timezone=True), nullable=True)
    fuera_horario = Column(Boolean, default=False)                  # llegó cuando no había atención
    tipologia = Column(String(30), nullable=True)                   # Peticion, Queja, Reclamo, ...
    atendido_por = Column(String(150), nullable=True)               # nombre del asesor

    # Relaciones bidireccionales
    asesor_asignado = relationship("Asesor", back_populates="sesiones")
    mensajes = relationship("Mensaje", back_populates="sesion", cascade="all, delete-orphan")
    ticket = relationship("TicketPendiente", back_populates="sesion", uselist=False, cascade="all, delete-orphan")


class Mensaje(Base):
    __tablename__ = 'mensajes'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sesion_id = Column(UUID(as_uuid=True), ForeignKey('sesiones.id', ondelete='CASCADE'), nullable=False)
    emisor = Column(String(20), nullable=False)
    contenido = Column(Text, nullable=False)
    similitud_rag = Column(Numeric(4, 3), nullable=True)
    url_fuente = Column(String(500), nullable=True)
    umbral_aplicado = Column(Numeric(5, 1), nullable=True)
    decision = Column(String(30), nullable=True)
    creado_en = Column(DateTime(timezone=True), default=ahora_utc)

    # Relación bidireccional
    sesion = relationship("Sesion", back_populates="mensajes")


class TicketPendiente(Base):
    __tablename__ = 'tickets_pendientes'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sesion_id = Column(UUID(as_uuid=True), ForeignKey('sesiones.id', ondelete='CASCADE'), unique=True, nullable=False)
    correo_contacto = Column(String(100), nullable=False)
    documento_identidad = Column(String(50), nullable=True)
    resumen_problema = Column(Text, nullable=False)
    estado = Column(String(20), default='abierto')
    asesor_resolucion_id = Column(UUID(as_uuid=True), ForeignKey('asesores.id', ondelete='SET NULL'), nullable=True)
    creado_en = Column(DateTime(timezone=True), default=ahora_utc)
    resuelto_en = Column(DateTime(timezone=True), nullable=True)
    asunto = Column(String(200), nullable=True)
    respuesta = Column(Text, nullable=True)
    respondido_por = Column(String(150), nullable=True)
    correo_enviado_a = Column(String(150), nullable=True)
    aviso_enviado = Column(Boolean, default=False)       # aviso a los correos de la universidad
    error_envio = Column(Text, nullable=True)

    # Relaciones bidireccionales
    sesion = relationship("Sesion", back_populates="ticket")
    asesor_resolucion = relationship("Asesor", back_populates="tickets_resueltos")
class UsuarioAdmin(Base):
    """Personas que ingresan al dashboard (superadministrador, administradores y asesores)."""
    __tablename__ = 'usuarios_admin'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre = Column(String(120), nullable=False)
    correo = Column(String(150), unique=True, nullable=False)
    password_hash = Column(String(300), nullable=False)
    rol = Column(String(20), nullable=False, default='asesor')   # superadmin | administrador | asesor
    activo = Column(Boolean, default=True, nullable=False)
    debe_cambiar_password = Column(Boolean, default=False, nullable=False)
    creado_en = Column(DateTime(timezone=True), default=ahora_utc)
    ultimo_acceso = Column(DateTime(timezone=True), nullable=True)
