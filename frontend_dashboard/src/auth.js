// ==============================================================================
// Sesión del dashboard - Agente PQR
// Guarda el token en sessionStorage (se cierra al cerrar la pestaña: más seguro en equipos
// compartidos) y lo agrega automáticamente a TODAS las llamadas a la API, tanto las que usan
// fetch como las que usan axios. Si el servidor responde 401, cierra la sesión.
// Debe importarse ANTES que cualquier componente (App.js lo hace en su primera línea).
// ==============================================================================
import axios from 'axios';

// En produccion (nginx, mismo dominio) defina REACT_APP_API_URL vacio: las rutas seran relativas (/api/...).
// En desarrollo, sin variable, apunta a localhost:8000.
export const API_URL = process.env.REACT_APP_API_URL !== undefined ? process.env.REACT_APP_API_URL : 'http://localhost:8001';

// URL base para WebSocket, derivada de API_URL (o del dominio actual si API_URL es relativo)
// Ruta base cuando la consola se publica bajo una subruta (ej. /pqrs). Vacía = en la raíz del dominio.
export const BASE_PATH = process.env.REACT_APP_BASE_PATH || '';

export const WS_URL = /^https?:/i.test(API_URL)
  ? API_URL.replace(/^http/, 'ws')
  : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}${API_URL}`;
const CLAVE = 'udec_pqr_sesion';
const CLAVE_AVISO = 'udec_pqr_aviso';

const decodificar = (token) => {
  try {
    const carga = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    return JSON.parse(atob(carga + '='.repeat((4 - (carga.length % 4)) % 4)));
  } catch (e) { return null; }
};

export function getSesion() {
  try {
    const s = JSON.parse(sessionStorage.getItem(CLAVE));
    if (!s || !s.token) return null;
    const datos = decodificar(s.token);
    if (!datos || datos.exp * 1000 < Date.now()) { sessionStorage.removeItem(CLAVE); return null; }
    return s;
  } catch (e) { return null; }
}
export const getToken = () => (getSesion() || {}).token || null;
export const getUsuario = () => (getSesion() || {}).usuario || null;

export function guardarSesion(token, usuario) {
  try { sessionStorage.setItem(CLAVE, JSON.stringify({ token, usuario })); } catch (e) { /* sin almacenamiento */ }
}
export function actualizarUsuario(usuario) {
  const s = getSesion();
  if (s) guardarSesion(s.token, usuario);
}
export function cerrarSesion(aviso) {
  try {
    sessionStorage.removeItem(CLAVE);
    if (aviso) sessionStorage.setItem(CLAVE_AVISO, aviso);
  } catch (e) { /* nada */ }
  window.location.assign((process.env.REACT_APP_BASE_PATH || '') + '/');
}
export function leerAviso() {
  try {
    const a = sessionStorage.getItem(CLAVE_AVISO);
    sessionStorage.removeItem(CLAVE_AVISO);
    return a || '';
  } catch (e) { return ''; }
}

// Permisos por rol (el servidor los vuelve a validar: esto solo decide qué se muestra)
export const puedeVer = (rol, seccion) => {
  if (rol === 'asesor') return seccion === 'bandeja';
  return true;
};

// -------- ¿esta URL es de nuestra API? y ¿es el inicio de sesión? --------
const esApi = (url) => typeof url === 'string' && ((API_URL !== '' && url.startsWith(API_URL)) || url.startsWith('/api/'));
const esLogin = (url) => typeof url === 'string' && url.includes('/api/v1/auth/login');

// -------- fetch --------
if (!window.__udecFetchParcheado) {
  window.__udecFetchParcheado = true;
  const fetchOriginal = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : (input && input.url);
    if (esApi(url) && !esLogin(url)) {
      const token = getToken();
      if (token) {
        const cab = new Headers(init.headers || {});
        cab.set('Authorization', `Bearer ${token}`);
        init = { ...init, headers: cab };
      }
    }
    const respuesta = await fetchOriginal(input, init);
    if (respuesta.status === 401 && esApi(url) && !esLogin(url)) {
      cerrarSesion('Tu sesión venció. Ingresa de nuevo.');
    }
    return respuesta;
  };
}

// -------- axios --------
axios.interceptors.request.use((config) => {
  const url = config.url || '';
  if (esApi(url) && !esLogin(url)) {
    const token = getToken();
    if (token) config.headers = { ...config.headers, Authorization: `Bearer ${token}` };
  }
  return config;
});
axios.interceptors.response.use(
  (r) => r,
  (error) => {
    const url = (error.config && error.config.url) || '';
    if (error.response && error.response.status === 401 && esApi(url) && !esLogin(url)) {
      cerrarSesion('Tu sesión venció. Ingresa de nuevo.');
    }
    return Promise.reject(error);
  }
);


