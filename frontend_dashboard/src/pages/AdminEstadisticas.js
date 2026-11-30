// ==============================================================================
// Estadísticas - Agente PQR
// Cinco módulos: Resumen, Calidad del agente, Público y PQRSD, Operación, Informe.
// Todos los números vienen de GET /api/v1/admin/estadisticas (una sola consulta por periodo).
// ==============================================================================
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import '../Estadisticas.css';
import { API_URL, getToken } from '../auth';

const API = `${API_URL}/api/v1/admin/estadisticas`;
const C = { c1: '#1b4d3e', c2: '#2f7fb5', c3: '#d98324', c4: '#8a5bb0', c5: '#b9c4bf' };
const TIPOS = [['Peticion', 'Petición', C.c2], ['Queja', 'Queja', C.c3], ['Reclamo', 'Reclamo', C.c4], ['Sugerencia', 'Sugerencia', C.c1], ['Felicitacion', 'Felicitación', C.c5]];
const NIVEL = { ok: 'Bien', warn: 'Revisar', bad: 'Atender', info: 'Dato' };
const fmt = (v, d = 1) => (v === null || v === undefined ? '—' : Number(v).toLocaleString('es-CO', { maximumFractionDigits: d }));
const iso = (d) => { const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000); return z.toISOString().slice(0, 10); };
const restarDias = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };

function Delta({ actual, previo, unidad = '%', invertir = false }) {
  if (previo === null || previo === undefined || actual === null || actual === undefined) return null;
  const d = Math.round((actual - previo) * 10) / 10;
  if (d === 0) return <span>igual que el periodo anterior</span>;
  const bien = invertir ? d < 0 : d > 0;
  return <span><span className={bien ? 'es-up' : 'es-down'}>{d > 0 ? '+' : '−'}{fmt(Math.abs(d))}{unidad === '%' ? ' pts' : ' ' + unidad}</span> frente al periodo anterior</span>;
}

function Kpi({ t, n, d }) {
  return <div className="es-kpi"><div className="t">{t}</div><div className="n">{n}</div><div className="d">{d}</div></div>;
}

function Barras({ filas, color = C.c1, total }) {
  const max = Math.max(1, ...filas.map(f => f.value));
  if (!filas.length) return <div className="es-vacio">Sin datos en el periodo.</div>;
  return filas.map(f => (
    <div className="es-hb" key={f.name}>
      <span>{f.name}</span>
      <div className="pista"><span style={{ width: `${f.value / max * 100}%`, background: f.color || color }} /></div>
      <span className="v">{f.value}{total ? ` · ${fmt(f.value / total * 100, 0)}%` : ''}</span>
    </div>
  ));
}

function Tendencia({ datos }) {
  const W = 640, H = 150, p = 28;
  const max = Math.max(5, ...datos.map(d => d.total)) * 1.1;
  const x = (i) => p + (datos.length === 1 ? 0 : i * (W - p * 2) / (datos.length - 1));
  const y = (n) => H - p - (n / max) * (H - p * 2);
  const pts = datos.map((d, i) => `${x(i)},${y(d.total)}`).join(' ');
  const marcas = [0, Math.round(max / 2), Math.round(max)];
  const ult = datos.length - 1;
  const paso = datos.length > 1 ? (W - p * 2) / (datos.length - 1) : 10;
  return (
    <svg viewBox={`0 0 ${W} ${H + 8}`} width="100%" role="img" aria-label="Conversaciones por día">
      {datos.map((d, i) => d.finde ? <rect key={i} x={x(i) - paso / 2} y={p - 8} width={paso} height={H - p * 2 + 8} fill="#eef2f0" /> : null)}
      {marcas.map(t => (<g key={t}><line x1={p} x2={W - p} y1={y(t)} y2={y(t)} stroke="#dfe5e2" /><text x={p - 6} y={y(t) + 4} fontSize="10" textAnchor="end" fill="#5d6b66">{t}</text></g>))}
      <polyline points={pts} fill="none" stroke={C.c1} strokeWidth="2" />
      {datos.length > 0 && <>
        <circle cx={x(ult)} cy={y(datos[ult].total)} r="4" fill={C.c1} stroke="#fff" strokeWidth="2" />
        <text x={x(ult)} y={y(datos[ult].total) - 9} fontSize="11" textAnchor="end" fill="#1c2a26" fontWeight="600">{datos[ult].total}</text>
        <text x={p} y={H + 6} fontSize="10" fill="#5d6b66">{datos[0].fecha}</text>
        <text x={W - p} y={H + 6} fontSize="10" textAnchor="end" fill="#5d6b66">{datos[ult].fecha}</text>
      </>}
    </svg>
  );
}

