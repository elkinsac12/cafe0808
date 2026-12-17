/* Productos, existencias y ajustes manuales de inventario */

async function cargarOpcionesDescuento() {
    try {
        const res = await fetch('/api/productos/unicos');
        if (!res.ok) return;
        const productos = await res.json();
        
        const select = document.getElementById('descuento-producto');
        if (!select) return;
        select.innerHTML = '<option value="">Seleccione el café...</option>';
        productos.forEach(p => {
            select.innerHTML += `<option value="${p.nombre}">${p.nombre}</option>`;
        });
        mostrarStockAjuste();
    } catch (err) {
        console.error("Error al cargar productos para descuento:", err);
    }
}

let stockAjusteCache = [];

async function mostrarStockAjuste() {
    const nombre = document.getElementById('descuento-producto').value;
    const cont = document.getElementById('ajuste-stock-actual');
    if (!cont) return;
    if (!nombre) { cont.innerText = ''; return; }
    try {
        const res = await fetch('/api/inventario/resumen');
        const data = await res.json();
        stockAjusteCache = Array.isArray(data.productos_stock) ? data.productos_stock : [];
        const item = stockAjusteCache.find(s => s.nombre === nombre);
        cont.innerText = item ? `Stock actual de "${nombre}": ${item.libras_disponibles} lbs` : '';
    } catch (e) { cont.innerText = ''; }
}

async function ejecutarAjusteInventario() {
    const nombre = document.getElementById('descuento-producto').value;
    const libras = parseFloat(document.getElementById('descuento-libras').value);
    const tipo = document.getElementById('ajuste-tipo').value;
    const motivo = document.getElementById('ajuste-motivo').value.trim();

    if (!nombre || isNaN(libras) || libras <= 0) {
        alert("Por favor seleccione un café e ingrese una cantidad de libras válida.");
        return;
    }

    const verbo = tipo === 'entrada' ? 'AGREGAR' : 'DESCONTAR';
    if (!confirm(`¿Confirma ${verbo} ${libras} lbs de "${nombre}"?\n\nEsto NO se registra como compra y no afecta costos ni ganancias.`)) return;

    try {
        const res = await fetch('/api/inventario/ajustar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ nombre: nombre, libras: libras, tipo: tipo, motivo: motivo })
        });

        const data = await res.json();
        if (res.ok) {
            alert(data.mensaje);
            document.getElementById('descuento-libras').value = '';
            document.getElementById('ajuste-motivo').value = '';
            mostrarStockAjuste();
            cargarHistorialAjustes();
        } else {
            alert(data.detail || "Error al aplicar el ajuste.");
        }
    } catch (err) {
        console.error("Error al ajustar inventario:", err);
        alert("Ocurrió un error al intentar actualizar el inventario.");
    }
}

async function cargarHistorialAjustes() {
    try {
        const res = await fetch('/api/inventario/ajustes');
        if (!res.ok) return;
        const ajustes = await res.json();
        renderTablaPaginada('tabla-ajustes-inventario', Array.isArray(ajustes) ? ajustes : [], a => {
            const esEntrada = a.tipo === 'entrada';
            const color = esEntrada ? '#2ecc71' : '#ff6b6b';
            const lbs = Math.abs(Number(a.libras) || 0);
            return `
                <tr>
                    <td>${a.fecha || ''}</td>
                    <td><strong>${a.producto_nombre || ''}</strong></td>
                    <td style="color:${color}; font-weight:bold;">${esEntrada ? '➕ Entrada' : '➖ Salida'}</td>
                    <td>${lbs.toLocaleString('es-CO')} Lbs</td>
                    <td>${a.motivo || ''}</td>
                    <td>${a.usuario || ''}</td>
                </tr>
            `;
        });
    } catch (err) {
        console.error("Error cargando historial de ajustes:", err);
    }
}

