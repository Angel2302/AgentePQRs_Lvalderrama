import React, { useState, useEffect, useCallback } from 'react';
import './PanelAtencion.css';
import { API_URL } from '../auth';

const API = `${API_URL}/api/v1/admin/atencion`;
const DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];

const PanelAtencion = () => {
  const [cfg, setCfg] = useState(null);
  const [ahora, setAhora] = useState(null);
  const [smtp, setSmtp] = useState(false);
  const [festivos, setFestivos] = useState('');
  const [msg, setMsg] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const [probando, setProbando] = useState(false);

  const aplicar = (j) => { setCfg(j.config); setAhora(j.ahora); setSmtp(j.smtp_configurado); setFestivos((j.config.festivos || []).join('\n')); };

  const cargar = useCallback(async () => {
    try {
      const r = await fetch(API);
      if (!r.ok) throw new Error();
      aplicar(await r.json());
    } catch (e) { setMsg({ t: 'error', x: 'No se pudo cargar la configuración.' }); }
  }, []);
  useEffect(() => { cargar(); }, [cargar]);

  if (!cfg) return <div className="at-sub">{msg ? msg.x : 'Cargando…'}</div>;

  const cambiarDia = (i, fn) => setCfg({ ...cfg, dias: { ...cfg.dias, [i]: fn(cfg.dias[i] || []) } });
  const setCorreo = (i, v) => { const c = [...(cfg.correos_aviso || [])]; c[i] = v; setCfg({ ...cfg, correos_aviso: c }); };

  const guardar = async () => {
    setGuardando(true); setMsg(null);
    try {
      const cuerpo = { ...cfg, festivos: festivos.split('\n').map(s => s.trim()).filter(Boolean), correos_aviso: (cfg.correos_aviso || []).map(s => (s || '').trim()).filter(Boolean) };
      const r = await fetch(API, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || 'No se pudo guardar.');
      aplicar(j); setMsg({ t: 'ok', x: 'Cambios guardados.' });
    } catch (e) { setMsg({ t: 'error', x: e.message }); } finally { setGuardando(false); }
  };

  const probar = async () => {
    setProbando(true); setMsg(null);
    try {
      const r = await fetch(`${API}/probar-correo`, { method: 'POST' });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || 'No se pudo enviar el correo de prueba.');
      setMsg({ t: 'ok', x: j.mensaje });
    } catch (e) { setMsg({ t: 'error', x: e.message }); } finally { setProbando(false); }
  };

  return (
    <div className="at-wrap">
      {msg && <div className={`at-msg ${msg.t}`}>{msg.x}</div>}

      <div className="at-sec">
        <h4>Horario de atención</h4>
        <p className="at-sub">Fuera de estas franjas, si alguien pide un asesor, su consulta se guarda y se responde por correo. Zona horaria: Colombia (UTC-5).</p>
        <label className="at-fila" style={{ marginBottom: 8 }}>
          <span className="at-sw"><input type="checkbox" checked={!!cfg.activo} onChange={e => setCfg({ ...cfg, activo: e.target.checked })} /><span /></span>
          <b style={{ fontSize: 13 }}>Aplicar el horario de atención</b>
        </label>
        <p className="at-sub" style={{ marginTop: 0 }}>Apagado, todas las solicitudes pasan a un asesor en vivo (útil para pruebas).</p>
        <div style={{ opacity: cfg.activo ? 1 : 0.55 }}>
          {DIAS.map((nombre, i) => {
            const fr = cfg.dias[i] || [];
            const abierto = fr.length > 0;
            return (
              <div className="at-dia" key={i}>
                <label className="at-fila"><span className="at-sw"><input type="checkbox" checked={abierto} onChange={e => cambiarDia(i, () => e.target.checked ? [['08:00', '12:00']] : [])} /><span /></span>{nombre}</label>
                <div className="at-franjas">
                  {!abierto && <span className="at-cerrado">Sin atención</span>}
                  {fr.map((f, j) => (
                    <span key={j} className="at-franjas">
                      <input type="time" value={f[0]} onChange={e => cambiarDia(i, a => a.map((x, k) => k === j ? [e.target.value, x[1]] : x))} aria-label={`${nombre} inicio`} /> a
                      <input type="time" value={f[1]} onChange={e => cambiarDia(i, a => a.map((x, k) => k === j ? [x[0], e.target.value] : x))} aria-label={`${nombre} cierre`} />
                      <button className="at-btn chico" onClick={() => cambiarDia(i, a => a.filter((_, k) => k !== j))} title="Quitar franja">Quitar</button>
                    </span>
                  ))}
                  {abierto && <button className="at-btn chico" onClick={() => cambiarDia(i, a => [...a, ['14:00', '18:00']])}>+ franja</button>}
                </div>
              </div>
            );
          })}
        </div>
        <label className="at-campo">Días festivos o de cierre (uno por línea, AAAA-MM-DD)
          <textarea style={{ minHeight: 64 }} value={festivos} onChange={e => setFestivos(e.target.value)} placeholder="2026-12-08" /></label>
        {ahora && <p className="at-sub" style={{ marginTop: 10 }}>Ahora mismo ({ahora.hora_local}): <span className={`at-pill ${ahora.en_horario ? 'ok' : 'bad'}`}>{ahora.en_horario ? 'Atendiendo' : 'Fuera de horario'}</span> {ahora.detalle}</p>}
      </div>

      <div className="at-sec">
        <h4>Correos que reciben el aviso</h4>
        <p className="at-sub">Cada consulta fuera de horario envía un aviso a estas direcciones. La segunda es opcional y sirve de respaldo.</p>
        <label className="at-campo">Correo principal<input type="email" value={(cfg.correos_aviso || [])[0] || ''} onChange={e => setCorreo(0, e.target.value)} placeholder="pqrs@ucundinamarca.edu.co" /></label>
        <label className="at-campo">Correo de respaldo (opcional)<input type="email" value={(cfg.correos_aviso || [])[1] || ''} onChange={e => setCorreo(1, e.target.value)} /></label>
      </div>

      <div className="at-sec">
        <h4>Correo desde el que se responde</h4>
        <p className="at-sub">Los usuarios recibirán la respuesta del asesor desde esta dirección y, si responden, el mensaje le llega a ella.</p>
        <label className="at-campo">Dirección de envío<input type="email" value={cfg.correo_remitente || ''} onChange={e => setCfg({ ...cfg, correo_remitente: e.target.value })} placeholder="pqrs@ucundinamarca.edu.co" /></label>
        <p className="at-sub" style={{ marginTop: 10 }}>Conexión de envío: <span className={`at-pill ${smtp ? 'ok' : 'warn'}`}>{smtp ? 'Configurada en el servidor' : 'Pendiente de credenciales en el servidor'}</span><br />La clave del correo no se escribe aquí: va en el archivo .env del servidor (SMTP_HOST, SMTP_USER, SMTP_PASSWORD).</p>
        <button className="at-btn" onClick={probar} disabled={probando}>{probando ? 'Enviando…' : 'Enviar correo de prueba'}</button>
        <span className="at-sub" style={{ marginLeft: 8 }}>Guarda los cambios antes de probar.</span>
      </div>

      <div className="at-sec">
        <h4>Mensaje al usuario fuera de horario</h4>
        <p className="at-sub">Esto verá en el chat cuando pida hablar con un asesor y nadie esté disponible.</p>
        <label className="at-campo">Texto<textarea value={cfg.mensaje_fuera || ''} onChange={e => setCfg({ ...cfg, mensaje_fuera: e.target.value })} maxLength={1000} /></label>
        <div className="at-prev"><header>Asistente PQR</header><div><p className="u">quiero hablar con un asesor</p><p className="b">{cfg.mensaje_fuera}</p></div></div>
      </div>

      <div className="at-acciones"><button className="at-btn solido" onClick={guardar} disabled={guardando}>{guardando ? 'Guardando…' : 'Guardar cambios'}</button></div>
    </div>
  );
};

export default PanelAtencion;
