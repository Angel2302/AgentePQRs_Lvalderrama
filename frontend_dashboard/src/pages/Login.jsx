import React, { useState } from 'react';
import '../Login.css';
import { API_URL, guardarSesion, actualizarUsuario, getUsuario, cerrarSesion, leerAviso } from '../auth';

const Campo = ({ id, etiqueta, valor, onChange, tipo = 'text', autoComplete, mostrable }) => {
  const [ver, setVer] = useState(false);
  return (
    <div className="lg-campo">
      <label htmlFor={id}>{etiqueta}</label>
      <div className="lg-entrada">
        <input
          id={id} type={mostrable && ver ? 'text' : tipo} value={valor} autoComplete={autoComplete}
          className={mostrable ? 'con-boton' : ''} onChange={(e) => onChange(e.target.value)} required
        />
        {mostrable && (
          <button type="button" className="lg-ver" onClick={() => setVer(!ver)}>{ver ? 'Ocultar' : 'Mostrar'}</button>
        )}
      </div>
    </div>
  );
};

const Marco = ({ titulo, children }) => (
  <div className="lg-fondo">
    <div className="lg-tarjeta">
      <div className="lg-cabecera">
        <p className="lg-institucion">Universidad de Cundinamarca</p>
        <h1 className="lg-titulo">{titulo}</h1>
      </div>
      <div className="lg-cuerpo">{children}</div>
    </div>
  </div>
);

// ---------------------------- Inicio de sesión ----------------------------
export const Login = ({ onIngreso }) => {
  const [correo, setCorreo] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [aviso] = useState(leerAviso());

  const enviar = async (e) => {
    e.preventDefault();
    setEnviando(true);
    setError('');
    try {
      const res = await fetch(`${API_URL}/api/v1/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ correo, password }),
      });
      const datos = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(datos.detail || 'No fue posible iniciar sesión.');
      } else {
        guardarSesion(datos.token, datos.usuario);
        onIngreso(datos.usuario);
      }
    } catch (err) {
      setError('No hay conexión con el servidor.');
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Marco titulo="Consola PQR">
      <form onSubmit={enviar}>
        <p className="lg-texto">Ingresa con tu correo institucional para continuar.</p>
        {aviso && <div className="lg-aviso">{aviso}</div>}
        {error && <div className="lg-error">{error}</div>}
        <Campo id="lg-correo" etiqueta="Correo" tipo="email" valor={correo} onChange={setCorreo} autoComplete="username" />
        <Campo id="lg-pass" etiqueta="Contraseña" tipo="password" valor={password} onChange={setPassword} autoComplete="current-password" mostrable />
        <button type="submit" className="lg-boton" disabled={enviando}>{enviando ? 'Ingresando…' : 'Ingresar'}</button>
      </form>
    </Marco>
  );
};

// ----------------------- Cambio obligatorio de contraseña -----------------------
export const CambiarPassword = ({ onListo }) => {
  const usuario = getUsuario();
  const [actual, setActual] = useState('');
  const [nueva, setNueva] = useState('');
  const [repetir, setRepetir] = useState('');
  const [error, setError] = useState('');
  const [enviando, setEnviando] = useState(false);

  const enviar = async (e) => {
    e.preventDefault();
    if (nueva !== repetir) { setError('Las contraseñas nuevas no coinciden.'); return; }
    setEnviando(true);
    setError('');
    try {
      const res = await fetch(`${API_URL}/api/v1/auth/cambiar-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ actual, nueva }),
      });
      const datos = await res.json().catch(() => ({}));
      if (!res.ok) { setError(datos.detail || 'No se pudo cambiar la contraseña.'); }
      else { actualizarUsuario({ ...usuario, debe_cambiar_password: false }); onListo(); }
    } catch (err) {
      setError('No hay conexión con el servidor.');
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Marco titulo="Crea tu contraseña">
      <form onSubmit={enviar}>
        <p className="lg-texto">
          Hola{usuario ? `, ${usuario.nombre}` : ''}. Por seguridad debes elegir una contraseña personal antes de continuar.
        </p>
        {error && <div className="lg-error">{error}</div>}
        <Campo id="lg-actual" etiqueta="Contraseña actual (la que te entregaron)" tipo="password" valor={actual} onChange={setActual} autoComplete="current-password" mostrable />
        <Campo id="lg-nueva" etiqueta="Contraseña nueva" tipo="password" valor={nueva} onChange={setNueva} autoComplete="new-password" mostrable />
        <ul className="lg-reglas">
          <li>Mínimo 8 caracteres</li>
          <li>Mayúsculas y minúsculas</li>
          <li>Al menos un número</li>
        </ul>
        <Campo id="lg-repetir" etiqueta="Repite la contraseña nueva" tipo="password" valor={repetir} onChange={setRepetir} autoComplete="new-password" />
        <button type="submit" className="lg-boton" disabled={enviando}>{enviando ? 'Guardando…' : 'Guardar y continuar'}</button>
        <button type="button" className="lg-enlace" onClick={() => cerrarSesion()}>Salir</button>
      </form>
    </Marco>
  );
};
