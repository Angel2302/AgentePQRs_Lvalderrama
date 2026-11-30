import React, { useState, useEffect, useCallback } from 'react';
import './PanelUsuarios.css';
import { API_URL, getUsuario } from '../auth';

const API = `${API_URL}/api/v1/admin/usuarios`;
const ROLES = [
  { valor: 'asesor', texto: 'Asesor (solo Centro de Atención)' },
  { valor: 'administrador', texto: 'Administrador (todo, sin gestionar usuarios)' },
  { valor: 'superadmin', texto: 'Superadministrador (todo)' },
];
const NOMBRE_ROL = { asesor: 'Asesor', administrador: 'Administrador', superadmin: 'Superadministrador' };
const fechaCorta = (iso) => (iso ? new Date(iso).toLocaleString('es-CO', { dateStyle: 'short', timeStyle: 'short' }) : 'Nunca');

const PanelUsuarios = () => {
  const yo = getUsuario();
  const [usuarios, setUsuarios] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [msg, setMsg] = useState(null);
  const [formAbierto, setFormAbierto] = useState(false);
  const [form, setForm] = useState({ nombre: '', correo: '', rol: 'asesor', password: '' });
  const [guardando, setGuardando] = useState(false);
  const [restableciendo, setRestableciendo] = useState(null);   // id del usuario
  const [nuevaClave, setNuevaClave] = useState('');

  const avisar = (tipo, texto) => setMsg({ tipo, texto });

  const cargar = useCallback(async () => {
    try {
      const res = await fetch(API);
      if (res.ok) setUsuarios(await res.json());
      else avisar('error', 'No se pudo cargar la lista de usuarios.');
    } catch (e) {
      avisar('error', 'No hay conexión con el servidor.');
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => { cargar(); }, [cargar]);

  const llamar = async (url, metodo, cuerpo, exito) => {
    try {
      const res = await fetch(url, {
        method: metodo,
        headers: { 'Content-Type': 'application/json' },
        body: cuerpo ? JSON.stringify(cuerpo) : undefined,
      });
      const datos = await res.json().catch(() => ({}));
      if (!res.ok) { avisar('error', datos.detail || 'No se pudo completar la acción.'); return false; }
      avisar('ok', exito);
      await cargar();
      return true;
    } catch (e) {
      avisar('error', 'No hay conexión con el servidor.');
      return false;
    }
  };

  const crear = async (e) => {
    e.preventDefault();
    setGuardando(true);
    const ok = await llamar(API, 'POST', form, 'Usuario creado. Deberá cambiar la contraseña al ingresar.');
    setGuardando(false);
    if (ok) { setForm({ nombre: '', correo: '', rol: 'asesor', password: '' }); setFormAbierto(false); }
  };

  const cambiarRol = (u, rol) => llamar(`${API}/${u.id}`, 'PUT', { rol }, 'Rol actualizado.');
  const alternarActivo = (u) =>
    llamar(`${API}/${u.id}`, 'PUT', { activo: !u.activo }, u.activo ? 'Usuario desactivado.' : 'Usuario activado.');
  const restablecer = async (u) => {
    const ok = await llamar(`${API}/${u.id}/restablecer`, 'POST', { password: nuevaClave },
      'Contraseña restablecida. Deberá cambiarla al ingresar.');
    if (ok) { setRestableciendo(null); setNuevaClave(''); }
  };

  return (
    <div className="us-wrap">
      <p className="us-desc">
        Aquí se crean las personas que pueden entrar a la consola. Al crear un usuario defines una contraseña
        inicial; en su primer ingreso la persona deberá elegir una propia.
      </p>

      {msg && <div className={`us-msg ${msg.tipo}`}>{msg.texto}</div>}

      <div className="us-barra">
        <span className="us-contador">{usuarios.length} usuario(s)</span>
        {!formAbierto && (
          <button className="us-btn us-btn-solido" onClick={() => { setFormAbierto(true); setMsg(null); }}>Nuevo usuario</button>
        )}
      </div>

      {formAbierto && (
        <form className="us-form" onSubmit={crear}>
          <h4>Nuevo usuario</h4>
          <div className="us-campo">
            <label htmlFor="us-nombre">Nombre completo</label>
            <input id="us-nombre" value={form.nombre} onChange={(e) => setForm({ ...form, nombre: e.target.value })} required minLength={2} />
          </div>
          <div className="us-campo">
            <label htmlFor="us-correo">Correo institucional</label>
            <input id="us-correo" type="email" value={form.correo} onChange={(e) => setForm({ ...form, correo: e.target.value })} required />
          </div>
          <div className="us-campo">
            <label htmlFor="us-rol">Rol</label>
            <select id="us-rol" value={form.rol} onChange={(e) => setForm({ ...form, rol: e.target.value })}>
              {ROLES.map((r) => <option key={r.valor} value={r.valor}>{r.texto}</option>)}
            </select>
          </div>
          <div className="us-campo">
            <label htmlFor="us-pass">Contraseña inicial</label>
            <input id="us-pass" type="text" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required minLength={8} autoComplete="off" />
            <p className="us-nota">Mínimo 8 caracteres, con mayúsculas, minúsculas y un número. Entrégala a la persona por un medio seguro.</p>
          </div>
          <div className="us-acciones">
            <button type="button" className="us-btn us-btn-borde" onClick={() => setFormAbierto(false)}>Cancelar</button>
            <button type="submit" className="us-btn us-btn-solido" disabled={guardando}>{guardando ? 'Creando…' : 'Crear usuario'}</button>
          </div>
        </form>
      )}

      {cargando ? (
        <p className="us-nota">Cargando…</p>
      ) : (
        <div className="us-lista">
          {usuarios.map((u) => {
            const soyYo = yo && yo.id === u.id;
            return (
              <div key={u.id} className={`us-item ${u.activo ? '' : 'inactivo'}`}>
                <div className="us-item-cab">
                  <div>
                    <div className="us-nombre">{u.nombre}{soyYo ? ' (tú)' : ''}</div>
                    <div className="us-correo">{u.correo}</div>
                  </div>
                  <span className={`us-chip ${u.activo ? u.rol : 'inactivo'}`}>{u.activo ? NOMBRE_ROL[u.rol] : 'Desactivado'}</span>
                </div>
                <div className="us-meta">
                  Último ingreso: {fechaCorta(u.ultimo_acceso)}{u.debe_cambiar_password ? ' · Pendiente de crear su contraseña' : ''}
                </div>
                <div className="us-fila-rol">
                  <select value={u.rol} disabled={soyYo} onChange={(e) => cambiarRol(u, e.target.value)} aria-label="Rol">
                    {ROLES.map((r) => <option key={r.valor} value={r.valor}>{NOMBRE_ROL[r.valor]}</option>)}
                  </select>
                  <button className="us-btn us-btn-borde us-btn-chico" onClick={() => { setRestableciendo(restableciendo === u.id ? null : u.id); setNuevaClave(''); }}>
                    Restablecer contraseña
                  </button>
                  {!soyYo && (
                    <button className={`us-btn us-btn-chico ${u.activo ? 'us-btn-rojo' : 'us-btn-borde'}`} onClick={() => alternarActivo(u)}>
                      {u.activo ? 'Desactivar' : 'Activar'}
                    </button>
                  )}
                </div>
                {restableciendo === u.id && (
                  <div className="us-restablecer">
                    <input type="text" placeholder="Contraseña temporal nueva" value={nuevaClave} onChange={(e) => setNuevaClave(e.target.value)} autoComplete="off" />
                    <button className="us-btn us-btn-solido us-btn-chico" disabled={nuevaClave.length < 8} onClick={() => restablecer(u)}>Guardar</button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default PanelUsuarios;
