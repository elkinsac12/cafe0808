/* Carritos de venta y de pedido */

// Combo Navideño: precios por variedad (los carga cargarCombosCache). El kit_costo solo llega al administrador.
var combosCache = { precios: {}, kit_costo: 0 };
function normNombreCombo(n) { return String(n || '').toUpperCase().replace(/\s+/g, ' ').trim(); }
function precioCombo(nombre) { return Number(combosCache.precios[normNombreCombo(nombre)] || 0); }
async function cargarCombosCache() {
    try {
        const r = await fetch('/api/combos');
        if (r.ok) combosCache = await r.json();
    } catch (e) { console.error('No se pudieron cargar los combos', e); }
}

// Subtotal de una fila: un producto regalado (obsequio) vale $0
function calcSubtotal(item) {
    if (item.obsequio) return 0;
    return Math.max(0, ((item.precio_unitario || 0) - (item.descuento || 0)) * (item.cantidad || 0));
}

// La forma de pago solo se oculta cuando TODO el carrito es obsequio
function actualizarVisibilidadPago(modo) {
    const esCot = modo === 'cotizacion';
    const target = esCot ? carritoCotizacion : carrito;
    const divPago = document.getElementById(esCot ? 'div-metodo-pago-cot' : 'div-metodo-pago');
    if (divPago) divPago.style.display = (target.length > 0 && target.every(i => i.obsequio)) ? 'none' : 'block';
}

function alternarObsequio(index, modo) {
    const target = modo === 'cotizacion' ? carritoCotizacion : carrito;
    const item = target[index];
    if (!item) return;
    item.obsequio = !item.obsequio;
    item.subtotal = calcSubtotal(item);
    const sel = document.getElementById(modo === 'cotizacion' ? 'tipo-cot' : 'tipo-venta');
    if (sel && sel.value === 'Venta al Costo') aplicarPreciosAlCostoCarrito(modo);
    else renderCarrito(modo);
}

function toggleTipoVenta(modo = 'venta') {
    const esCot = modo === 'cotizacion';
    const suffixSelect = esCot ? 'tipo-cot' : 'tipo-venta';
    const suffixDiv = esCot ? 'div-metodo-pago-cot' : 'div-metodo-pago';
    const targetCarrito = esCot ? carritoCotizacion : carrito;

    const tipo = document.getElementById(suffixSelect).value;
    actualizarVisibilidadPago(modo);

    if (tipo === 'Venta al Costo') {
        aplicarPreciosAlCostoCarrito(modo);
    } else if (tipo === 'Normal') {
        targetCarrito.forEach(item => {
            const prod = productosCache.find(p => String(p.id || p._id) === String(item.producto_id));
            if (prod) {
                item.precio_unitario = item.combo ? precioCombo(item.nombre) : (prod.precio_venta || 0);
                item.subtotal = calcSubtotal(item);
            }
        });
        renderCarrito(modo);
    } else {
        renderCarrito(modo);
    }
}

async function aplicarPreciosAlCostoCarrito(modo = 'venta') {
    const esCot = modo === 'cotizacion';
    const targetCarrito = esCot ? carritoCotizacion : carrito;

    try {
        const resEmp = await fetch('/api/empaques/resumen');
        const resumenEmp = await resEmp.json();

        targetCarrito.forEach(item => {
            const prod = productosCache.find(p => String(p.id || p._id) === String(item.producto_id));
            const costoTotalUnitario = costoProductoDetalle(
                { gramaje: item.gramaje, costo_por_libra: prod ? prod.costo_por_libra : 0 }, resumenEmp
            ).total;
            const costoUnit = costoTotalUnitario + (item.combo ? Number(combosCache.kit_costo || 0) : 0);
            item.precio_unitario = costoUnit;
            item.subtotal = calcSubtotal(item);
        });

        renderCarrito(modo);
    } catch (err) {
        console.error("Error al calcular precios al costo:", err);
    }
}

