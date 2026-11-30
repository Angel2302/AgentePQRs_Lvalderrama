import React, { useState, useEffect, useMemo, useCallback } from 'react';
import axios from 'axios';
import '../Dashboard.css';
import '../Auditoria.css';

import { API_URL } from '../auth';
const API_ADMIN = `${API_URL}/api/v1/admin`;
const API = `${API_ADMIN}/auditoria`;

const TAM_PAGINA = [25, 50, 100];

const ETIQUETA_DECISION = {
  respondida: 'Respondida',
  cortesia: 'Cortesía',
  sin_informacion: 'Sin información',
  bloqueada_umbral: 'Bloqueada por umbral',
};

// ------------------------------------------------------------------------------
// Definición de columnas. Cada pestaña es solo una lista de columnas:
//   tipo 'texto'  -> filtro "contiene"
//   tipo 'lista'  -> filtro desplegable con los valores existentes
//   tipo 'numero' -> filtro "mayor o igual a"
// ------------------------------------------------------------------------------
const chip = (clase, texto) => <span className={`au-chip ${clase}`}>{texto}</span>;

const clasePorEstado = (e) =>
  e === 'cerrada' ? 'verde' : e === 'en_cola' ? 'ambar' : e === 'atencion_humana' ? 'azul' : 'gris';

const clasePorDecision = (d) =>
  d === 'respondida' ? 'verde' : d === 'cortesia' ? 'gris' : d === 'sin_informacion' ? 'ambar' : 'rojo';

const COLUMNAS_CONVERSACIONES = [
  { clave: 'creado', etiqueta: 'Fecha', tipo: 'texto', valor: (r) => r.creado, ancho: 150 },
  {
    clave: 'nombre', etiqueta: 'Usuario', tipo: 'texto', valor: (r) => r.nombre, ancho: 210,
    render: (r) => (<><div className="au-fuerte">{r.nombre}</div><div className="au-sub">{r.documento}</div></>),
  },
  { clave: 'perfil', etiqueta: 'Perfil', tipo: 'lista', valor: (r) => r.perfil || '—', ancho: 120 },
  { clave: 'sede', etiqueta: 'Sede', tipo: 'lista', valor: (r) => r.sede || '—', ancho: 130 },
  {
    clave: 'correo', etiqueta: 'Contacto', tipo: 'texto', valor: (r) => `${r.correo} ${r.celular}`, ancho: 230,
    render: (r) => (<><div>{r.correo}</div><div className="au-sub">{r.celular}</div></>),
  },
  {
    clave: 'estado', etiqueta: 'Estado', tipo: 'lista', valor: (r) => r.estado_etiqueta, ancho: 140,
    render: (r) => chip(clasePorEstado(r.estado), r.estado_etiqueta),
  },
  { clave: 'duracion_min', etiqueta: 'Duración (min)', tipo: 'numero', valor: (r) => r.duracion_min, ancho: 120, alinear: 'der' },
  { clave: 'preguntas', etiqueta: 'Preguntas', tipo: 'numero', valor: (r) => r.preguntas, ancho: 100, alinear: 'der' },
  { clave: 'sin_respuesta', etiqueta: 'Sin respuesta', tipo: 'numero', valor: (r) => r.sin_respuesta, ancho: 120, alinear: 'der' },
  {
    clave: 'con_asesor', etiqueta: 'Asesor', tipo: 'lista', valor: (r) => (r.con_asesor ? 'Sí' : 'No'), ancho: 90,
    render: (r) => chip(r.con_asesor ? 'azul' : 'gris', r.con_asesor ? 'Sí' : 'No'),
  },
];

const fmtNum = (v, sufijo = '') => (v === null || v === undefined ? '—' : `${v}${sufijo}`);

