"""Cálculos de inventario de café, empaques y costos de una venta.

Se usan desde ventas, pedidos y ajustes. Cada función hace pocas consultas agregadas
(en vez de una consulta por producto) para responder rápido aunque haya muchos datos.
"""
from datetime import datetime, timedelta

from app.services.cache import cacheado
from app.database import db

TIPOS_EMPAQUE = ("bolsa_250g", "bolsa_500g", "etiqueta_250g", "etiqueta_500g")
_FILTRO_DESPACHADAS = {"estado_despacho": {"$nin": ["Pendiente", "Anulado"]}, "tipo_venta": {"$ne": "Anulado"}}
# Un pedido "Pendiente" aún no sale del inventario, pero SÍ compromete café, bolsas y etiquetas
_FILTRO_PEDIDOS_PENDIENTES = {"estado": {"$in": ["Pendiente", None]}}


def empaques_por_item(gramaje: int, cantidad: int, marca_blanca: bool = False) -> dict:
    """Bolsas y etiquetas que consume un ítem según su presentación. En marca blanca no se usa nuestra etiqueta."""
    req = dict.fromkeys(TIPOS_EMPAQUE, 0)
    if gramaje == 250:
        req["bolsa_250g"] += cantidad
        req["etiqueta_250g"] += cantidad
    elif gramaje == 500:
        req["bolsa_500g"] += cantidad
        req["etiqueta_500g"] += cantidad
    elif gramaje == 2500:
        req["etiqueta_500g"] += cantidad
    if marca_blanca:
        req["etiqueta_250g"] = req["etiqueta_500g"] = 0
    return req


def empaques_requeridos(items) -> dict:
    total = dict.fromkeys(TIPOS_EMPAQUE, 0)
    for it in items:
        for k, v in empaques_por_item(int(it.get("gramaje", 0)), int(it.get("cantidad", 0)), bool(it.get("marca_blanca"))).items():
            total[k] += v
    return total


# ---------------- Compromisos (pedidos pendientes) ----------------

def compromisos(excluir_pedido=None) -> dict:
    """Café (gramos por producto) y empaques que tienen reservados los pedidos pendientes.

    excluir_pedido: _id (ObjectId) de un pedido que se está editando, para no contarlo contra sí mismo.
    Un pedido que se está despachando ("Despachando") ya no cuenta: en ese momento la venta lo reemplaza."""
    filtro = dict(_FILTRO_PEDIDOS_PENDIENTES)
    if excluir_pedido is not None:
        filtro["_id"] = {"$ne": excluir_pedido}
    cafe = {}
    empaques = dict.fromkeys(TIPOS_EMPAQUE, 0)
    for g in db.cotizaciones.aggregate([
        {"$match": filtro},
        {"$unwind": "$items"},
        {"$group": {"_id": {"n": "$items.nombre", "g": "$items.gramaje", "mb": "$items.marca_blanca"},
                    "gramos": {"$sum": "$items.gramos_totales"}, "cant": {"$sum": "$items.cantidad"}}},
    ]):
        nombre = (g["_id"] or {}).get("n")
        if nombre:
            cafe[nombre] = cafe.get(nombre, 0.0) + float(g["gramos"] or 0)
        for k, v in empaques_por_item(int((g["_id"] or {}).get("g") or 0), int(g["cant"] or 0), bool((g["_id"] or {}).get("mb"))).items():
            empaques[k] += v
    return {"cafe": cafe, "empaques": empaques}


# ---------------- Empaques ----------------