function agregarAlCarrito(modo) {
    const esCot = modo === 'cotizacion';
    const suffix = esCot ? '-cot' : '';

    const pId = document.getElementById('select-producto' + suffix).value;
    const cant = parseInt(document.getElementById('cant-producto' + suffix).value) || 1;
    const descuento = parseFloat(document.getElementById('desc-producto' + suffix).value) || 0;
    const pres = document.getElementById('pres-producto' + suffix).value || 'Grano';
    const prod = productosCache.find(p => String(p.id || p._id) === String(pId));

    if (!prod) return alert('Seleccione un producto válido');

    const esCombo = pres === 'Combo';
    if (esCombo) {
        if (Number(prod.gramaje) !== 250) return alert('El Combo Navideño se arma con café de 250 g. Elige una variedad de 250 g.');
        if (!precioCombo(prod.nombre)) return alert('Este café no tiene precio de combo configurado.');
    }

    const selObs = document.getElementById('obs-producto' + suffix);
    const esObsequio = !!selObs && selObs.value === '1';

    const prodIdFinal = prod.id || prod._id;
    const selectTipo = document.getElementById(esCot ? 'tipo-cot' : 'tipo-venta');
    const tipoVenta = selectTipo ? selectTipo.value : 'Normal';
    
    let precioBase = esCombo ? precioCombo(prod.nombre) : (prod.precio_venta || 0);

    if (tipoVenta === 'Venta al Costo') {
        const costoLibra = prod.costo_por_libra || 0;
        const costoGramo = costoLibra / 500.0;
        precioBase = Math.round((prod.gramaje || 0) * costoGramo);
    }
    const presFinal = esCombo ? 'Combo Navideño' : pres;

    const subtotalCalculado = esObsequio ? 0 : Math.max(0, (precioBase * cant) - (descuento * cant));
    const targetCarrito = esCot ? carritoCotizacion : carrito;

    const indexExistente = targetCarrito.findIndex(item => String(item.producto_id) === String(prodIdFinal) && item.descuento === descuento && item.presentacion === presFinal && !!item.obsequio === esObsequio);
    
    if (indexExistente !== -1) {
        targetCarrito[indexExistente].cantidad += cant;
        targetCarrito[indexExistente].gramos_totales = targetCarrito[indexExistente].gramaje * targetCarrito[indexExistente].cantidad;
        targetCarrito[indexExistente].subtotal = calcSubtotal(targetCarrito[indexExistente]);
    } else {
        targetCarrito.push({
            producto_id: prodIdFinal,
            nombre: prod.nombre,
            gramaje: prod.gramaje || 0,
            cantidad: cant,
            valor_add: 0,
            descuento: descuento,
            presentacion: presFinal,
            combo: esCombo,
            obsequio: esObsequio,
            gramos_totales: (prod.gramaje || 0) * cant,
            precio_unitario: precioBase,
            subtotal: subtotalCalculado
        });
    }

    document.getElementById('cant-producto' + suffix).value = 1;
    document.getElementById('desc-producto' + suffix).value = 0;
    if (selObs) selObs.value = '0';   // el siguiente producto vuelve a entrar como Normal

    if (tipoVenta === 'Venta al Costo') {
        aplicarPreciosAlCostoCarrito(modo);
    } else {
        renderCarrito(modo);
    }
}

function actualizarPrecioEnCarrito(index, modo, nuevoPrecioStr) {
    const esCot = modo === 'cotizacion';
    const targetCarrito = esCot ? carritoCotizacion : carrito;
    
    const nuevoPrecio = parseFloat(nuevoPrecioStr);
    if (isNaN(nuevoPrecio) || nuevoPrecio < 0) return;

    const item = targetCarrito[index];
    if (item) {
        item.precio_unitario = nuevoPrecio;
        item.subtotal = calcSubtotal(item);
        renderCarrito(modo);
    }
}

function actualizarCantidadEnCarrito(index, modo, valorStr) {
    const target = modo === 'cotizacion' ? carritoCotizacion : carrito;
    const item = target[index];
    const cant = parseInt(valorStr, 10);
    if (!item) return;
    if (isNaN(cant) || cant < 1) { renderCarrito(modo); return; }
    item.cantidad = cant;
    item.gramos_totales = (item.gramaje || 0) * cant;
    item.subtotal = calcSubtotal(item);
    renderCarrito(modo);
}

