# MINI-AGENTE LOCAL para ensayar el plugin de WordPress (Windows PowerShell).
# Levanta en http://localhost:3002 lo mismo que ofrece el servidor del agente en producción:
#     /widget/...   los archivos del widget (la burbuja)
#     /api/...      se reenvía al backend que ya tienes corriendo (puerto 8000)
# Requisitos: Node.js (el mismo de npm start) y Docker Desktop encendido.
# Uso, desde la RAÍZ del proyecto:   .\deploy\probar_widget_local.ps1
# Detener:   docker rm -f pqr_prueba_widget
param(
    [int]$Puerto = 3002,
    [string]$Backend = "http://host.docker.internal:8000"
)
$ErrorActionPreference = "Stop"
$Raiz = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Widget = Join-Path $Raiz "frontend_widget"
$Carpeta = Join-Path $Raiz "prueba_local"
New-Item -ItemType Directory -Force -Path (Join-Path $Carpeta "widget") | Out-Null

# --- Verifica que los archivos del paquete ya estén copiados en el proyecto ---
$faltan = @()
if (-not (Test-Path (Join-Path $Widget "public\widget.js"))) { $faltan += "frontend_widget\public\widget.js   (archivo NUEVO)" }
$idx = Join-Path $Widget "src\index.js"
if (-not (Test-Path $idx) -or -not (Select-String -Path $idx -Pattern "REACT_APP_EMBEBIDO" -Quiet)) { $faltan += "frontend_widget\src\index.js   (reemplazar por la versión nueva)" }
$cfg = Join-Path $Widget "src\config.js"
if (-not (Test-Path $cfg) -or -not (Select-String -Path $cfg -Pattern "UDEC_PQR_API" -Quiet)) { $faltan += "frontend_widget\src\config.js   (reemplazar por la versión nueva)" }
if ($faltan.Count -gt 0) {
    Write-Host "FALTAN ARCHIVOS DEL PAQUETE en tu proyecto. Copia desde despliegue.zip:" -ForegroundColor Yellow
    $faltan | ForEach-Object { Write-Host "   - $_" -ForegroundColor Yellow }
    throw "Copia esos archivos y vuelve a ejecutar el script."
}

Write-Host ">>> Compilando el widget (modo embebido)..."
$env:REACT_APP_EMBEBIDO = "1"
$env:PUBLIC_URL = "http://localhost:$Puerto/widget"
$env:CI = "false"
Push-Location $Widget
try {
    if (-not (Test-Path "node_modules")) { npm install --no-audit --no-fund }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Falló la compilación del widget." }
} finally { Pop-Location }

Write-Host ">>> Copiando archivos..."
$Destino = Join-Path $Carpeta "widget"
Get-ChildItem $Destino -Force | Remove-Item -Recurse -Force
Copy-Item -Path (Join-Path $Widget "build\*") -Destination $Destino -Recurse -Force

$conf = @'
map $http_upgrade $conexion_ws { default upgrade; '' close; }
server {
    listen 80;
    root /usr/share/nginx/html;

    location /api/ {
        proxy_pass __BACKEND__;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $conexion_ws;
        proxy_read_timeout 3600s;
    }
    location / {
        add_header Access-Control-Allow-Origin "*" always;
        add_header Cache-Control "no-cache" always;
        try_files $uri =404;
    }
}
'@
$conf = $conf.Replace("__BACKEND__", $Backend)
$rutaConf = Join-Path $Carpeta "nginx.conf"
[System.IO.File]::WriteAllText($rutaConf, $conf, (New-Object System.Text.UTF8Encoding $false))

Write-Host ">>> Levantando el servidor de prueba en el puerto $Puerto..."
docker rm -f pqr_prueba_widget 2>$null | Out-Null
docker run -d --name pqr_prueba_widget -p "${Puerto}:80" --add-host=host.docker.internal:host-gateway `
    -v "${Carpeta}:/usr/share/nginx/html:ro" `
    -v "${rutaConf}:/etc/nginx/conf.d/default.conf:ro" nginx:1.27-alpine | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker no pudo iniciar el servidor de prueba. ¿Docker Desktop está encendido?" }
Start-Sleep -Seconds 2

Write-Host ">>> Comprobando..."
function Probar($etiqueta, $url) {
    try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10; "{0} HTTP {1} ({2})" -f $etiqueta, $r.StatusCode, $r.Headers["Content-Type"] }
    catch { "{0} FALLA: {1}" -f $etiqueta, $_.Exception.Message }
}
Probar "widget.js .....  " "http://localhost:$Puerto/widget/widget.js"
Probar "manifiesto ....  " "http://localhost:$Puerto/widget/asset-manifest.json"
$api = Probar "API (via $Puerto) " "http://localhost:$Puerto/api/v1/admin/configuracion/politicas"
$api
if ($api -match "text/html") {
    Write-Host "AVISO: la API devolvió una página HTML. Lo que responde en $Backend no es el backend del agente." -ForegroundColor Yellow
    Write-Host "       Si tu backend está en otro puerto, ejecuta:  .\deploy\probar_widget_local.ps1 -Backend http://host.docker.internal:PUERTO" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Listo. En el plugin de WordPress (Ajustes > Agente PQR):"
Write-Host "   Dirección del agente:  http://localhost:$Puerto"
Write-Host "En backend\.env, CORS_ORIGINS debe incluir el origen de tu WordPress (ej. http://localhost:8085)."
