/* Arranque del sistema: verifica la sesión con el servidor y registra el service worker. */

verificarSesionActiva();

if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sistema/sw.js', { scope: '/sistema/' })
            .catch((err) => console.error('Error al registrar Service Worker:', err));
    });
}


// iPhone (app instalada): al abrir o volver a la app, empezar siempre arriba y ajustarse al tamaño real de la pantalla
function reiniciarVista() {
    window.scrollTo(0, 0);
    const c = document.querySelector('.content');
    if (c && !document.body.classList.contains('sin-sesion')) c.scrollTop = c.scrollTop; // el contenedor conserva su posición
}
window.addEventListener('pageshow', () => window.scrollTo(0, 0));
window.addEventListener('orientationchange', () => setTimeout(reiniciarVista, 300));

// Diagnóstico: abrir /sistema/?debug=1 muestra los tamaños reales de pantalla
if (location.search.indexOf('debug') !== -1) {
    const d = document.createElement('div');
    d.style.cssText = 'position:fixed;bottom:0;left:0;right:0;z-index:99999;background:#c00;color:#fff;font:12px monospace;padding:4px';
    const c = document.querySelector('.content');
    d.textContent = 'inner ' + innerWidth + 'x' + innerHeight + ' | screen ' + screen.width + ' | doc ' + document.documentElement.clientWidth + ' | content ' + (c ? c.clientWidth + '/' + c.scrollWidth : '-');
    document.body.appendChild(d);
}