function Horas({ datos }) {
  const max = Math.max(1, ...datos.map(h => h.dentro + h.fuera));
  return (
    <>
      <div className="es-horas">
        {datos.map(h => (
          <div key={h.hora} title={`${h.hora}:00 · ${h.dentro + h.fuera} conversaciones`}>
            <span style={{ height: `${h.fuera / max * 100}%`, background: C.c3, borderRadius: '3px 3px 0 0' }} />
            <span style={{ height: `${h.dentro / max * 100}%`, background: C.c1, borderRadius: h.fuera ? 0 : '3px 3px 0 0' }} />
          </div>
        ))}
      </div>
      <div className="es-eje">{datos.map(h => <span key={h.hora}>{h.hora % 3 === 0 ? h.hora : ''}</span>)}</div>
      <div className="es-ley">
        <span><i style={{ background: C.c1 }} />Dentro del horario de atención</span>
        <span><i style={{ background: C.c3 }} />Fuera de horario</span>
      </div>
    </>
  );
}

const Tabla = ({ cols, filas }) => (
  <div className="es-tabla"><table>
    <thead><tr>{cols.map(c => <th key={c.k} className={c.num ? 'num' : ''}>{c.t}</th>)}</tr></thead>
    <tbody>{filas.map((f, i) => <tr key={i}>{cols.map(c => <td key={c.k} className={c.num ? 'num' : ''}>{c.r ? c.r(f) : f[c.k]}</td>)}</tr>)}</tbody>
  </table></div>
);