function actualizarDescuentoEnCarrito(index, modo, valorStr) {
    const target = modo === 'cotizacion' ? carritoCotizacion : carrito;
    const item = target[index];
    const desc = parseFloat(valorStr);
    if (!item) return;
    if (isNaN(desc) || desc < 0) { renderCarrito(modo); return; }
    item.descuento = desc;
    item.subtotal = calcSubtotal(item);
    renderCarrito(modo);
}

function quitarDelCarrito(index, modo) {
    if(modo === 'cotizacion') {
        carritoCotizacion.splice(index, 1);
    } else {
        carrito.splice(index, 1);
    }
    renderCarrito(modo);
}

function vaciarCarrito(modo) {
    const target = modo === 'cotizacion' ? carritoCotizacion : carrito;
    if (target.length === 0) return;
    if (confirm('¿Vaciar carrito?')) {
        if(modo === 'cotizacion') carritoCotizacion = [];
        else carrito = [];
        renderCarrito(modo);
    }
}

function renderCarrito(modo) {
    const esCot = modo === 'cotizacion';
    const targetCarrito = esCot ? carritoCotizacion : carrito;
    const tbody = document.querySelector(esCot ? '#tabla-carrito-cot tbody' : '#tabla-carrito tbody');
    let total = 0;

    if (tbody) {
        tbody.innerHTML = targetCarrito.map((i, index) => {
            const regalo = !!i.obsequio;
            const sub = regalo ? 0 : (i.subtotal || 0);
            total += sub;
            return `
                <tr${regalo ? ' style="background: rgba(245,167,11,.08);"' : ''}>
                    <td>${regalo ? '🎁 ' : ''}${i.nombre}${regalo ? '<br><small style="color:#f5a70b;">Obsequio</small>' : ''}</td>
                    <td><strong>${i.presentacion}</strong></td>
                    <td>${i.gramaje}g</td>
                    <td>
                        ${regalo ? '$0' : `<input type="number" class="input-cart-price" value="${i.precio_unitario}" min="0" step="100" onchange="actualizarPrecioEnCarrito(${index}, '${modo}', this.value)">`}
                    </td>
                    <td><input type="number" class="input-cart-price" style="width:70px;" value="${i.cantidad}" min="1" step="1" onchange="actualizarCantidadEnCarrito(${index}, '${modo}', this.value)"></td>
                    <td>${regalo ? '—' : `<input type="number" class="input-cart-price" style="width:90px;" value="${i.descuento || 0}" min="0" step="100" onchange="actualizarDescuentoEnCarrito(${index}, '${modo}', this.value)">`}</td>
                    <td>${fmtCOP(sub)}</td>
                    <td style="white-space:nowrap;">
                        <button class="btn-secondary" style="padding:4px 8px;" title="${regalo ? 'Volver a Normal (se cobra)' : 'Marcar este producto como obsequio'}" onclick="alternarObsequio(${index}, '${modo}')">${regalo ? '↩️ Normal' : '🎁 Regalar'}</button>
                        <button class="btn-danger" onclick="quitarDelCarrito(${index}, '${modo}')">❌ Quitar</button>
                    </td>
                </tr>
            `;
        }).join('');
    }

    const txtTotal = document.getElementById(esCot ? 'total-carrito-txt-cot' : 'total-carrito-txt');
    if (txtTotal) txtTotal.innerText = fmtCOP(total);
    actualizarVisibilidadPago(modo);
}

// Después de registrar una venta o pedido: el formulario queda limpio para el siguiente
function limpiarFormularioVenta(modo) {
    const esCot = modo === 'cotizacion';
    const suffix = esCot ? '-cot' : '';
    if (esCot) carritoCotizacion = []; else carrito = [];
    const cliente = document.getElementById(esCot ? 'select-cliente-cot' : 'select-cliente-venta');
    if (cliente) cliente.value = '';
    const tipo = document.getElementById(esCot ? 'tipo-cot' : 'tipo-venta');
    if (tipo) tipo.value = 'Normal';
    const pago = document.getElementById(esCot ? 'pago-cot' : 'pago-venta');
    if (pago) pago.value = 'Contado';
    const cant = document.getElementById('cant-producto' + suffix); if (cant) cant.value = 1;
    const desc = document.getElementById('desc-producto' + suffix); if (desc) desc.value = 0;
    const obs = document.getElementById('obs-producto' + suffix); if (obs) obs.value = '0';
    const pres = document.getElementById('pres-producto' + suffix); if (pres) pres.value = 'Grano';
    renderCarrito(modo);
}

