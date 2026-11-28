"""
Reprocesa un corpus CRUDO ya extraído con el limpiador corregido y lo sube a Dify,
SIN volver a rastrear el sitio (ahorra las ~2 horas de extracción).

Uso (dentro del contenedor, con la ruta del archivo crudo):
  docker exec pqr_fastapi_backend python /app/scripts/reprocesar_corpus.py datos_listos_dify/conocimiento_crudo_2026-11-28_16-46-12.md
Agrega --sin-subir para solo generar el archivo y revisarlo antes.
"""
import asyncio
import os
import sys
from datetime import datetime

sys.path.insert(0, "/app")
from app.services.scraper_local import generar_corpus_optimizado
from app.services.dify_admin_client import sincronizar_documento_dify


def log(msg: str):
    print(msg, flush=True)


async def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return
    ruta_crudo = args[0]
    texto = open(ruta_crudo, encoding="utf-8").read()
    log(f"Corpus crudo: {len(texto)/1e6:.2f} MB")
    optimizado = generar_corpus_optimizado(texto)
    carpeta = os.path.dirname(ruta_crudo) or "."
    nombre = f"conocimiento_optimizado_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.md"
    ruta_opt = os.path.join(carpeta, nombre)
    with open(ruta_opt, "w", encoding="utf-8") as f:
        f.write(optimizado)
    log(f"Archivo generado: {ruta_opt} ({len(optimizado)/1e6:.2f} MB, "
        f"{optimizado.count('<<<FRAGMENTO>>>') + 1} fragmentos)")
    if "--sin-subir" in sys.argv:
        log("Modo --sin-subir: no se envió a Dify.")
        return
    ok = await sincronizar_documento_dify(ruta_opt, log)
    log("LISTO: Dify está indexando el nuevo corpus." if ok else "FALLÓ la sincronización con Dify.")


asyncio.run(main())