const COLUMNAS_RESPUESTAS = [
  { clave: 'fecha', etiqueta: 'Fecha', tipo: 'texto', valor: (r) => r.fecha, ancho: 150 },
  { clave: 'usuario', etiqueta: 'Usuario', tipo: 'texto', valor: (r) => r.usuario, ancho: 150,
    render: (r) => (<><div className="au-fuerte">{r.usuario}</div><div className="au-sub">{r.perfil} · {r.sede}</div></>) },
  { clave: 'pregunta', etiqueta: 'Pregunta', tipo: 'texto', valor: (r) => r.pregunta, ancho: 280,
    render: (r) => <div className="au-clamp">{r.pregunta}</div> },
  { clave: 'respuesta', etiqueta: 'Respuesta del agente', tipo: 'texto', valor: (r) => r.respuesta, ancho: 320,
    render: (r) => <div className="au-clamp">{r.respuesta}</div> },
  { clave: 'decision', etiqueta: 'Decisión', tipo: 'lista', valor: (r) => ETIQUETA_DECISION[r.decision] || r.decision, ancho: 170,
    render: (r) => chip(clasePorDecision(r.decision), ETIQUETA_DECISION[r.decision] || r.decision) },
  { clave: 'confianza_pct', etiqueta: 'Similitud', tipo: 'numero', valor: (r) => r.confianza_pct, ancho: 100, alinear: 'der',
    render: (r) => fmtNum(r.confianza_pct, '%') },
  { clave: 'umbral_pct', etiqueta: 'Umbral', tipo: 'numero', valor: (r) => r.umbral_pct, ancho: 90, alinear: 'der',
    render: (r) => fmtNum(r.umbral_pct, '%') },
  { clave: 'margen_pct', etiqueta: 'Margen', tipo: 'numero', valor: (r) => r.margen_pct, ancho: 90, alinear: 'der',
    render: (r) => (r.margen_pct === null || r.margen_pct === undefined ? '—'
      : <span className={r.margen_pct < 0 ? 'au-neg' : 'au-pos'}>{r.margen_pct > 0 ? '+' : ''}{r.margen_pct}</span>) },
  { clave: 'segundos_respuesta', etiqueta: 'Tiempo (s)', tipo: 'numero', valor: (r) => r.segundos_respuesta, ancho: 100, alinear: 'der',
    render: (r) => fmtNum(r.segundos_respuesta) },
  { clave: 'estado_sesion', etiqueta: 'Estado sesión', tipo: 'lista', valor: (r) => r.estado_sesion.replace('_', ' '), ancho: 140 },
];

// ------------------------------------------------------------------------------
// Tabla genérica: orden, filtros por columna y paginación
// ------------------------------------------------------------------------------
const comparar = (a, b) => {
  const va = a ?? '', vb = b ?? '';
  if (typeof va === 'number' && typeof vb === 'number') return va - vb;
  return String(va).localeCompare(String(vb), 'es', { sensitivity: 'base', numeric: true });
};

