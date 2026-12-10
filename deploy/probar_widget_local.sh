#!/usr/bin/env bash
# MINI-AGENTE LOCAL para ensayar el plugin de WordPress en el propio equipo.
#
# Levanta en http://localhost:3002 lo mismo que ofrece el servidor del agente en producción:
#     /widget/...   los archivos del widget (la burbuja)
#     /api/...      se reenvía al backend que ya tienes corriendo (puerto 8000)
# Así el plugin se configura igual que en la universidad: UNA sola dirección.
#
# Uso, desde la RAÍZ del proyecto (necesita Docker):   bash deploy/probar_widget_local.sh
# Variables opcionales:  PUERTO=3002   BACKEND=http://host.docker.internal:8000
# Detener:  docker rm -f pqr_prueba_widget
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
PUERTO="${PUERTO:-3002}"
BACKEND="${BACKEND:-http://host.docker.internal:8000}"
CARPETA="$RAIZ/prueba_local"
mkdir -p "$CARPETA/widget"

echo ">>> Compilando el widget (modo embebido)..."
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e CI=false \
  -e REACT_APP_API_URL="" -e REACT_APP_EMBEBIDO=1 \
  -e PUBLIC_URL="http://localhost:$PUERTO/widget" \
  -v "$RAIZ/frontend_widget":/app -w /app node:20-alpine \
  sh -c "npm install --no-audit --no-fund && npm run build"

rm -rf "$CARPETA/widget"/*; cp -r "$RAIZ/frontend_widget/build/." "$CARPETA/widget/"

cat > "$CARPETA/nginx.conf" <<CONF
map \$http_upgrade \$conexion_ws { default upgrade; '' close; }
server {
    listen 80;
    root /usr/share/nginx/html;

    location /api/ {
        proxy_pass $BACKEND;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$conexion_ws;
        proxy_read_timeout 3600s;
    }
    location / {
        add_header Access-Control-Allow-Origin "*" always;
        add_header Cache-Control "no-cache" always;
        try_files \$uri =404;
    }
}
CONF

docker rm -f pqr_prueba_widget >/dev/null 2>&1 || true
docker run -d --name pqr_prueba_widget -p "$PUERTO:80" --add-host=host.docker.internal:host-gateway \
  -v "$CARPETA":/usr/share/nginx/html:ro \
  -v "$CARPETA/nginx.conf":/etc/nginx/conf.d/default.conf:ro nginx:1.27-alpine >/dev/null

sleep 2
echo ">>> Comprobando..."
curl -s -o /dev/null -w "widget.js ........ HTTP %{http_code} (%{content_type})\n" "http://localhost:$PUERTO/widget/widget.js"
curl -s -o /dev/null -w "manifiesto ....... HTTP %{http_code}\n" "http://localhost:$PUERTO/widget/asset-manifest.json"
curl -s -o /dev/null -w "API (via 3002) ... HTTP %{http_code}\n" "http://localhost:$PUERTO/api/v1/admin/configuracion/politicas"

cat <<TXT

Listo. En el plugin de WordPress (Ajustes > Agente PQR):
   Dirección del agente:  http://localhost:$PUERTO
En el backend (backend/.env), CORS_ORIGINS debe incluir el origen de tu WordPress
(ej. http://localhost:8085). Después recrea el backend:
   docker compose up -d --force-recreate fastapi_orquestador
TXT
