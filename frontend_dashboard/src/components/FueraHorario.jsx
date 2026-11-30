import React, { useState, useEffect, useCallback } from 'react';
import './FueraHorario.css';
import { API_URL } from '../auth';

const API = `${API_URL}/api/v1/admin/tickets`;
const TIPOS = [['Peticion', 'Petición'], ['Queja', 'Queja'], ['Reclamo', 'Reclamo'], ['Sugerencia', 'Sugerencia'], ['Felicitacion', 'Felicitación']];
const espera = (h) => (h < 1 ? 'menos de 1 h' : h < 48 ? `${Math.round(h)} h` : `${Math.round(h / 24)} días`);
const cuando = (iso) => new Date(iso).toLocaleString('es-CO', { dateStyle: 'short', timeStyle: 'short' });

// ------------------------------------------------------------------------------
// Ventana para leer la consulta y responderla por correo
// ------------------------------------------------------------------------------
function ModalConsulta({ id, onCerrar, onRespondida }) {
  const [t, setT] = useState(null);
  const [error, setError] = useState('');
  const [ok, setOk] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [para, setPara] = useState('');
  const [asunto, setAsunto] = useState('Respuesta a tu consulta - Universidad de Cundinamarca');
  const [respuesta, setRespuesta] = useState('');
  const [tipologia, setTipologia] = useState('Peticion');

  useEffect(() => {
    let vivo = true;
    fetch(`${API}/${id}`).then(async r => {
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || 'No se pudo abrir la consulta.');
      if (vivo) { setT(j); setPara(j.correo || ''); if (j.estado === 'resuelto') { setRespuesta(j.respuesta || ''); setAsunto(j.asunto || ''); } }
    }).catch(e => vivo && setError(e.message));
    return () => { vivo = false; };
  }, [id]);

  const enviar = async () => {
    setEnviando(true); setError('');
    try {
      const r = await fetch(`${API}/${id}/responder`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ respuesta, asunto, tipologia, para }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || 'No se pudo enviar la respuesta.');
      setOk(j.mensaje); onRespondida();
      setTimeout(onCerrar, 1400);
    } catch (e) { setError(e.message); } finally { setEnviando(false); }
  };

  const resuelto = t && t.estado === 'resuelto';
  return (
    <div className="fh-fondo" onMouseDown={e => { if (e.target === e.currentTarget) onCerrar(); }}>
      <div className="fh-modal" role="dialog" aria-label="Consulta fuera de horario">
        <header>
          <div><h3>Consulta fuera de horario</h3>{t && <p>Recibida {cuando(t.creado_en)} · {resuelto ? `respondida por ${t.respondido_por}` : `lleva ${espera(t.horas_espera)} esperando`}</p>}</div>
          <button className="fh-btn" onClick={onCerrar}>Cerrar</button>
        </header>
        {!t && !error && <div className="fh-vacio">Cargando…</div>}
        {t && (<>
          <div className="fh-ficha">
            <div><b>Nombre</b><span>{t.nombre}</span></div>
            <div><b>Perfil · Sede</b><span>{t.perfil} · {t.sede}</span></div>
            <div><b>Correo</b><span>{t.correo}</span></div>
            <div><b>Documento</b><span>{t.documento}</span></div>
            <div><b>Celular</b><span>{t.celular}</span></div>
          </div>
          <div><div className="fh-rotulo">Conversación con el agente</div>
            <div className="fh-conv">{t.conversacion.map((m, i) => <div key={i} className={`fh-msg ${m.emisor}`}>{m.contenido}</div>)}</div></div>
          <label className="fh-campo">Para<input value={para} onChange={e => setPara(e.target.value)} disabled={resuelto} /></label>
          <label className="fh-campo">Enviado desde<input value={t.remitente || 'Sin configurar: revisa Ajustes globales > Horario y correos'} disabled /></label>
          <label className="fh-campo">Asunto<input value={asunto} onChange={e => setAsunto(e.target.value)} disabled={resuelto} maxLength={200} /></label>
          <label className="fh-campo">Tu respuesta<textarea value={respuesta} onChange={e => setRespuesta(e.target.value)} disabled={resuelto} placeholder="Escribe la respuesta que recibirá el usuario por correo" /></label>
          {!resuelto && <label className="fh-campo">Clasificación del caso<select value={tipologia} onChange={e => setTipologia(e.target.value)}>{TIPOS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select></label>}
        </>)}
        {error && <div className="fh-error">{error}</div>}
        {ok && <div className="fh-ok">{ok}</div>}
        {t && !resuelto && <div className="fh-acciones"><button className="fh-btn" onClick={onCerrar}>Cancelar</button><button className="fh-btn solido" onClick={enviar} disabled={enviando || respuesta.trim().length < 10}>{enviando ? 'Enviando…' : 'Enviar respuesta y cerrar caso'}</button></div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------
// Lista de consultas (columna izquierda del Centro de Atención)
// ------------------------------------------------------------------------------
export default function FueraHorario({ onCambio }) {
  const [estado, setEstado] = useState('abierto');
  const [lista, setLista] = useState([]);
  const [abierta, setAbierta] = useState(null);
  const [error, setError] = useState('');

  const cargar = useCallback(async () => {
    try {
      const r = await fetch(`${API}?estado=${estado}`);
      if (!r.ok) throw new Error();
      setLista(await r.json()); setError('');
    } catch (e) { setError('No se pudo cargar la lista.'); }
  }, [estado]);

  useEffect(() => { cargar(); const t = setInterval(cargar, 15000); return () => clearInterval(t); }, [cargar]);

  return (
    <>
      <div className="fh-aviso">Consultas recibidas cuando no había asesores. Se responden por correo.</div>
      <div className="fh-filtro">
        <button className={estado === 'abierto' ? 'activo' : ''} onClick={() => setEstado('abierto')}>Sin responder</button>
        <button className={estado === 'resuelto' ? 'activo' : ''} onClick={() => setEstado('resuelto')}>Respondidas</button>
      </div>
      <div style={{ overflowY: 'auto', flex: 1 }}>
        {error && <div className="fh-vacio">{error}</div>}
        {!error && lista.length === 0 && <div className="fh-vacio">{estado === 'abierto' ? 'No hay consultas pendientes.' : 'Aún no hay consultas respondidas.'}</div>}
        {lista.map(t => (
          <div key={t.id} className="fh-item" onClick={() => setAbierta(t.id)}>
            <div className="fh-l1"><span>{t.nombre}</span><span className={`fh-pill ${t.estado === 'resuelto' ? 'ok' : 'bad'}`}>{t.estado === 'resuelto' ? 'Respondida' : 'Sin responder'}</span></div>
            <div className="fh-l2">{t.resumen.replace('Consultas del usuario:\n- ', '').split('\n')[0]}</div>
            <div className="fh-l2">{t.sede} · {cuando(t.creado_en)}{t.estado !== 'resuelto' ? ` · espera ${espera(t.horas_espera)}` : ''}</div>
          </div>
        ))}
      </div>
      {abierta && <ModalConsulta id={abierta} onCerrar={() => setAbierta(null)} onRespondida={() => { cargar(); onCambio && onCambio(); }} />}
    </>
  );
}
