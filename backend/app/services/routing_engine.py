# ==============================================================================
# Motor de Enrutamiento Condicional - Agente PQR
# Descripción: Evalúa la confianza del LLM, procesa banderas de cortesía 
# y ejecuta el escalamiento algorítmico a asesores humanos.
# ==============================================================================

import os
import logging
import json
import re
import unicodedata
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update
from uuid import UUID

from app.models.models import Sesion, Mensaje

logger = logging.getLogger(__name__)

UMBRAL_POR_DEFECTO = 20.0   # solo se usa si el dashboard nunca ha guardado un valor

def obtener_umbral_dinamico() -> float:
    """Única fuente del umbral: la configuración que se edita en el dashboard."""
    try:
        with open("assets/configuracion.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("umbral_rag") is not None:
            return float(data["umbral_rag"])
    except Exception:
        pass
    return UMBRAL_POR_DEFECTO

def debug_rag_activo() -> bool:
    """Muestra la etiqueta técnica (similitud/umbral) en el chat. Apagada por defecto."""
    try:
        with open("assets/configuracion.json", "r", encoding="utf-8") as f:
            return bool(json.load(f).get("debug_rag", False))
    except Exception:
        return False
    
def traducir_distancia_a_confianza(similitud_cruda: float) -> float:
    """
    Convierte la distancia vectorial bruta (0.0 a 1.0) en un porcentaje humano (0% a 100%).
    """
    if similitud_cruda is None:
        return 0.0
    
    sim_float = float(similitud_cruda)
    confianza = sim_float * 100.0
    
    return round(confianza, 1)

_PATRONES_HUMANO = [
    # verbo de contacto ... asesor / humano / persona / agente / funcionario / alguien
    r"\b(hablar|hable|comunicar|comunicarme|comunicame|contactar|contacto|pasar|pasame|pasarme|conectar|conectame|transferir|transfiereme)\b.{0,25}\b(asesor|asesora|humano|persona|agente|funcionario|operador|alguien|encargado)\b",
    r"\b(quiero|necesito|requiero|prefiero|dame|deseo|quisiera)\b.{0,20}\b(un|una|el)?\s*(asesor|asesora|humano|persona real|persona|agente|funcionario)\b",
    r"\b(atencion|atender)\b.{0,15}\b(humana|personalizada|por una persona)\b",
    r"\bpersona\s+real\b",
    r"^\s*(asesor|humano|agente|persona)\s*[.!?]*\s*$",
]


def _normalizar_texto(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def intencion_solicitar_humano(texto_usuario: str) -> bool:
    """True si el usuario pide explícitamente hablar con una persona (ignora tildes y mayúsculas)."""
    if not texto_usuario:
        return False
    t = _normalizar_texto(texto_usuario)
    return any(re.search(p, t) for p in _PATRONES_HUMANO)


async def evaluar_y_enrutar_respuesta(db: AsyncSession, sesion_id: UUID, respuesta_dify: dict = None, peticion_usuario: str = None) -> dict:
    
    # 0. BYPASS POR INTENCIÓN EXPLÍCITA DEL USUARIO
    if peticion_usuario:
        if intencion_solicitar_humano(peticion_usuario):
            logger.warning(f">>> [INTENCIÓN DETECTADA] El usuario solicitó atención humana explícita.")
            return {
                "accion": "ofrecer_escalamiento",
                "estado_actual": "atencion_bot",
                "mensaje_publico": "¿Quieres que te comunique con un asesor institucional?",
                "opciones": [
                    {"label": "👤 Sí, hablar con un asesor", "value": "/escalar_humano"},
                    {"label": "🔄 No, continuar con el bot", "value": "/continuar"}
                ]
            }
        # Si no hay intención manual y la respuesta de dify es nula, salimos para que chat.py llame a Dify
        if respuesta_dify is None:
            return None

    # 1. PROTECCIÓN CONTRA PAYLOADS NULOS O FALLOS DE RED
    if not respuesta_dify or type(respuesta_dify) is not dict:
        respuesta_dify = {"estado": "error", "respuesta": "Error de comunicación nula con el LLM."}

    # Procesamiento normal de la respuesta de Dify
    logger.warning(">>> [DEBUG DIFY PAYLOAD] Paquete crudo recibido de la API:")
    logger.warning(json.dumps(respuesta_dify, indent=2, ensure_ascii=False))

    texto_respuesta = respuesta_dify.get("respuesta", "Ocurrió un error procesando la respuesta.")
    similitud = respuesta_dify.get("similitud_rag")
    url_fuente = respuesta_dify.get("url_fuente")
    estado_dify = respuesta_dify.get("estado")

    umbral_actual = obtener_umbral_dinamico()
    confianza_humana = traducir_distancia_a_confianza(similitud)
    str_similitud = f"{float(similitud):.3f}" if similitud is not None else "0.000"
    
    etiqueta_visual = (
        f"*[DISTANCIA VECTORIAL: {str_similitud} | CONFIANZA: {confianza_humana}% | UMBRAL: {umbral_actual}%]*\n\n"
        if debug_rag_activo() else ""
    )

    # 2. Fallo catastrófico reportado internamente por Dify (Timeout o Error 500)
    if estado_dify == "error":
        logger.error(f">>> [FALLO COGNITIVO] Error interno de Dify. Escalando sesión {sesion_id}.")
        resultado = await _escalar_a_humano(db, sesion_id)
        if resultado.get("fuera_horario"):
            texto_error = "He tenido un problema técnico procesando tu solicitud. " + resultado["mensaje"]
        else:
            texto_error = "He tenido un problema técnico procesando tu solicitud. Te transferiré con un asesor humano para asistencia inmediata."
        return {
            "accion": "escalado",
            "fuera_horario": resultado.get("fuera_horario", False),
            "mensaje_publico": etiqueta_visual + texto_error
        }

    # 3. EVALUACIÓN DE BANDERA DETERMINISTA (BYPASS DE CORTESÍA)
    es_cortesia = False
    if "[CORTESÍA]" in texto_respuesta:
        es_cortesia = True
        texto_respuesta = texto_respuesta.replace("[CORTESÍA]", "").strip()
        logger.warning(f">>> [BYPASS] Etiqueta de cortesía detectada. Se ignora la baja similitud vectorial ({str_similitud}).")

    texto_limpio_bd = texto_respuesta

    # 4. EVALUACIÓN DE ALUCINACIÓN EXPRESA (EL LLM ADMITE IGNORANCIA)
    if "no poseo información institucional verificada" in texto_respuesta:
        logger.warning(">>> [PAUSA] El LLM no tiene la información. Ofreciendo opciones al usuario.")
        
        mensaje_auditoria = Mensaje(
            sesion_id=sesion_id,
            emisor="bot",
            contenido="Lo siento, no poseo información institucional verificada sobre esta consulta. ¿Deseas hablar con un asesor o prefieres reformular tu pregunta?",
            similitud_rag=similitud,
            url_fuente=url_fuente,
            umbral_aplicado=umbral_actual,
            decision="sin_informacion"
        )
        db.add(mensaje_auditoria)
        await db.commit()
        
        return {
            "accion": "ofrecer_escalamiento",
            "estado_actual": "atencion_bot",
            "mensaje_publico": etiqueta_visual + "Lo siento, no poseo información institucional verificada sobre esta consulta en mi base actual.\n\n¿Qué deseas hacer?",
            "opciones": [
                {"label": " Hablar con un asesor humano", "value": "/escalar_humano"},
                {"label": " Reformular mi pregunta", "value": "/continuar"}
            ]
        }
    
    # 5. EVALUACIÓN ALGORÍTMICA DE CONFIANZA (Solo aplica si NO es cortesía)
    if not es_cortesia and (similitud is None or confianza_humana < umbral_actual):
        logger.warning(f">>> [DESVÍO] Similitud ({similitud}) inferior al umbral ({umbral_actual}%). Ofreciendo opciones.")
        
        mensaje_rechazo = f"[BLOQUEADO POR BAJA CONFIANZA: {confianza_humana}%] {texto_limpio_bd}"
        mensaje_auditoria = Mensaje(
            sesion_id=sesion_id,
            emisor="sistema",
            contenido=mensaje_rechazo,
            similitud_rag=similitud,
            url_fuente=url_fuente,
            umbral_aplicado=umbral_actual,
            decision="bloqueada_umbral"

        )
        db.add(mensaje_auditoria)
        await db.commit()
        
        return {
            "accion": "ofrecer_escalamiento",
            "estado_actual": "atencion_bot",
            "mensaje_publico": etiqueta_visual + "Mi nivel de certeza sobre esta normativa no es lo suficientemente alto para darte una respuesta oficial.\n\n¿Quieres que te comunique con un asesor humano?",
            "opciones": [
                {"label": "👤 Sí, hablar con un asesor", "value": "/escalar_humano"},
                {"label": "🔄 No, reformular mi pregunta", "value": "/continuar"}
            ]
        }

    # 6. RESPUESTA APROBADA (Supera el umbral RAG o es una cortesía flaggeada)
    if es_cortesia:
        logger.warning(">>> [APROBADO] Entregando saludo de cortesía al usuario.")
    else:
        logger.warning(">>> [APROBADO] Similitud RAG suficiente. Entregando respuesta institucional.")

    mensaje_valido = Mensaje(
        sesion_id=sesion_id,
        emisor="bot",
        contenido=texto_limpio_bd,  
        similitud_rag=similitud,
        url_fuente=url_fuente,
        umbral_aplicado=umbral_actual,
        decision="cortesia" if es_cortesia else "respondida"

    )
    db.add(mensaje_valido)
    
    stmt = update(Sesion).where(Sesion.id == sesion_id).values(estado="atencion_bot")
    await db.execute(stmt)
    await db.commit()

    return {
        "accion": "respuesta_bot",
        "mensaje_publico": etiqueta_visual + texto_respuesta,
        "metadatos": {
            "similitud": similitud,
            "fuente": url_fuente
        }
    }

async def _escalar_a_humano(db: AsyncSession, sesion_id: UUID) -> dict:
    """
    Pasa la sesión a un asesor. Dentro del horario queda en la cola en vivo ("en_cola");
    fuera del horario se registra como consulta por correo ("ticket_asincrono").
    Devuelve {"fuera_horario": bool, "mensaje": str} con el texto que debe ver el usuario.
    """
    from app.services.escalamiento import escalar
    return await escalar(db, sesion_id)
