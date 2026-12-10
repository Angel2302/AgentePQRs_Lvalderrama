// ==============================================================================
// Dirección del servidor del agente (una sola fuente para todo el widget)
// Prioridad: 1) window.UDEC_PQR_API (se puede definir en la página que carga el widget)
//            2) REACT_APP_API_URL al compilar (vacío = mismo dominio, rutas relativas)
//            3) http://localhost:8000 (desarrollo)
// ==============================================================================
const desdePagina = typeof window !== 'undefined' ? window.UDEC_PQR_API : undefined;
const desdeBuild = process.env.REACT_APP_API_URL;

export const API_URL = (desdePagina !== undefined ? desdePagina : (desdeBuild !== undefined ? desdeBuild : 'http://localhost:8000')).replace(/\/$/, '');

export const WS_URL = /^https?:/i.test(API_URL)
  ? API_URL.replace(/^http/, 'ws')
  : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}${API_URL}`;