async function cargarTablaExistencias() {
    try {
        const resResumen = await fetch('/api/inventario/resumen');
        const dataResumen = await resResumen.json();

        renderTablaPaginada('tabla-existencias', productosUnicos, p => {
            const stockList = Array.isArray(dataResumen?.productos_stock) ? dataResumen.productos_stock : [];
            const itemStock = stockList.find(s => s.nombre === p.nombre);
            const totalLbs = itemStock ? itemStock.libras_disponibles : 0;
            const pId = p.id || p._id || '';

            return `
                <tr>
                    <td><strong>${p.nombre}</strong></td>
                    <td>${totalLbs} Lbs${itemStock && itemStock.libras_comprometidas > 0 ? `<br><small style="opacity:.75;" title="Reservado por pedidos pendientes">🔒 ${itemStock.libras_comprometidas} Lbs comprometidas · Físico ${itemStock.libras_fisicas} Lbs</small>` : ''}</td>
                    <td>
                        <input type="number" id="costo-edit-${pId}" value="${p.costo_por_libra || 0}" style="width: 120px;">
                    </td>
                    <td>
                        <button class="btn-gold" style="padding: 4px 8px;" onclick="guardarCostoManual('${p.nombre}', '${pId}')">💾 Guardar Costo</button>
                    </td>
                </tr>
            `;
        });
    } catch (err) {
        console.error("Error cargando existencias:", err);
    }
}

async function guardarCostoManual(nombre, id) {
    const nuevoCosto = parseFloat(document.getElementById(`costo-edit-${id}`).value) || 0;
    
    const res = await fetch('/api/productos/actualizar-costo-libra', {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ nombre: nombre, costo_por_libra: nuevoCosto })
    });

    if (res.ok) {
        alert(`Costo actualizado para "${nombre}"`);
        cargarModuloCompras();
    }
}

async function guardarProducto(e) {
    e.preventDefault();
    const payload = {
        nombre: document.getElementById('prod-nombre').value,
        gramaje: parseFloat(document.getElementById('prod-gramos').value),
        precio_venta: parseFloat(document.getElementById('prod-precio').value)
    };

    const res = await fetch('/api/productos', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
    });

    if (res.ok) {
        alert('Producto creado con éxito');
        document.getElementById('form-producto').reset();
        cargarProductos();
        cargarOpcionesDescuento();
    }
}

/* Costo de un producto = café (costo/libra ÷ 500 × gramaje) + bolsa + etiqueta.
   250g y 500g llevan bolsa + etiqueta; 2500g solo etiqueta (la bolsa la asume el proveedor). */
function costoProductoDetalle(prod, resumenEmp) {
    const g = Number(prod.gramaje) || 0;
    const emp = k => Number(resumenEmp?.[k]?.costo_unitario) || 0;
    const cafe = g * ((Number(prod.costo_por_libra) || 0) / 500.0);
    let bolsa = 0, etiqueta = 0;
    if (g === 250) { bolsa = emp('bolsa_250g'); etiqueta = emp('etiqueta_250g'); }
    else if (g === 500) { bolsa = emp('bolsa_500g'); etiqueta = emp('etiqueta_500g'); }
    else if (g === 2500) { etiqueta = emp('etiqueta_500g'); }
    return { cafe, bolsa, etiqueta, total: Math.round(cafe + bolsa + etiqueta) };
}

async function guardarFleteBarranquilla() {
    const valor = parseFloat(document.getElementById('flete-bq').value);
    if (isNaN(valor) || valor < 0) {
        alert("Ingresa un flete por libra válido (0 o más).");
        return;
    }
    try {
        const res = await fetch('/api/precios/flete', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ flete_por_libra: valor })
        });
        if (res.ok) {
            await cargarProductos();
        } else {
            const err = await res.json().catch(() => ({}));
            alert(err.detail || "No se pudo guardar el flete.");
        }
    } catch (err) {
        console.error("Error guardando flete:", err);
        alert("Error de conexión al guardar el flete.");
    }
}

