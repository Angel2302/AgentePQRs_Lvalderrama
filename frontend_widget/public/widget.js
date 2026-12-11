/* ==============================================================================
   Cargador del widget PQR
   Se incluye en la página con UNA línea:

     <script src="https://DOMINIO[/RUTA]/widget/widget.js" defer></script>

   Ejemplos:  https://pqr.dominio.edu.co/widget/widget.js
              https://servidor.dominio.edu.co/pqrs/widget/widget.js   (publicado bajo /pqrs)

   Qué hace:
     1) Deduce de su propia dirección el dominio y la ruta base donde vive el agente.
     2) Lee asset-manifest.json para conocer los archivos vigentes del widget.
     3) Agrega el CSS y el JS del widget a la página.
   ============================================================================== */
(function () {
  'use strict';
  if (window.__udecPqrCargado) return;
  window.__udecPqrCargado = true;

  var script = document.currentScript;
  if (!script) {
    var lista = document.querySelectorAll('script[src*="widget.js"]');
    script = lista[lista.length - 1];
  }
  if (!script || !script.src) return;

  var u = new URL(script.src);
  var origen = u.origin;
  // Ruta base = todo lo que antecede a /widget/widget.js  (vacía si está en la raíz del dominio)
  var ruta = u.pathname.replace(/\/widget\/widget\.js$/, '').replace(/\/$/, '');
  var base = origen + ruta;

  // Si la página no definió otra dirección para la API, se usa la del propio agente
  if (typeof window.UDEC_PQR_API === 'undefined') window.UDEC_PQR_API = base;

  function absoluta(p) {
    if (!p) return p;
    if (/^https?:\/\//i.test(p)) return p;                       // ya es completa
    if (ruta && p.indexOf(ruta + '/') === 0) return origen + p;  // ya incluye la ruta base
    return base + p;                                             // /widget/static/... -> base + ...
  }

  function error(msg, detalle) {
    if (window.console) console.warn('[Agente PQR] ' + msg, detalle || '');
  }

  fetch(base + '/widget/asset-manifest.json', { cache: 'no-cache' })
    .then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      var tipo = (r.headers.get('content-type') || '').toLowerCase();
      if (tipo.indexOf('json') === -1) throw new Error('la respuesta no es JSON (' + tipo + '): revisar el direccionamiento');
      return r.json();
    })
    .then(function (m) {
      var f = m.files || {};
      if (f['main.css']) {
        var l = document.createElement('link');
        l.rel = 'stylesheet';
        l.href = absoluta(f['main.css']);
        document.head.appendChild(l);
      }
      if (f['main.js']) {
        var s = document.createElement('script');
        s.src = absoluta(f['main.js']);
        s.defer = true;
        document.body.appendChild(s);
      }
    })
    .catch(function (e) { error('No se pudo cargar el widget desde ' + base, e); });
})();
