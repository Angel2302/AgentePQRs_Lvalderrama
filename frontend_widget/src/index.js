import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import WidgetPQR from './Widget';

const EMBEBIDO = process.env.REACT_APP_EMBEBIDO === '1';

function montar() {
  if (EMBEBIDO) {
    if (document.getElementById('udec-pqr-root')) return; // evita cargarlo dos veces
    const contenedor = document.createElement('div');
    contenedor.id = 'udec-pqr-root';
    document.body.appendChild(contenedor);
    ReactDOM.createRoot(contenedor).render(<WidgetPQR />);
  } else {
    ReactDOM.createRoot(document.getElementById('root')).render(
      <React.StrictMode><App /></React.StrictMode>
    );
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', montar);
} else {
  montar();
}