async function cargarProductos() {
    try {
        const [res, resEmp, resFlete] = await Promise.all([fetch('/api/productos'), fetch('/api/empaques/resumen'), fetch('/api/precios/flete')]);
        productosCache = await res.json();
        const resumenEmp = resEmp.ok ? await resEmp.json() : {};
        if (resFlete.ok) {
            const inputFlete = document.getElementById('flete-bq');
            // No se pisa lo que el administrador está escribiendo
            if (inputFlete && document.activeElement !== inputFlete) inputFlete.value = (await resFlete.json()).flete_por_libra || 0;
        }
        ordenarProductosArray(productosCache);

        renderTablaPaginada('tabla-productos', productosCache, p => {
            const pId = p.id || p._id || '';
            const c = costoProductoDetalle(p, resumenEmp);
            const detalle = `Café: ${fmtCOP(c.cafe)} | Bolsa: ${fmtCOP(c.bolsa)} | Etiqueta: ${fmtCOP(c.etiqueta)}`;
            return `<tr>
                <td><input type="text" id="edit-nom-${pId}" value="${p.nombre}" style="width: 180px;"></td>
                <td>${p.gramaje || 0}g</td>
                <td><input type="number" id="edit-prec-${pId}" value="${p.precio_venta || 0}" style="width: 120px;"></td>
                <td title="Precio de venta + flete, redondeado a $500"><strong>${p.precio_barranquilla ? fmtCOP(p.precio_barranquilla) : '—'}</strong></td>
                <td title="${detalle}"><strong>${fmtCOP(c.total)}</strong></td>
                <td>
                    <button class="btn-gold" style="padding: 4px 8px;" onclick="guardarEdicionProducto('${pId}')">✏️ Guardar</button>
                    <button class="btn-danger" style="padding: 4px 8px;" onclick="eliminarProducto('${pId}')">❌</button>
                </td>
            </tr>`;
        });
        cargarPanelCombos();
    } catch (err) {
        console.error("Error cargando productos:", err);
    }
}

// ---- Combo Navideño: costo del kit y precio por variedad ----
async function cargarPanelCombos() {
    const tbody = document.querySelector('#tabla-combos tbody');
    if (!tbody) return;
    try {
        const res = await fetch('/api/combos');
        if (!res.ok) return;
        const d = await res.json();
        const kit = document.getElementById('combo-kit');
        if (kit && document.activeElement !== kit) kit.value = d.kit_costo || 0;
        tbody.innerHTML = (d.detalle || []).map(c => `
            <tr>
                <td><strong>Combo ${c.nombre}</strong>${c.existe_cafe_250 ? '' : '<br><small style="color:#ff6b6b;">No hay café de 250 g con este nombre</small>'}</td>
                <td><input type="number" class="combo-precio" data-nombre="${c.nombre}" value="${c.precio}" min="0" step="500" style="width:120px;"></td>
                <td title="Costo real del café de 250 g (café + bolsa + etiqueta) + kit (${fmtCOP(c.kit_costo)})">${fmtCOP(c.costo)}</td>
                <td style="color:${c.ganancia < 0 ? '#ff6b6b' : '#2ecc71'}; font-weight:bold;">${fmtCOP(c.ganancia)}</td>
                <td>${c.margen}%</td>
            </tr>`).join('');
    } catch (err) {
        console.error('Error cargando combos:', err);
    }
}

async function guardarCombos() {
    const kit = parseFloat(document.getElementById('combo-kit').value);
    if (isNaN(kit) || kit < 0) return alert('Ingresa un costo del kit válido.');
    const precios = {};
    document.querySelectorAll('#tabla-combos .combo-precio').forEach(i => {
        const v = parseFloat(i.value);
        if (!isNaN(v) && v >= 0) precios[i.dataset.nombre] = v;
    });
    try {
        const res = await fetch('/api/combos', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kit_costo: kit, precios })
        });
        if (res.ok) {
            await cargarPanelCombos();
            alert('Combos guardados.');
        } else {
            const err = await res.json().catch(() => ({}));
            alert(err.detail || 'No se pudo guardar el combo.');
        }
    } catch (err) {
        alert('Error de conexión al guardar el combo.');
    }
}

async function guardarEdicionProducto(id) {
    const nuevoNombre = document.getElementById(`edit-nom-${id}`).value;
    const nuevoPrecio = parseFloat(document.getElementById(`edit-prec-${id}`).value);

    if (!nuevoNombre || isNaN(nuevoPrecio)) return alert('Ingrese un nombre y precio válidos');

    const res = await fetch('/api/productos/' + id, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ nombre: nuevoNombre, precio_venta: nuevoPrecio })
    });

    if (res.ok) {
        alert('Producto actualizado correctamente');
        cargarProductos();
        cargarOpcionesDescuento();
    }
}

async function eliminarProducto(id) {
    const res = await fetch('/api/productos/' + id, { method: 'DELETE' });
    if(!res.ok) alert((await res.json()).detail);
    cargarProductos();
    cargarOpcionesDescuento();
}