const TablaDatos = ({ columnas, filas, busqueda, acciones, filaClave, vacio }) => {
  const [orden, setOrden] = useState({ clave: columnas[0].clave, dir: 'desc' });
  const [filtros, setFiltros] = useState({});
  const [pagina, setPagina] = useState(1);
  const [tam, setTam] = useState(25);

  const opcionesLista = useMemo(() => {
    const mapa = {};
    columnas.filter((c) => c.tipo === 'lista').forEach((c) => {
      mapa[c.clave] = [...new Set(filas.map((f) => c.valor(f)))].sort(comparar);
    });
    return mapa;
  }, [columnas, filas]);

  const filtradas = useMemo(() => {
    const q = busqueda.trim().toLowerCase();
    return filas.filter((f) => {
      if (q && !columnas.some((c) => String(c.valor(f) ?? '').toLowerCase().includes(q))) return false;
      return columnas.every((c) => {
        const fv = filtros[c.clave];
        if (fv === undefined || fv === '') return true;
        const v = c.valor(f);
        if (c.tipo === 'texto') return String(v ?? '').toLowerCase().includes(String(fv).toLowerCase());
        if (c.tipo === 'lista') return String(v) === fv;
        if (c.tipo === 'numero') return v !== null && v !== undefined && Number(v) >= Number(fv);
        return true;
      });
    });
  }, [filas, filtros, busqueda, columnas]);

  const ordenadas = useMemo(() => {
    const col = columnas.find((c) => c.clave === orden.clave) || columnas[0];
    const copia = [...filtradas].sort((a, b) => comparar(col.valor(a), col.valor(b)));
    return orden.dir === 'asc' ? copia : copia.reverse();
  }, [filtradas, orden, columnas]);

  // Si el filtro reduce los resultados, volvemos a la primera página.
  useEffect(() => { setPagina(1); }, [filtros, busqueda, tam]);

  const totalPaginas = Math.max(1, Math.ceil(ordenadas.length / tam));
  const paginaSegura = Math.min(pagina, totalPaginas);
  const inicio = (paginaSegura - 1) * tam;
  const visibles = ordenadas.slice(inicio, inicio + tam);
  const hayFiltros = Object.values(filtros).some((v) => v !== '' && v !== undefined);

  const alternarOrden = (clave) =>
    setOrden((o) => (o.clave === clave ? { clave, dir: o.dir === 'asc' ? 'desc' : 'asc' } : { clave, dir: 'asc' }));

  const cambiarFiltro = (clave, valor) => setFiltros((f) => ({ ...f, [clave]: valor }));

  return (
    <>
      <div className="au-tabla-wrap">
        <table className="au-tabla">
          <thead>
            <tr>
              {columnas.map((c) => (
                <th key={c.clave} style={{ minWidth: c.ancho }} className={c.alinear === 'der' ? 'der' : ''}>
                  <button type="button" className="au-orden" onClick={() => alternarOrden(c.clave)} title="Ordenar">
                    {c.etiqueta}
                    <span className={`au-flecha ${orden.clave === c.clave ? 'activa' : ''}`}>
                      {orden.clave === c.clave ? (orden.dir === 'asc' ? '▲' : '▼') : '↕'}
                    </span>
                  </button>
                </th>
              ))}
              {acciones && <th style={{ minWidth: 110 }} className="centro">Detalle</th>}
            </tr>
            <tr className="au-fila-filtros">
              {columnas.map((c) => (
                <th key={c.clave}>
                  {c.tipo === 'lista' ? (
                    <select value={filtros[c.clave] ?? ''} onChange={(e) => cambiarFiltro(c.clave, e.target.value)}>
                      <option value="">Todos</option>
                      {(opcionesLista[c.clave] || []).map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : c.tipo === 'numero' ? (
                    <input type="number" min="0" placeholder="≥" value={filtros[c.clave] ?? ''}
                      onChange={(e) => cambiarFiltro(c.clave, e.target.value)} />
                  ) : (
                    <input type="text" placeholder="Filtrar..." value={filtros[c.clave] ?? ''}
                      onChange={(e) => cambiarFiltro(c.clave, e.target.value)} />
                  )}
                </th>
              ))}
              {acciones && (
                <th className="centro">
                  {hayFiltros && <button type="button" className="au-limpiar" onClick={() => setFiltros({})}>Limpiar</button>}
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {visibles.map((f) => (
              <tr key={filaClave(f)}>
                {columnas.map((c) => (
                  <td key={c.clave} className={c.alinear === 'der' ? 'der' : ''}>
                    {c.render ? c.render(f) : fmtNum(c.valor(f))}
                  </td>
                ))}
                {acciones && <td className="centro">{acciones(f)}</td>}
              </tr>
            ))}
            {visibles.length === 0 && (
              <tr><td colSpan={columnas.length + (acciones ? 1 : 0)} className="au-vacio">{vacio}</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="au-pie">
        <span>
          {ordenadas.length === 0 ? '0 registros' : `Mostrando ${inicio + 1}–${Math.min(inicio + tam, ordenadas.length)} de ${ordenadas.length}`}
          {ordenadas.length !== filas.length && ` (filtrado de ${filas.length})`}
        </span>
        <div className="au-paginacion">
          <label>
            Filas
            <select value={tam} onChange={(e) => setTam(Number(e.target.value))}>
              {TAM_PAGINA.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <button type="button" onClick={() => setPagina(1)} disabled={paginaSegura === 1}>«</button>
          <button type="button" onClick={() => setPagina(paginaSegura - 1)} disabled={paginaSegura === 1}>‹</button>
          <span>Página {paginaSegura} de {totalPaginas}</span>
          <button type="button" onClick={() => setPagina(paginaSegura + 1)} disabled={paginaSegura === totalPaginas}>›</button>
          <button type="button" onClick={() => setPagina(totalPaginas)} disabled={paginaSegura === totalPaginas}>»</button>
        </div>
      </div>
    </>
  );
};

// ------------------------------------------------------------------------------
// Página
// ------------------------------------------------------------------------------
const AdminHistorial = () => {
  const [pestana, setPestana] = useState('conversaciones');
  const [conversaciones, setConversaciones] = useState([]);
  const [respuestas, setRespuestas] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState('');
  const [busqueda, setBusqueda] = useState('');
  const [desde, setDesde] = useState('');
  const [hasta, setHasta] = useState('');
  const [descargando, setDescargando] = useState(false);

  const [sesionActiva, setSesionActiva] = useState(null);
  const [transcripcion, setTranscripcion] = useState(null);
  const [detalle, setDetalle] = useState(null);

  const parametros = useMemo(() => {
    const p = {};
    if (desde) p.desde = desde;
    if (hasta) p.hasta = hasta;
    return p;
  }, [desde, hasta]);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError('');
    try {
      const [c, r] = await Promise.all([
        axios.get(`${API}/conversaciones`, { params: parametros }),
        axios.get(`${API}/respuestas-ia`, { params: parametros }),
      ]);
      setConversaciones(c.data);
      setRespuestas(r.data);
    } catch (e) {
      console.error('Error al cargar la auditoría:', e);
      setError('No se pudo cargar la información. Verifica que el servidor esté en línea.');
    } finally {
      setCargando(false);
    }
  }, [parametros]);

  useEffect(() => { cargar(); }, [cargar]);

  const abrirConversacion = async (sesion) => {
    setSesionActiva(sesion);
    setTranscripcion(null);
    try {
      const res = await axios.get(`${API_ADMIN}/sesiones/${sesion.id}/historial`);
      setTranscripcion(res.data);
    } catch (e) {
      console.error('No se pudo cargar la transcripción:', e);
      setTranscripcion([]);
    }
  };

  const descargarCsv = async () => {
    setDescargando(true);
    try {
      const res = await axios.get(`${API}/respuestas-ia/csv`, { params: parametros, responseType: 'blob' });
      const url = window.URL.createObjectURL(res.data);
      const enlace = document.createElement('a');
      const hoy = new Date().toISOString().slice(0, 10);
      enlace.href = url;
      enlace.download = `auditoria_respuestas_agente_${hoy}.csv`;
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      window.URL.revokeObjectURL(url);
    } catch (e) {
      console.error('No se pudo descargar el CSV:', e);
      setError('No se pudo generar el archivo CSV.');
    } finally {
      setDescargando(false);
    }
  };

  const etiquetaEmisor = (e) => (e === 'bot' ? 'Agente PQR' : e === 'asesor' ? 'Asesor' : e === 'sistema' ? 'Sistema' : 'Usuario');

  return (
    <div className="estadisticas-container">
      <div className="au-tarjeta">
        <div className="au-encabezado">
          <div>
            <h2 className="au-titulo">Auditoría</h2>
            <p className="au-subtitulo">Revisa las conversaciones y cómo respondió el agente a cada pregunta.</p>
          </div>
          <div className="au-herramientas">
            <label className="au-fecha">Desde
              <input type="date" value={desde} max={hasta || undefined} onChange={(e) => setDesde(e.target.value)} />
            </label>
            <label className="au-fecha">Hasta
              <input type="date" value={hasta} min={desde || undefined} onChange={(e) => setHasta(e.target.value)} />
            </label>
            <input
              type="text" className="au-buscar" placeholder="Buscar en toda la tabla..."
              value={busqueda} onChange={(e) => setBusqueda(e.target.value)}
            />
            <button type="button" className="au-btn au-btn-gris" onClick={cargar}>🔄 Recargar</button>
            <button type="button" className="au-btn au-btn-borde" onClick={descargarCsv} disabled={descargando}
              title="Descarga las respuestas del agente (sin conversaciones con asesores) para Excel">
              {descargando ? 'Generando...' : '⬇ Descargar CSV'}
            </button>
          </div>
        </div>

        <div className="au-pestanas" role="tablist">
          <button type="button" role="tab" aria-selected={pestana === 'conversaciones'}
            className={pestana === 'conversaciones' ? 'activa' : ''} onClick={() => setPestana('conversaciones')}>
            Conversaciones <span className="au-contador">{conversaciones.length}</span>
          </button>
          <button type="button" role="tab" aria-selected={pestana === 'respuestas'}
            className={pestana === 'respuestas' ? 'activa' : ''} onClick={() => setPestana('respuestas')}>
            Respuestas del agente <span className="au-contador">{respuestas.length}</span>
          </button>
        </div>

        {error && <div className="au-error">{error}</div>}

        {cargando ? (
          <p className="au-cargando">Cargando información...</p>
        ) : pestana === 'conversaciones' ? (
          <TablaDatos
            key="conv" columnas={COLUMNAS_CONVERSACIONES} filas={conversaciones} busqueda={busqueda}
            filaClave={(f) => f.id} vacio="No se encontraron conversaciones."
            acciones={(f) => (
              <button type="button" className="au-btn au-btn-solido au-btn-chico" onClick={() => abrirConversacion(f)}>Leer chat</button>
            )}
          />
        ) : (
          <TablaDatos
            key="resp" columnas={COLUMNAS_RESPUESTAS} filas={respuestas} busqueda={busqueda}
            filaClave={(f) => `${f.id_conversacion}-${f.turno}`} vacio="No hay respuestas del agente en este periodo."
            acciones={(f) => (
              <button type="button" className="au-btn au-btn-borde au-btn-chico" onClick={() => setDetalle(f)}>Ver detalle</button>
            )}
          />
        )}
      </div>

      {/* ---------- Modal: transcripción completa ---------- */}
      {sesionActiva && (
        <div className="modal-overlay au-overlay" onClick={() => setSesionActiva(null)}>
          <div className="modal-content au-modal" onClick={(e) => e.stopPropagation()}>
            <div className="au-modal-cab">
              <h3>Transcripción: {sesionActiva.nombre}</h3>
              <button type="button" onClick={() => setSesionActiva(null)} aria-label="Cerrar">✕</button>
            </div>
            <div className="au-modal-datos">
              <div><strong>Documento:</strong> {sesionActiva.documento} · <strong>Correo:</strong> {sesionActiva.correo} · <strong>Celular:</strong> {sesionActiva.celular}</div>
              <div><strong>Sede / Perfil:</strong> {sesionActiva.sede} ({sesionActiva.perfil}) · <strong>Duración:</strong> {sesionActiva.duracion_min} min</div>
            </div>
            <div className="au-chat">
              {transcripcion === null && <p className="au-cargando">Cargando transcripción...</p>}
              {transcripcion && transcripcion.length === 0 && <p className="au-cargando">Sin mensajes.</p>}
              {(transcripcion || []).map((m, i) => (
                <div key={i} className={`au-msg ${m.emisor}`}>
                  <div className="au-msg-quien">{etiquetaEmisor(m.emisor)}</div>
                  <div className="au-msg-texto">{m.contenido}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ---------- Modal: detalle de una respuesta del agente ---------- */}
      {detalle && (
        <div className="modal-overlay au-overlay" onClick={() => setDetalle(null)}>
          <div className="modal-content au-modal" onClick={(e) => e.stopPropagation()}>
            <div className="au-modal-cab">
              <h3>Detalle de la respuesta</h3>
              <button type="button" onClick={() => setDetalle(null)} aria-label="Cerrar">✕</button>
            </div>
            <div className="au-detalle">
              <div className="au-metricas">
                <div><span>Decisión</span>{chip(clasePorDecision(detalle.decision), ETIQUETA_DECISION[detalle.decision] || detalle.decision)}</div>
                <div><span>Similitud</span><strong>{fmtNum(detalle.confianza_pct, '%')}</strong></div>
                <div><span>Umbral</span><strong>{fmtNum(detalle.umbral_pct, '%')}</strong></div>
                <div><span>Margen</span><strong>{fmtNum(detalle.margen_pct)}</strong></div>
                <div><span>Tiempo</span><strong>{fmtNum(detalle.segundos_respuesta, ' s')}</strong></div>
              </div>
              <div className="au-bloque">
                <h4>Pregunta</h4>
                <p>{detalle.pregunta}</p>
                <small>{detalle.usuario} · {detalle.perfil} · {detalle.sede} · {detalle.fecha}</small>
              </div>
              <div className="au-bloque">
                <h4>Respuesta del agente</h4>
                <p>{detalle.respuesta}</p>
                {detalle.decision === 'bloqueada_umbral' && (
                  <small>Esta respuesta fue descartada: el usuario vio un mensaje ofreciendo hablar con un asesor.</small>
                )}
              </div>
              {detalle.fuente && (
                <div className="au-bloque">
                  <h4>Fuente utilizada</h4>
                  <a href={detalle.fuente} target="_blank" rel="noopener noreferrer">{detalle.fuente}</a>
                </div>
              )}
              <small>Conversación: {detalle.id_conversacion} (turno {detalle.turno})</small>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default AdminHistorial;
