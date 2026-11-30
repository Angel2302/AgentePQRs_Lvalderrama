import React, { useState, useEffect, useCallback } from 'react';
import './PanelFAQ.css';

import { API_URL } from '../auth';
// Mismo servidor que usa el resto del dashboard.
const API = `${API_URL}/api/v1/admin/faq`;

const VACIA = { id: null, pregunta: '', respuesta: '', activa: true };

const PanelFAQ = () => {
  const [items, setItems] = useState([]);
  const [limites, setLimites] = useState({ max_activas: 8, max_pregunta: 120, max_respuesta: 1500 });
  const [cargando, setCargando] = useState(true);
  const [guardando, setGuardando] = useState(false);
  const [editando, setEditando] = useState(null);       // null = lista | objeto = formulario
  const [confirmarId, setConfirmarId] = useState(null); // tarjeta pidiendo confirmación de borrado
  const [aviso, setAviso] = useState({ tipo: '', texto: '' });

  const mostrarAviso = (tipo, texto) => setAviso({ tipo, texto });

  const cargar = useCallback(async () => {
    try {
      const r = await fetch(API);
      if (!r.ok) throw new Error();
      const d = await r.json();
      setItems(d.preguntas || []);
      setLimites({ max_activas: d.max_activas, max_pregunta: d.max_pregunta, max_respuesta: d.max_respuesta });
    } catch {
      mostrarAviso('error', 'No se pudo cargar la lista. Verifica que el servidor esté en línea.');
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => { cargar(); }, [cargar]);

  // Envía una petición y traduce los errores del servidor a un mensaje legible.
  const llamar = async (url, metodo, cuerpo) => {
    const r = await fetch(url, {
      method: metodo,
      headers: { 'Content-Type': 'application/json' },
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    });
    if (!r.ok) {
      let detalle = 'No se pudo completar la acción.';
      try {
        const j = await r.json();
        if (typeof j.detail === 'string') detalle = j.detail;
      } catch { /* respuesta sin JSON */ }
      throw new Error(detalle);
    }
    return r.json();
  };

  const guardar = async (e) => {
    e.preventDefault();
    setGuardando(true);
    setAviso({ tipo: '', texto: '' });
    const cuerpo = {
      pregunta: editando.pregunta, respuesta: editando.respuesta, activa: editando.activa,
    };
    try {
      if (editando.id) await llamar(`${API}/${editando.id}`, 'PUT', cuerpo);
      else await llamar(API, 'POST', cuerpo);
      setEditando(null);
      await cargar();
      mostrarAviso('exito', 'Pregunta guardada. Ya aparece en el chat.');
    } catch (err) {
      mostrarAviso('error', err.message);
    } finally {
      setGuardando(false);
    }
  };

  const alternarActiva = async (p) => {
    setAviso({ tipo: '', texto: '' });
    try {
      await llamar(`${API}/${p.id}`, 'PUT', { pregunta: p.pregunta, respuesta: p.respuesta, activa: !p.activa });
      await cargar();
    } catch (err) {
      mostrarAviso('error', err.message);
    }
  };

  const eliminar = async (id) => {
    setAviso({ tipo: '', texto: '' });
    try {
      await llamar(`${API}/${id}`, 'DELETE');
      setConfirmarId(null);
      await cargar();
      mostrarAviso('exito', 'Pregunta eliminada.');
    } catch (err) {
      mostrarAviso('error', err.message);
      setConfirmarId(null);
      await cargar();
    }
  };

  const mover = async (indice, delta) => {
    const destino = indice + delta;
    if (destino < 0 || destino >= items.length) return;
    const nuevo = [...items];
    [nuevo[indice], nuevo[destino]] = [nuevo[destino], nuevo[indice]];
    setItems(nuevo); // se ve al instante; si el servidor falla, se recarga
    try {
      await llamar(`${API}/orden`, 'PUT', { ids: nuevo.map(i => i.id) });
    } catch (err) {
      mostrarAviso('error', err.message);
      await cargar();
    }
  };

  const activas = items.filter(i => i.activa).length;

  // ------------------------------------------------------------------ formulario
  if (editando) {
    const f = editando;
    const cambiar = (campo, valor) => setEditando({ ...f, [campo]: valor });
    return (
      <div className="faq-wrap">
        <h4 className="faq-titulo">{f.id ? 'Editar pregunta' : 'Nueva pregunta'}</h4>

        {aviso.texto && <div className={`config-alerta ${aviso.tipo}`}>{aviso.texto}</div>}

        <form onSubmit={guardar} className="faq-form">
          <label className="faq-campo">
            <span className="faq-etiqueta">
              Pregunta (lo que verá el usuario en el botón)
              <em>{f.pregunta.length}/{limites.max_pregunta}</em>
            </span>
            <input
              type="text"
              value={f.pregunta}
              maxLength={limites.max_pregunta}
              onChange={(e) => cambiar('pregunta', e.target.value)}
              placeholder="Ej.: ¿Cómo radico una petición, queja o reclamo?"
              required
              autoFocus
            />
          </label>

          <label className="faq-campo">
            <span className="faq-etiqueta">
              Respuesta oficial
              <em>{f.respuesta.length}/{limites.max_respuesta}</em>
            </span>
            <textarea
              value={f.respuesta}
              maxLength={limites.max_respuesta}
              onChange={(e) => cambiar('respuesta', e.target.value)}
              rows={9}
              placeholder="Escribe la respuesta tal como debe leerla el usuario. Puedes incluir enlaces (https://...) y separar párrafos con una línea en blanco."
              required
            />
            <span className="faq-ayuda">
              Esta respuesta se muestra tal cual, sin pasar por la inteligencia artificial.
              Verifica que esté vigente.
            </span>
          </label>

          <label className="faq-check">
            <input
              type="checkbox"
              checked={f.activa}
              onChange={(e) => cambiar('activa', e.target.checked)}
            />
            <span>Mostrar esta pregunta en el chat</span>
          </label>

          <div className="faq-acciones-form">
            <button
              type="button"
              className="faq-btn faq-btn-claro"
              onClick={() => { setEditando(null); setAviso({ tipo: '', texto: '' }); }}
              disabled={guardando}
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="faq-btn faq-btn-solido"
              disabled={guardando || !f.pregunta.trim() || !f.respuesta.trim()}
            >
              {guardando ? 'Guardando...' : 'Guardar'}
            </button>
          </div>
        </form>
      </div>
    );
  }

  // ------------------------------------------------------------------ lista
  return (
    <div className="faq-wrap">
      <p className="config-descripcion">
        Estas preguntas aparecen como botones en la pantalla principal del chat. Al pulsarlas, el usuario recibe
        la respuesta que escribas aquí, de forma inmediata y sin consultar a la inteligencia artificial.
      </p>

      {aviso.texto && <div className={`config-alerta ${aviso.tipo}`}>{aviso.texto}</div>}

      <div className="faq-barra">
        <span className="faq-contador">
          <strong>{activas}</strong> de {limites.max_activas} visibles en el chat
        </span>
        <button
          className="faq-btn faq-btn-solido"
          onClick={() => { setAviso({ tipo: '', texto: '' }); setEditando({ ...VACIA, activa: activas < limites.max_activas }); }}
        >
          + Nueva pregunta
        </button>
      </div>

      {cargando ? (
        <p className="faq-vacio">Cargando...</p>
      ) : items.length === 0 ? (
        <div className="faq-vacio">
          Aún no hay preguntas frecuentes.<br />
          Crea la primera con el botón “Nueva pregunta”.
        </div>
      ) : (
        <ul className="faq-lista">
          {items.map((p, i) => (
            <li key={p.id} className={`faq-item ${p.activa ? '' : 'inactiva'}`}>
              <div className="faq-orden">
                <button title="Subir" onClick={() => mover(i, -1)} disabled={i === 0}>▲</button>
                <button title="Bajar" onClick={() => mover(i, 1)} disabled={i === items.length - 1}>▼</button>
              </div>

              <div className="faq-contenido">
                <div className="faq-pregunta">{p.pregunta}</div>
                <div className="faq-respuesta">{p.respuesta}</div>

                {confirmarId === p.id ? (
                  <div className="faq-confirmar">
                    <span>¿Eliminar esta pregunta?</span>
                    <button className="faq-btn faq-btn-rojo" onClick={() => eliminar(p.id)}>Sí, eliminar</button>
                    <button className="faq-btn faq-btn-claro" onClick={() => setConfirmarId(null)}>No</button>
                  </div>
                ) : (
                  <div className="faq-fila-acciones">
                    <label className="faq-switch" title={p.activa ? 'Visible en el chat' : 'Oculta en el chat'}>
                      <input type="checkbox" checked={p.activa} onChange={() => alternarActiva(p)} />
                      <span className="faq-switch-pista" />
                      <span className="faq-switch-texto">{p.activa ? 'Visible' : 'Oculta'}</span>
                    </label>
                    <span className="faq-espacio" />
                    <button className="faq-btn faq-btn-borde" onClick={() => { setAviso({ tipo: '', texto: '' }); setEditando({ ...p }); }}>
                      Editar
                    </button>
                    <button className="faq-btn faq-btn-borde-rojo" onClick={() => setConfirmarId(p.id)}>
                      Eliminar
                    </button>
                  </div>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};

export default PanelFAQ;
