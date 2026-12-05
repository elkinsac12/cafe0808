/* Análisis de ventas (solo administrador). Gráficos dibujados con SVG/CSS: no dependen de librerías externas. */

const AN_COLORES = ['#f5a623', '#4aa3ff', '#2ecc71', '#c58aff', '#ff6b6b', '#9aa0a6', '#ffd27a', '#6fe3d0'];

function escAn(t) {
    return String(t == null ? '' : t).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

const MESES_AN = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
function etiquetaMes(ym) {
    const [a, m] = String(ym).split('-');
    return `${MESES_AN[(+m || 1) - 1] || ym} ${String(a).slice(2)}`;
}

// Barras horizontales: filas = [{nombre, valor, texto}]
function barrasAn(filas, color) {
    if (!filas.length) return '<p class="an-vacio">Sin datos en este periodo.</p>';
    const max = Math.max(...filas.map(f => Math.abs(f.valor)), 1);
    return filas.map((f, i) => {
        const c = f.valor < 0 ? '#ff6b6b' : (color || AN_COLORES[i % AN_COLORES.length]);
        return `<div class="an-barra"><span class="nombre" title="${escAn(f.nombre)}">${escAn(f.nombre)}</span>
            <div class="an-pista"><div class="an-relleno" style="width:${Math.max(2, Math.abs(f.valor) / max * 100)}%;background:${c};"></div><b>${escAn(f.texto)}</b></div></div>`;
    }).join('');
}

// Torta (donut): filas = [{nombre, valor}]
function tortaAn(filas, formato) {
    const datos = filas.filter(f => f.valor > 0);
    const total = datos.reduce((a, f) => a + f.valor, 0);
    if (!total) return '<p class="an-vacio">Sin datos en este periodo.</p>';
    const R = 52, C = 2 * Math.PI * R;
    let acum = 0;
    const arcos = datos.map((f, i) => {
        const largo = f.valor / total * C;
        const arco = `<circle r="${R}" cx="70" cy="70" fill="none" stroke="${AN_COLORES[i % AN_COLORES.length]}" stroke-width="26"
            stroke-dasharray="${largo} ${C - largo}" stroke-dashoffset="${-acum}" transform="rotate(-90 70 70)"><title>${escAn(f.nombre)}</title></circle>`;
        acum += largo;
        return arco;
    }).join('');
    const leyenda = datos.map((f, i) => `<div><i style="background:${AN_COLORES[i % AN_COLORES.length]}"></i>${escAn(f.nombre)}
        <small>${(f.valor / total * 100).toFixed(1)}% · ${formato(f.valor)}</small></div>`).join('');
    return `<div class="an-donut"><svg viewBox="0 0 140 140" role="img" aria-label="Gráfico de torta">${arcos}</svg><div class="an-leyenda">${leyenda}</div></div>`;
}

function kpiAn(titulo, valor) {
    return `<div class="an-kpi"><span>${escAn(titulo)}</span><strong>${escAn(valor)}</strong></div>`;
}

async function cargarAnalisis() {
    const dias = document.getElementById('an-dias').value;
    let d;
    try {
        document.getElementById('an-kpis').innerHTML = '<p class="an-vacio">Cargando análisis...</p>';
        const res = await fetch('/api/analisis?dias=' + encodeURIComponent(dias));
        if (!res.ok) throw new Error(res.status === 404 ? 'el servidor no tiene el módulo de análisis (falta app/routers/analisis.py y main.py)' : 'Error ' + res.status);
        d = await res.json();
    } catch (err) {
        console.error('Error cargando análisis:', err);
        document.getElementById('an-kpis').innerHTML = '<p class="an-vacio">No se pudo cargar el análisis: ' + escAn(err.message) + '</p>';
        return;
    }
    try { dibujarAnalisis(d); }
    catch (err) {
        console.error('Error dibujando análisis:', err);
        document.getElementById('an-kpis').innerHTML = '<p class="an-vacio">Error al mostrar el análisis: ' + escAn(err.message) + '</p>';
    }
}

function dibujarAnalisis(d) {
    const r = d.resumen;
    document.getElementById('an-kpis').innerHTML =
        kpiAn('Ventas', r.ventas) + kpiAn('Ingresos', fmtCOP(r.ingresos)) + kpiAn('Ganancia', fmtCOP(r.ganancia)) +
        kpiAn('Margen', r.margen + '%') + kpiAn('Ticket promedio', fmtCOP(r.ticket));

    const porIng = d.productos;
    document.getElementById('an-prod-ing').innerHTML = tortaAn(porIng.map(p => ({ nombre: p.nombre, valor: p.ingresos })), fmtCOP);
    const porGan = [...d.productos].sort((a, b) => b.ganancia - a.ganancia);
    document.getElementById('an-prod-gan').innerHTML = barrasAn(porGan.map(p => ({
        nombre: p.nombre, valor: p.ganancia, texto: `${fmtCOP(p.ganancia)} · margen ${p.margen}%`
    })), '#2ecc71');
    document.getElementById('an-clientes').innerHTML = barrasAn(d.clientes.slice(0, 10).map(c => ({
        nombre: c.nombre, valor: c.ingresos, texto: `${fmtCOP(c.ingresos)} · ${c.compras} compra${c.compras === 1 ? '' : 's'}`
    })), '#4aa3ff');

    const maxMes = Math.max(...d.meses.map(m => Math.max(m.ingresos, m.ganancia, 0)), 1);
    document.getElementById('an-meses').innerHTML = d.meses.length ? d.meses.map(m => `
        <div class="an-mes"><span>${escAn(etiquetaMes(m.nombre))}</span><div class="pistas">
            <div class="an-pista"><div class="an-relleno" style="width:${Math.max(2, m.ingresos / maxMes * 100)}%;background:#f5a623;"></div><b>${fmtCOP(m.ingresos)}</b></div>
            <div class="an-pista"><div class="an-relleno" style="width:${Math.max(2, Math.max(m.ganancia, 0) / maxMes * 100)}%;background:#2ecc71;"></div><b>${fmtCOP(m.ganancia)}</b></div>
        </div></div>`).join('') + '<p style="font-size:12px;opacity:.7;margin-top:8px;"><span style="color:#f5a623">■</span> Ventas &nbsp; <span style="color:#2ecc71">■</span> Ganancia</p>'
        : '<p class="an-vacio">Sin datos en este periodo.</p>';

    document.getElementById('an-pres').innerHTML = tortaAn(d.presentaciones.map(p => ({ nombre: p.nombre, valor: p.ingresos })), fmtCOP);
    document.getElementById('an-tam').innerHTML = tortaAn(d.tamanos.map(p => ({ nombre: p.nombre, valor: p.ingresos })), fmtCOP);

    renderTablaPaginada('tabla-an-prod', d.productos, p => `<tr>
        <td><strong>${escAn(p.nombre)}</strong></td><td>${p.unidades}</td><td>${(p.gramos / 1000).toFixed(1)}</td>
        <td>${fmtCOP(p.ingresos)}</td><td style="color:${p.ganancia < 0 ? '#ff6b6b' : '#2ecc71'};font-weight:bold;">${fmtCOP(p.ganancia)}</td>
        <td>${p.margen}%</td><td>${fmtCOP(p.ganancia_kg)}</td></tr>`, { pageSize: 15 });
}

// Cargar al entrar a la sección (no depende de core.js) y al cambiar el periodo
document.addEventListener('DOMContentLoaded', () => {
    const b = document.getElementById('btn-nav-analisis');
    if (b) b.addEventListener('click', () => setTimeout(cargarAnalisis, 0));
});