@cacheado
def resumen_empaques(excluir_pedido=None) -> dict:
    compras = {c["_id"]: c for c in db.compras_empaques.aggregate([
        {"$group": {"_id": "$tipo_empaque", "total_cant": {"$sum": "$cantidad"}, "total_costo": {"$sum": "$costo_total"}}}
    ])}

    ultimas = {c["_id"]: c.get("costo_unitario", 0.0) for c in db.compras_empaques.aggregate([
        {"$sort": {"fecha": -1, "_id": -1}},
        {"$group": {"_id": "$tipo_empaque", "costo_unitario": {"$first": "$costo_unitario"}}}
    ])}

    usados = dict.fromkeys(TIPOS_EMPAQUE, 0)
    for g in db.ventas.aggregate([
        {"$match": _FILTRO_DESPACHADAS},
        {"$unwind": "$items"},
        {"$group": {"_id": {"g": "$items.gramaje", "mb": "$items.marca_blanca"}, "cant": {"$sum": "$items.cantidad"}}}
    ]):
        for k, v in empaques_por_item(int((g["_id"] or {}).get("g") or 0), int(g["cant"] or 0), bool((g["_id"] or {}).get("mb"))).items():
            usados[k] += v

    ajustes = {a["tipo_empaque"]: a for a in db.ajustes_empaques.find({"tipo_empaque": {"$in": list(TIPOS_EMPAQUE)}})}

    reservados = compromisos(excluir_pedido)["empaques"]

    resumen = {}
    for t in TIPOS_EMPAQUE:
        total_cant = compras.get(t, {}).get("total_cant", 0)
        if t in ajustes:
            disponibles = ajustes[t].get("disponibles", 0)
            costo_unitario = ajustes[t].get("costo_unitario", 0.0)
        else:
            disponibles = max(0, total_cant - usados[t])
            costo_unitario = float(ultimas.get(t) or 0.0)
        resumen[t] = {
            "comprados": total_cant,
            "usados": usados[t],
            "disponibles": disponibles,                       # físicos en bodega
            "comprometidos": reservados[t],                   # reservados por pedidos pendientes
            "libres": max(0, disponibles - reservados[t]),    # los que se pueden vender o pedir
            "costo_unitario": round(costo_unitario, 2),
        }
    return resumen


# ---------------- Café ----------------

def gramos_ajustados_por_producto() -> dict:
    """Ajustes manuales (entradas +, salidas -) por café, en gramos. NO son compras."""
    return {a["_id"]: a["total_g"] for a in db.ajustes_inventario.aggregate([
        {"$group": {"_id": "$producto_nombre", "total_g": {"$sum": "$gramos"}}}
    ]) if a["_id"]}


@cacheado
def resumen_inventario(excluir_pedido=None) -> dict:
    # Todas las compras (incluye ajustes antiguos guardados como compras negativas) -> solo STOCK
    dict_compras = {c["_id"]: c["total_g"] for c in db.compras.aggregate([
        {"$group": {"_id": "$producto_nombre", "total_g": {"$sum": "$gramos"}}}
    ]) if c["_id"]}

    # Solo compras reales (gramos > 0) -> COSTO PROMEDIO
    reales = list(db.compras.aggregate([
        {"$match": {"gramos": {"$gt": 0}}},
        {"$group": {"_id": None, "total_g": {"$sum": "$gramos"}, "total_costo": {"$sum": "$costo_total"}}}
    ]))
    total_comprado_real = reales[0]["total_g"] if reales else 0.0
    total_inversion_real = reales[0]["total_costo"] if reales else 0.0

    dict_ajustes = gramos_ajustados_por_producto()

    dict_usados = {v["_id"]: v["usados_g"] for v in db.ventas.aggregate([
        {"$match": _FILTRO_DESPACHADAS},
        {"$unwind": "$items"},
        {"$group": {"_id": "$items.nombre", "usados_g": {"$sum": "$items.gramos_totales"}}}
    ]) if v["_id"]}

    reservado = compromisos(excluir_pedido)["cafe"]

    nombres = db.productos.distinct("nombre")
    tarjetas = []
    for nombre in nombres:
        fisico_g = max(0.0, dict_compras.get(nombre, 0.0) + dict_ajustes.get(nombre, 0.0) - dict_usados.get(nombre, 0.0))
        comprometido_g = reservado.get(nombre, 0.0)
        libre_g = max(0.0, fisico_g - comprometido_g)
        tarjetas.append({
            "nombre": nombre,
            # "disponible" = lo que realmente se puede vender o pedir (físico menos lo comprometido)
            "libras_disponibles": round(libre_g / 500.0, 1), "gramos_disponibles": libre_g,
            "libras_fisicas": round(fisico_g / 500.0, 1), "gramos_fisicos": fisico_g,
            "libras_comprometidas": round(comprometido_g / 500.0, 1), "gramos_comprometidos": comprometido_g,
        })

    total = sum(dict_compras.values()) + sum(dict_ajustes.values()) - sum(dict_usados.values())
    return {
        "inventario_disponible_g": max(0.0, total - sum(reservado.values())),
        "inventario_fisico_g": max(0.0, total),
        "costo_promedio_gramo": (total_inversion_real / total_comprado_real) if total_comprado_real > 0 else 0.0,
        "productos_stock": tarjetas,
    }


