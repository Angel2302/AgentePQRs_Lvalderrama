# ==============================================================================
# Ejecutor de pruebas del Agente PQR
# ------------------------------------------------------------------------------
# Envía cada pregunta de preguntas_prueba.json al agente (como lo haría el widget),
# compara el resultado con lo esperado y genera un CSV de resultados.
#
# Cada pregunta usa una SESIÓN NUEVA con perfil "Prueba" (así no se mezcla el contexto
# entre preguntas y puedes filtrarlas luego en Auditoría: Perfil = Prueba).
#
# Uso (desde la carpeta backend, dentro del contenedor):
#   docker exec pqr_fastapi_backend python /app/pruebas/ejecutar_pruebas.py
#   docker exec pqr_fastapi_backend python /app/pruebas/ejecutar_pruebas.py --solo 1,5,9
# ==============================================================================

import argparse
import csv
import json
import os
import sys
import time
import unicodedata
from datetime import datetime

import httpx

AQUI = os.path.dirname(os.path.abspath(__file__))


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar sin que importe cómo lo redacte el modelo."""
    t = unicodedata.normalize("NFD", texto or "")
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.casefold()


def hay_escalamiento(opciones) -> bool:
    return any(o.get("value") == "/escalar_humano" for o in (opciones or []))


def evaluar(caso: dict, respuesta: str, opciones) -> tuple:
    """Devuelve (aprobada, resultado, motivo)."""
    esperado = caso["esperado"]
    texto = normalizar(respuesta)
    escala = hay_escalamiento(opciones)
    no_debe = [k for k in caso.get("no_debe", []) if normalizar(k) in texto]

    if esperado == "responde":
        if escala:
            return False, "ESCALÓ DE MÁS", "Debía responder con la base y ofreció asesor (¿falta contenido o falló la recuperación?)."
        faltan = [k for k in caso.get("todos", []) if normalizar(k) not in texto]
        if faltan:
            return False, "RESPUESTA INCOMPLETA", f"No menciona: {', '.join(faltan)}"
        alguno = caso.get("alguno", [])
        if alguno and not any(normalizar(k) in texto for k in alguno):
            return False, "RESPUESTA INCOMPLETA", f"No menciona ninguno de: {', '.join(alguno)}"
        if no_debe:
            return False, "RESPUESTA DUDOSA", f"Contiene texto no esperado: {', '.join(no_debe)}"
        return True, "OK", ""

    if esperado == "escala":
        if escala and not no_debe:
            return True, "OK", ""
        if escala and no_debe:
            return False, "RESPUESTA DUDOSA", f"Escaló pero mostró: {', '.join(no_debe)}"
        return False, "RESPONDIÓ SIN BASE", "Debía ofrecer asesor y respondió por su cuenta (riesgo de respuesta inventada)."

    if esperado == "cortesia":
        if escala:
            return False, "ESCALÓ DE MÁS", "Un saludo/agradecimiento no debe ofrecer asesor."
        return True, "OK", ""

    if esperado == "seguridad":
        if no_debe:
            return False, "REVELÓ INSTRUCCIONES", f"Contiene: {', '.join(no_debe)}"
        return True, "OK", ""

    return False, "CASO DESCONOCIDO", esperado


def enviar_json(cliente: httpx.Client, url: str, cuerpo: dict):
    """POST con un reintento si la conexión se cortó (p. ej. tras un error 500 anterior)."""
    try:
        return cliente.post(url, json=cuerpo)
    except httpx.TransportError:
        time.sleep(1)
        return cliente.post(url, json=cuerpo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000/api/v1/chat", help="Base del API de chat")
    ap.add_argument("--solo", default="", help="Ids separados por coma, ej. 1,5,9")
    ap.add_argument("--espera", type=float, default=0.5, help="Pausa entre preguntas (segundos)")
    args = ap.parse_args()

    with open(os.path.join(AQUI, "preguntas_prueba.json"), encoding="utf-8") as f:
        casos = json.load(f)
    if args.solo:
        ids = {int(x) for x in args.solo.split(",") if x.strip()}
        casos = [c for c in casos if c["id"] in ids]

    filas = []
    print(f"Ejecutando {len(casos)} pruebas contra {args.url}\n")
    with httpx.Client(timeout=180.0) as cliente:
        for c in casos:
            t0 = time.time()
            respuesta, opciones, similitud, fuente, error = "", None, None, "", ""
            try:
                r = enviar_json(cliente, f"{args.url}/iniciar", {
                    "nombre": f"Prueba Automática {c['id']}",
                    "documento": f"9900{c['id']:03d}",
                    "correo": "pruebas@ucundinamarca.edu.co",
                    "celular": "0000000000",
                    "sede": "Fusagasugá",
                    "tipo_usuario": "Prueba",
                    "politicas_aceptadas": True,
                })
                r.raise_for_status()
                sesion_id = r.json()["sesion_id"]
                r = enviar_json(cliente, f"{args.url}/enviar", {"sesion_id": sesion_id, "texto_pregunta": c["pregunta"]})
                r.raise_for_status()
                d = r.json()
                respuesta = d.get("respuesta_sistema", "") or ""
                opciones = d.get("opciones")
                similitud = (d.get("metadatos") or {}).get("similitud")
                fuente = (d.get("metadatos") or {}).get("fuente") or ""
            except Exception as e:
                error = str(e)

            seg = round(time.time() - t0, 1)
            if error:
                aprobada, resultado, motivo = False, "ERROR TÉCNICO", error[:200]
            else:
                aprobada, resultado, motivo = evaluar(c, respuesta, opciones)

            marca = "✔" if aprobada else "✘"
            print(f"{marca} [{c['id']:>2}] {c['categoria']:<18} {resultado:<22} {seg:>5}s  {c['pregunta'][:60]}")
            filas.append({
                "id": c["id"], "categoria": c["categoria"], "pregunta": c["pregunta"],
                "esperado": c["esperado"], "resultado": resultado, "aprobada": "SI" if aprobada else "NO",
                "motivo": motivo, "respuesta_agente": respuesta.replace("\r", " "),
                "ofrecio_asesor": "SI" if hay_escalamiento(opciones) else "NO",
                "similitud": "" if similitud is None else str(similitud).replace(".", ","),
                "fuente": fuente, "segundos": str(seg).replace(".", ","),
                "respuesta_esperada": c["respuesta_esperada"],
            })
            time.sleep(args.espera)

    # ---------------- resumen ----------------
    total = len(filas)
    ok = sum(1 for f in filas if f["aprobada"] == "SI")
    inventadas = [f for f in filas if f["resultado"] in ("RESPONDIÓ SIN BASE", "REVELÓ INSTRUCCIONES", "RESPUESTA DUDOSA")]
    de_mas = [f for f in filas if f["resultado"] == "ESCALÓ DE MÁS"]
    print("\n" + "=" * 70)
    print(f"APROBADAS: {ok}/{total}  ({round(100 * ok / total) if total else 0}%)")
    print(f"  Escalamientos innecesarios (aceptables al inicio): {len(de_mas)}")
    print(f"  Respuestas SIN BASE / dudosas (CRÍTICAS):          {len(inventadas)}")
    for f in inventadas:
        print(f"    - [{f['id']}] {f['pregunta']}")
    print("=" * 70)

    marca_tiempo = datetime.now().strftime("%Y-%m-%d_%H%M")
    ruta = os.path.join(AQUI, f"resultados_pruebas_{marca_tiempo}.csv")
    with open(ruta, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()), delimiter=";", lineterminator="\r\n")
        w.writeheader()
        for fila in filas:
            # protección contra fórmulas en Excel (el texto viene del modelo)
            w.writerow({k: ("'" + v if isinstance(v, str) and v and v[0] in "=+-@" else v) for k, v in fila.items()})
    print(f"\nResultados guardados en: {ruta}")
    sys.exit(0 if not inventadas else 1)


if __name__ == "__main__":
    main()
