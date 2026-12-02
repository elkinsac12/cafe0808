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
