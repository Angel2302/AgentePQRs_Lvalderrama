import './auth';   // IMPORTANTE: debe ser la primera línea: agrega el token a todas las llamadas a la API
import React, { useState } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import DashboardLayout from './components/DashboardLayout';
import AdminConocimiento from './pages/AdminConocimiento';
import AdminEstadisticas from './pages/AdminEstadisticas';
import AdminBandejaPQR from './pages/AdminBandejaPQR';
import AdminHistorial from './pages/AdminHistorial';
import { Login, CambiarPassword } from './pages/Login';
import { getSesion, getUsuario } from './auth';

function App() {
  const [sesion, setSesion] = useState(getSesion());
  const [, forzar] = useState(0);

  // Sin sesión: pantalla de ingreso
  if (!sesion) {
    return <Login onIngreso={() => setSesion(getSesion())} />;
  }

  const usuario = getUsuario();

  // Contraseña temporal: debe cambiarla antes de entrar
  if (usuario && usuario.debe_cambiar_password) {
    return <CambiarPassword onListo={() => forzar((n) => n + 1)} />;
  }

  const esAsesor = usuario && usuario.rol === 'asesor';
  // El asesor solo ve el Centro de Atención; el servidor igualmente rechaza lo demás
  const soloAdmin = (pagina) => (esAsesor ? <Navigate to="/admin/bandeja" replace /> : pagina);

  return (
    <Router basename={process.env.PUBLIC_URL}>
      <DashboardLayout>
        <Routes>
          <Route path="/" element={<Navigate to="/admin/bandeja" replace />} />
          <Route path="/admin/bandeja" element={<AdminBandejaPQR />} />
          <Route path="/admin/conocimiento" element={soloAdmin(<AdminConocimiento />)} />
          <Route path="/admin/historial" element={soloAdmin(<AdminHistorial />)} />
          <Route path="/admin/estadisticas" element={soloAdmin(<AdminEstadisticas />)} />
          <Route path="*" element={<Navigate to="/admin/bandeja" replace />} />
        </Routes>
      </DashboardLayout>
    </Router>
  );
}

export default App;