// ------------------------------------------------------------------------------
export default function AdminEstadisticas() {
  const [rango, setRango] = useState('7');       // '1' | '7' | '30' | 'rango'
  const [desde, setDesde] = useState(restarDias(6));
  const [hasta, setHasta] = useState(iso(new Date()));
  const [datos, setDatos] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState('');
  const [modulo, setModulo] = useState('resumen');
  const [filtroPerfil, setFiltroPerfil] = useState('Todos');
  const [filtroEstado, setFiltroEstado] = useState('Todos');
  const [descargando, setDescargando] = useState(false);

  const cargar = useCallback(async (d, h) => {
    setCargando(true); setError('');
    try {
      const res = await fetch(`${API}?desde=${d}&hasta=${h}`);
      const j = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(j.detail || 'No se pudieron cargar las estadísticas.');
      setDatos(j);
    } catch (e) { setError(e.message); } finally { setCargando(false); }
  }, []);

  useEffect(() => { cargar(desde, hasta); /* eslint-disable-next-line */ }, []);

  const elegir = (r) => {
    setRango(r);
    if (r === 'rango') return;
    const d = restarDias(Number(r) - 1), h = iso(new Date());
    setDesde(d); setHasta(h); cargar(d, h);
  };

  const descargarCSV = async () => {
    setDescargando(true);
    try {
      const res = await fetch(`${API}/exportar?desde=${desde}&hasta=${hasta}`, { headers: { Authorization: `Bearer ${getToken()}` } });
      if (!res.ok) throw new Error();
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url; a.download = `estadisticas_pqr_${desde}_${hasta}.csv`;
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (e) { setError('No se pudo descargar el CSV.'); } finally { setDescargando(false); }
  };

  // Datos del módulo "Público": se agrupan en el navegador desde el cubo, para filtrar sin volver al servidor
  const pub = useMemo(() => {
    if (!datos) return null;
    const cubo = datos.publico.cubo.filter(c => filtroPerfil === 'Todos' || c.perfil === filtroPerfil);
    const suma = (campo) => { const m = {}; cubo.forEach(c => { m[c[campo]] = (m[c[campo]] || 0) + c.n; }); return Object.entries(m).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value); };
    const cruce = {};
    cubo.filter(c => c.tipologia).forEach(c => { cruce[c.sede] = cruce[c.sede] || { name: c.sede }; cruce[c.sede][c.tipologia] = (cruce[c.sede][c.tipologia] || 0) + c.n; });
    return { sede: suma('sede'), tipologia: cubo.filter(c => c.tipologia), cruce: Object.values(cruce) };
  }, [datos, filtroPerfil]);

  const titulos = {
    resumen: ['Resumen ejecutivo', 'Qué pasó en el periodo y qué requiere atención.'],
    calidad: ['Calidad del agente', 'Qué responde bien, qué no sabe y qué conviene agregar a la base de conocimiento.'],
    publico: ['Público y PQRSD', 'Quién escribe, desde dónde y con qué tipo de caso.'],
    operacion: ['Operación y tiempos', 'Cuánto tarda la atención y cómo se reparte entre asesores.'],
    informe: ['Informe imprimible', 'Informe de gestión del periodo, listo para imprimir o guardar como PDF.'],
  };
  const k = datos?.kpis, kp = datos?.anterior, tieneAnt = kp && kp.conversaciones > 0;

  const vista = () => {
    if (cargando && !datos) return <div className="es-cargando">Generando reportes…</div>;
    if (!datos) return null;
    if (k.conversaciones === 0 && modulo !== 'informe') return <div className="es-card"><div className="es-vacio">No hay conversaciones en este periodo. Prueba con un rango más amplio.</div></div>;

    if (modulo === 'resumen') return (<>
      <div className="es-kpis">
        <Kpi t="Conversaciones" n={k.conversaciones} d={tieneAnt ? <Delta actual={k.conversaciones} previo={kp.conversaciones} unidad="" /> : 'sin periodo anterior para comparar'} />
        <Kpi t="Resueltas solo por el agente" n={`${fmt(k.pct_resueltas)}%`} d={<>{k.resueltas_agente} de {k.conversaciones}{tieneAnt && <> · <Delta actual={k.pct_resueltas} previo={kp.pct_resueltas} /></>}</>} />
        <Kpi t="Atendidas por un asesor" n={`${fmt(k.pct_asesor)}%`} d={`${k.atendidas_asesor} en vivo`} />
        <Kpi t="Recibidas fuera de horario" n={k.fuera_horario} d={k.fuera_pendientes ? `${k.fuera_pendientes} sin responder · la más antigua: ${fmt(k.fuera_mas_antigua_h, 0)} h` : 'ninguna pendiente'} />
        <Kpi t="Espera media por un asesor" n={k.espera_media_min === null ? '—' : `${fmt(k.espera_media_min)} min`} d={tieneAnt && kp.espera_media_min !== null ? <Delta actual={k.espera_media_min} previo={kp.espera_media_min} unidad="min" invertir /> : 'sin dato comparable'} />
      </div>
      <div className="es-card" style={{ marginBottom: 12 }}>
        <h3>Análisis de la operación</h3>
        <p className="es-sub">Redactado automáticamente con las cifras del periodo. Cada frase sale de un dato verificable.</p>
        <ul className="es-hallazgos">{datos.hallazgos.map((h, i) => <li key={i}><span className={`es-pill ${h.nivel}`}>{NIVEL[h.nivel]}</span><span>{h.texto}</span></li>)}</ul>
      </div>
      <div className="es-grid">
        <div className="es-card"><h3>Conversaciones por día</h3><p className="es-sub">Las franjas grises son sábados y domingos.</p><Tendencia datos={datos.tendencia} /></div>
        <div className="es-card"><h3>Cuándo escribe la gente</h3><p className="es-sub">Conversaciones por hora del día, en el periodo.</p><Horas datos={datos.por_hora} /></div>
      </div>
    </>);

    if (modulo === 'calidad') { const q = datos.calidad; return (<>
      <div className="es-kpis">
        <Kpi t="Respondidas con fuentes" n={`${fmt(q.pct_respondidas)}%`} d={`${q.decisiones[0].value} de ${q.total_respuestas} respuestas`} />
        <Kpi t="Sin información en la base" n={`${fmt(q.pct_sin_info)}%`} d="El agente se abstuvo, como debe" />
        <Kpi t="Umbral de confianza actual" n={q.umbral_actual ?? '—'} d="Se cambia en Ajustes globales" />
        <Kpi t="Conversaciones con insistencia" n={q.insistencia} d="El usuario repitió la pregunta" />
      </div>
      <div className="es-grid">
        <div className="es-card"><h3>Qué pasó con cada pregunta</h3><p className="es-sub">Decisión que tomó el agente.</p>
          <Barras filas={q.decisiones.map((d, i) => ({ ...d, color: [C.c1, C.c3, C.c2, C.c5][i] }))} /></div>
        <div className="es-card"><h3>Qué no supo responder</h3><p className="es-sub">Temas repetidos sin respuesta. Es la lista de trabajo para mejorar la base.</p>
          {q.sin_respuesta.length ? <Tabla cols={[{ k: 'tema', t: 'Tema' }, { k: 'veces', t: 'Veces', num: true }, { k: 'causa', t: 'Causa probable', r: f => <span className="es-pill neutro">{f.causa}</span> }]} filas={q.sin_respuesta} /> : <div className="es-vacio">El agente respondió todo lo que se le preguntó.</div>}</div>
      </div>
      <div className="es-card"><h3>Temas más consultados</h3><p className="es-sub">Agrupados por palabras clave. Los más repetidos son candidatos a pregunta frecuente fija.</p><Barras filas={q.temas_frecuentes} color={C.c2} /></div>
    </>); }

    if (modulo === 'publico') {
      const perfiles = datos.publico.perfil.map(p => p.name);
      const totalPerfil = datos.publico.perfil.reduce((a, b) => a + b.value, 0);
      return (<>
        <div className="es-filtros"><span>Filtrar por perfil:</span>
          {['Todos', ...perfiles].map(p => <button key={p} className={`es-chip ${filtroPerfil === p ? 'activo' : ''}`} onClick={() => setFiltroPerfil(p)}>{p}</button>)}</div>
        <div className="es-grid">
          <div className="es-card"><h3>Por perfil</h3><p className="es-sub">Porcentaje sobre el total.</p><Barras filas={datos.publico.perfil} total={totalPerfil} /></div>
          <div className="es-card"><h3>Por sede</h3><p className="es-sub">{filtroPerfil === 'Todos' ? 'Dónde está el público que escribe.' : `Solo perfil ${filtroPerfil}.`}</p><Barras filas={pub.sede} color={C.c2} /></div>
        </div>
        <div className="es-card"><h3>Tipo de caso por sede</h3><p className="es-sub">Solo casos cerrados por un asesor y clasificados.</p>
          {pub.cruce.length === 0 ? <div className="es-vacio">Aún no hay casos clasificados en este periodo.</div> :
            pub.cruce.map(r => { const tot = TIPOS.reduce((a, t) => a + (r[t[0]] || 0), 0); const mx = Math.max(...pub.cruce.map(x => TIPOS.reduce((a, t) => a + (x[t[0]] || 0), 0))); return (
              <div className="es-hb" key={r.name}><span>{r.name}</span>
                <div className="pista" style={{ height: 18 }}>{TIPOS.map(t => r[t[0]] ? <span key={t[0]} title={`${t[1]}: ${r[t[0]]}`} style={{ width: `${r[t[0]] / mx * 100}%`, background: t[2] }} /> : null)}</div>
                <span className="v">{tot}</span></div>); })}
          <div className="es-ley">{TIPOS.map(t => <span key={t[0]}><i style={{ background: t[2] }} />{t[1]}</span>)}</div></div>
      </>);
    }

    if (modulo === 'operacion') {
      const estados = datos.operacion.estados.filter(e => filtroEstado === 'Todos' || e.name.toLowerCase().includes(filtroEstado.toLowerCase()));
      const filtros = ['Todos', 'Resuelta', 'Cerrada', 'Fuera de horario', 'En cola'];
      return (<>
        <div className="es-kpis">
          <Kpi t="Espera hasta que un asesor toma el caso" n={k.espera_media_min === null ? '—' : `${fmt(k.espera_media_min)} min`} d={k.espera_mediana_min === null ? 'sin casos atendidos en vivo' : `Mediana ${fmt(k.espera_mediana_min)} min · peor caso ${fmt(k.espera_max_min)} min`} />
          <Kpi t="Duración de la atención en vivo" n={k.duracion_media_min === null ? '—' : `${fmt(k.duracion_media_min)} min`} d="Promedio por caso cerrado" />
          <Kpi t="Respuesta a consultas fuera de horario" n={k.respuesta_fuera_h === null ? '—' : `${fmt(k.respuesta_fuera_h)} h`} d={`${k.fuera_respondidas} de ${k.fuera_horario} respondidas`} />
          <Kpi t="Fuera de horario sin responder" n={k.fuera_pendientes} d={k.fuera_pendientes ? `la más antigua: ${fmt(k.fuera_mas_antigua_h, 0)} h` : 'todo al día'} />
        </div>
        <div className="es-grid">
          <div className="es-card"><h3>Estado de los casos</h3><p className="es-sub">Filtra para ver una parte.</p>
            <div className="es-filtros">{filtros.map(f => <button key={f} className={`es-chip ${filtroEstado === f ? 'activo' : ''}`} onClick={() => setFiltroEstado(f)}>{f === 'Resuelta' ? 'Por el agente' : f}</button>)}</div>
            <Barras filas={estados.map((e, i) => ({ ...e, color: [C.c1, C.c2, C.c3, C.c4, C.c5][i % 5] }))} /></div>
          <div className="es-card"><h3>Carga por asesor</h3><p className="es-sub">Para repartir turnos, no para evaluar personas.</p>
            {datos.operacion.asesores.length ? <Tabla cols={[{ k: 'nombre', t: 'Asesor' }, { k: 'casos', t: 'Casos', num: true }, { k: 'e', t: 'Espera media', num: true, r: f => f.espera_media_min === null ? '—' : `${fmt(f.espera_media_min)} min` }, { k: 'd', t: 'Duración', num: true, r: f => f.duracion_media_min === null ? '—' : `${fmt(f.duracion_media_min)} min` }]} filas={datos.operacion.asesores} /> : <div className="es-vacio">Aún no hay casos atendidos por asesores en este periodo.</div>}</div>
        </div>
      </>);
    }

    const inf = datos.informe;
    return (<>
      <div className="es-barra-informe"><button className="es-btn solido" onClick={() => window.print()}>Imprimir o guardar como PDF</button></div>
      <div className="es-informe">
        <p style={{ margin: 0, color: '#555', fontSize: 12 }}>Universidad de Cundinamarca · Agente PQR</p>
        <h2>{inf.titulo}</h2>
        <h4>1. Resumen</h4><p>{inf.resumen}</p>
        <h4>2. Hallazgos</h4><ul>{inf.hallazgos.map((t, i) => <li key={i}>{t}</li>)}</ul>
        <h4>3. Indicadores</h4>
        <table><tbody>
          <tr><td>Conversaciones</td><td className="num">{k.conversaciones}</td></tr>
          <tr><td>Resueltas solo por el agente</td><td className="num">{fmt(k.pct_resueltas)}%</td></tr>
          <tr><td>Atendidas por un asesor en vivo</td><td className="num">{k.atendidas_asesor}</td></tr>
          <tr><td>Recibidas fuera de horario</td><td className="num">{k.fuera_horario}</td></tr>
          <tr><td>Espera media por un asesor</td><td className="num">{k.espera_media_min === null ? '—' : `${fmt(k.espera_media_min)} min`}</td></tr>
          <tr><td>Duración media de atención en vivo</td><td className="num">{k.duracion_media_min === null ? '—' : `${fmt(k.duracion_media_min)} min`}</td></tr>
          <tr><td>Respuesta media a consultas fuera de horario</td><td className="num">{k.respuesta_fuera_h === null ? '—' : `${fmt(k.respuesta_fuera_h)} h`}</td></tr>
          <tr><td>Consultas fuera de horario sin responder</td><td className="num">{k.fuera_pendientes}</td></tr>
        </tbody></table>
        <h4>4. Recomendaciones</h4><ul>{inf.recomendaciones.map((t, i) => <li key={i}>{t}</li>)}</ul>
        <p className="pie">Generado automáticamente a partir de los registros del sistema. Todas las cifras provienen de la base de datos del agente.</p>
      </div>
    </>);
  };

  return (
    <div className="es-root">
      <nav className="es-lateral no-print" aria-label="Módulos">
        <h5>Módulos analíticos</h5>
        {Object.keys(titulos).map(m => <button key={m} className={`es-nav ${modulo === m ? 'activo' : ''}`} onClick={() => setModulo(m)}>{titulos[m][0]}</button>)}
        <div className="es-pie">
          <button className="es-btn" onClick={descargarCSV} disabled={descargando}>{descargando ? 'Preparando…' : 'Descargar base (CSV)'}</button>
          <small>Una fila por conversación, sin datos personales, lista para Excel.</small>
        </div>
      </nav>
      <div className="es-main">
        <div className="es-cab">
          <div><h2>{titulos[modulo][0]}</h2><p>{titulos[modulo][1]}</p></div>
          <div className="es-periodo no-print">
            {[['1', 'Hoy'], ['7', '7 días'], ['30', '30 días'], ['rango', 'Rango…']].map(([v, t]) => <button key={v} className={`es-chip ${rango === v ? 'activo' : ''}`} onClick={() => elegir(v)}>{t}</button>)}
            {rango === 'rango' && <span className="es-fechas"><input type="date" value={desde} max={hasta} onChange={e => setDesde(e.target.value)} aria-label="Desde" /> a <input type="date" value={hasta} min={desde} onChange={e => setHasta(e.target.value)} aria-label="Hasta" /><button className="es-btn" onClick={() => cargar(desde, hasta)}>Aplicar</button></span>}
          </div>
        </div>
        {error && <div className="es-error">{error}</div>}
        {vista()}
      </div>
    </div>
  );
}