# ---------------- Venta: stock y costo ----------------

def evaluar_stock(items, resumen_cafe=None, resumen_emp=None):
    """Devuelve (alcanza, faltantes) para un conjunto de ítems."""
    resumen_cafe = resumen_cafe or resumen_inventario()
    resumen_emp = resumen_emp or resumen_empaques()
    faltantes = {}
    # Café: se revisa producto por producto contra lo LIBRE (físico menos lo comprometido por pedidos)
    libre = {p["nombre"]: p["gramos_disponibles"] for p in resumen_cafe.get("productos_stock", [])}
    pedido_g = {}
    for i in items:
        pedido_g[i.get("nombre")] = pedido_g.get(i.get("nombre"), 0) + int(i.get("gramos_totales", 0))
    falta_cafe = sum(max(0.0, g - libre.get(n, 0.0)) for n, g in pedido_g.items() if g - libre.get(n, 0.0) > 0.01)
    if falta_cafe > 0:
        faltantes["cafe_g"] = round(falta_cafe)
    for k, req in empaques_requeridos(items).items():
        libres = resumen_emp[k].get("libres", resumen_emp[k]["disponibles"])
        if req > libres:
            faltantes[k] = req - libres
    return (not faltantes), faltantes


def costo_promedio_ponderado(stock_g: float, costo_libra_actual: float, libras_nuevas: float, costo_total_nuevo: float) -> float:
    """Costo por libra tras una compra: promedio ponderado entre lo que ya hay en bodega y lo comprado.
    Ej.: 2.5 lb a 35.000 + 10 lb a 30.000 = 31.000 por libra."""
    libras_nuevas = float(libras_nuevas)
    costo_nuevo_lb = costo_total_nuevo / libras_nuevas
    libras_stock = max(0.0, float(stock_g)) / 500.0
    if libras_stock <= 0 or not costo_libra_actual or costo_libra_actual <= 0:
        return round(costo_nuevo_lb, 2)
    return round((libras_stock * costo_libra_actual + costo_total_nuevo) / (libras_stock + libras_nuevas), 2)


def costo_estimado(items, resumen_cafe, resumen_emp, productos=None) -> int:
    # "productos" se puede pasar ya cargado para costear muchos documentos con una sola consulta
    if productos is None:
        productos = list(db.productos.find({}, {"nombre": 1, "costo_por_libra": 1, "precio_venta": 1}))
    por_id = {str(p["_id"]): p for p in productos}
    por_nombre = {p["nombre"]: p for p in productos}

    # Combo Navideño: el café cuenta por su VALOR DE VENTA (cafe_valor, que ya trae su ganancia) más el kit.
    # Por eso no se le suma el costo real del café ni de sus empaques: ya van dentro de ese valor.
    # Los combos creados antes de guardar el valor del café (cafe_valor) usan el precio de venta actual del café.
    def _valor_cafe(it):
        if it.get("cafe_valor") is not None:
            return float(it["cafe_valor"])
        prod = por_id.get(str(it.get("producto_id") or "")) or por_nombre.get(it.get("nombre")) or {}
        return float(prod.get("precio_venta") or 0.0)

    # Combos nuevos (costo_real): el café cuesta lo que realmente cuesta (café + bolsa + etiqueta, como cualquier
    # bolsa de 250 g) y se suma el kit. Los combos viejos (con cafe_valor) conservan la regla anterior.
    def _es_valor_venta(it):
        return bool(it.get("combo")) and not it.get("costo_real")

    combos = [it for it in items if _es_valor_venta(it)]
    kit_real = sum(float(it.get("kit_costo") or 0.0) * int(it.get("cantidad", 0)) for it in items if it.get("combo") and it.get("costo_real"))
    normales = [it for it in items if not _es_valor_venta(it)]
    costo_combos = sum((_valor_cafe(it) + float(it.get("kit_costo") or 0.0)) * int(it.get("cantidad", 0)) for it in combos) + kit_real

    costo_cafe = 0.0
    for it in normales:
        prod = por_id.get(str(it.get("producto_id") or "")) or por_nombre.get(it.get("nombre"))
        costo_libra = (prod or {}).get("costo_por_libra", 0.0) or 0.0
        costo_gramo = (costo_libra / 500.0) if costo_libra > 0 else resumen_cafe["costo_promedio_gramo"]
        costo_cafe += int(it.get("gramos_totales", 0)) * costo_gramo

    costo_emp = 0.0
    for k, cant in empaques_requeridos(normales).items():
        costo_emp += cant * resumen_emp[k]["costo_unitario"]
    return round(costo_cafe + costo_emp + costo_combos)