async function procesarVenta() {
    if (carrito.length === 0) return alert('El carrito está vacío');

    const clienteInput = document.getElementById('select-cliente-venta').value.trim();
    const clienteFinal = clienteInput || 'Cliente General';

    const tipoVenta = document.getElementById('tipo-venta').value;
    const todoObsequio = carrito.every(i => i.obsequio);
    const payload = {
        fecha: fechaHoy(),
        cliente: clienteFinal,
        vendedor: usuarioActual,
        tipo_pago: todoObsequio ? 'N/A' : document.getElementById('pago-venta').value,
        tipo_venta: tipoVenta,
        items: carrito
    };

    const res = await fetch('/api/ventas', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    });

    if (res.ok) {
        const data = await res.json();
        if (data.estado_despacho === 'Pendiente') {
            alert('⚠️ Advertencia: No hay suficiente stock/empaques. La venta se registró con éxito como Venta Parcial (Pendiente).');
        } else {
            const hayRegalo = carrito.some(i => i.obsequio);
            alert(todoObsequio ? 'Obsequio registrado' : (tipoVenta === 'Venta al Costo' ? 'Venta al costo procesada con éxito' : 'Venta procesada con éxito') + (hayRegalo ? ' (incluye productos de obsequio)' : ''));
        }
        limpiarFormularioVenta('venta');
        cargarVentasData();
    } else {
        const err = await res.json();
        alert(err.detail || 'Error al procesar la venta');
    }
}

async function procesarCotizacion() {
    if (carritoCotizacion.length === 0) return alert('El carrito de pedidos está vacío');

    const clienteInput = document.getElementById('select-cliente-cot').value.trim();
    const clienteFinal = clienteInput || 'Cliente General';
    const tipoCot = document.getElementById('tipo-cot').value;
    const todoObsequioCot = carritoCotizacion.every(i => i.obsequio);

    const payload = {
        fecha: fechaHoy(),
        cliente: clienteFinal,
        vendedor: usuarioActual,
        tipo_pago: todoObsequioCot ? 'N/A' : document.getElementById('pago-cot').value,
        tipo_venta: tipoCot,
        items: carritoCotizacion
    };

    // --- MODO EDICIÓN: se actualiza el pedido existente (mismo consecutivo) ---
    if (pedidoEditandoId) {
        const resEdit = await fetch(`/api/cotizaciones/${pedidoEditandoId}`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        if (resEdit.ok) {
            const dataEdit = await resEdit.json();
            alert(`Pedido N° ${dataEdit.consecutivo} actualizado con éxito` +
                (dataEdit.sin_stock ? '\n\n⚠️ No hay café o empaques libres suficientes para este pedido (parte del inventario ya está comprometida en otros pedidos). Reabastece antes de despacharlo.' : '\n\n🔒 Café, bolsas y etiquetas quedan comprometidos.'));
            cancelarEdicionPedido(true);
            cargarCotizacionesData();
        } else {
            let msg = 'Error al guardar los cambios del pedido';
            try { const err = await resEdit.json(); msg = err.detail || msg; } catch (_) {}
            alert(msg);
            if (resEdit.status === 400 || resEdit.status === 409) cargarMisCotizaciones();
        }
        return;
    }

    const res = await fetch('/api/cotizaciones', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    });

    if (res.ok) {
        const data = await res.json();
        alert(`Pedido N° ${data.consecutivo} registrado con éxito` +
            (data.sin_stock ? '\n\n⚠️ No hay café o empaques libres suficientes para este pedido (parte del inventario ya está comprometida en otros pedidos). El pedido queda registrado; reabastece antes de despacharlo.' : '\n\n🔒 Café, bolsas y etiquetas quedan comprometidos.'));
        limpiarFormularioVenta('cotizacion');
        cargarCotizacionesData();
    } else {
        let msg = 'Error al registrar el pedido';
        try { const err = await res.json(); msg = err.detail || msg; } catch (_) {}
        alert(msg);
    }
}