def _valor_venta_cafe(item: dict) -> float:
    """Precio de venta actual del café de 250 g del combo (se guarda en el ítem para que el histórico no cambie)."""
    from bson import ObjectId
    prod = None
    pid = str(item.get("producto_id") or "")
    if pid:
        try:
            prod = db.productos.find_one({"_id": ObjectId(pid)})
        except Exception:
            prod = None
    if not prod:
        prod = db.productos.find_one({"nombre": item.get("nombre"), "gramaje": 250})
    return float((prod or {}).get("precio_venta") or 0.0)


def limpiar_items(items, tipo_venta=None) -> list:
    """Recalcula gramos y subtotales en el servidor: no se confía en los del navegador."""
    from fastapi import HTTPException
    from app.services.combos import ETIQUETA_COMBO, config_combos
    cfg = None
    limpios = []
    for it in items:
        d = it.model_dump()
        if d.get("combo"):
            if int(d["gramaje"]) != 250:
                raise HTTPException(status_code=400, detail="El Combo Navideño solo se arma con café de 250 g.")
            cfg = cfg or config_combos()
            d["kit_costo"] = cfg["kit_costo"]          # nunca se confía en el costo que manda el navegador
            if d.get("cafe_valor") is None and not d.get("costo_real"):
                d["costo_real"] = True                  # combo nuevo: café a su costo real + kit
            # si trae cafe_valor es un pedido anterior que se edita: conserva su regla y su valor originales
            d["presentacion"] = ETIQUETA_COMBO
        else:
            d["combo"], d["kit_costo"] = False, 0.0
        # Marca blanca: se vende sin nuestra etiqueta (descuenta café y bolsa, no etiqueta)
        d["marca_blanca"] = (tipo_venta == "Marca Blanca") and not d.get("combo")
        precio = max(0.0, float(d.get("precio_unitario") or 0.0))
        desc = min(precio, max(0.0, float(d.get("descuento") or 0.0)))
        d["precio_unitario"] = precio
        d["descuento"] = desc
        d["gramos_totales"] = int(d["gramaje"]) * int(d["cantidad"])
        d["subtotal"] = max(0.0, (precio - desc) * d["cantidad"])
        if d.get("obsequio"):
            # Producto regalado: no se cobra, pero sale del inventario y su costo cuenta en la venta
            d["descuento"], d["subtotal"] = 0.0, 0.0
        else:
            d["obsequio"] = False
        limpios.append(d)
    return limpios


def tipo_venta_efectivo(tipo_venta, items) -> str:
    """Si TODOS los productos son obsequio, la venta completa se registra como Obsequio (sin forma de pago)."""
    tipo = tipo_venta or "Normal"
    if tipo == "Normal" and items and all(i.get("obsequio") for i in items):
        return "Obsequio"
    return tipo


def normalizar_pago(tipo_pago: str, es_obsequio: bool) -> str:
    if es_obsequio:
        return "N/A"
    tipo = tipo_pago or "Contado"
    return "Contado" if tipo == "Efectivo" else tipo


def siguiente_consecutivo(tipo_contador="factura_num") -> str:
    ret = db.contadores.find_one_and_update(
        {"_id": tipo_contador}, {"$inc": {"seq": 1}}, upsert=True, return_document=True
    )
    num = ret.get("seq", 1)
    if num > 5000:
        num = ((num - 1) % 5000) + 1
    return f"{num:04d}"


def ahora():
    return datetime.utcnow()


def fecha_hoy_colombia() -> str:
    """Fecha de hoy en Colombia (UTC-5) como AAAA-MM-DD; datetime.utcnow() ya es 'mañana' después de las 7 pm."""
    return (datetime.utcnow() - timedelta(hours=5)).strftime("%Y-%m-%d")
