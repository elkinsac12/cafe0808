"""Pedidos (cotizaciones). Se pueden editar mientras estén pendientes y luego despacharse como venta."""
from fastapi import APIRouter, Depends, HTTPException, Response

from app.database import db, fix_id, oid
from app.models import VentaCreate
from app.pdf_generator import generar_factura_pdf
from app.services.documentos import telefono_whatsapp
from app.security import es_admin, exigir_dueno_o_admin, get_current_user
from app.services.inventario import (
    ahora, costo_estimado, empaques_requeridos, fecha_hoy_colombia, evaluar_stock, limpiar_items, normalizar_pago, tipo_venta_efectivo,
    resumen_empaques, resumen_inventario, siguiente_consecutivo,
)

router = APIRouter(prefix="/api/cotizaciones", tags=["pedidos"])


def _pedido_o_404(cotizacion_id: str) -> dict:
    pedido = db.cotizaciones.find_one({"_id": oid(cotizacion_id)})
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    return pedido


@router.post("", status_code=201)
def registrar_cotizacion(cotizacion: VentaCreate, user: dict = Depends(get_current_user)):
    if not cotizacion.items:
        raise HTTPException(status_code=400, detail="El pedido debe tener al menos un producto.")
    vendedor = (cotizacion.vendedor or user["username"]) if es_admin(user) else user["username"]
    items = limpiar_items(cotizacion.items, cotizacion.tipo_venta)
    tipo_venta = tipo_venta_efectivo(cotizacion.tipo_venta, items)
    es_obsequio = tipo_venta == "Obsequio"
    # El pedido compromete café y empaques desde que queda pendiente. Si lo libre no alcanza, igual se registra
    # (puede ser un pedido preventa) pero queda marcado y el usuario recibe la advertencia.
    alcanza, faltantes = evaluar_stock(items)
    consecutivo = siguiente_consecutivo("cotizacion_num")

    res = db.cotizaciones.insert_one({
        "consecutivo_str": consecutivo,
        "fecha": cotizacion.fecha,
        "cliente": cotizacion.cliente or "Cliente General",
        "vendedor": vendedor,
        "tipo_pago": normalizar_pago(cotizacion.tipo_pago, es_obsequio),
        "tipo_venta": tipo_venta,
        "estado": "Pendiente",
        "total_venta": 0.0 if es_obsequio else sum(i["subtotal"] for i in items),
        "items": items,
        "sin_stock": not alcanza,
        "faltantes": faltantes,
        "creado_en": ahora(),
    })
    return {"id": str(res.inserted_id), "consecutivo": consecutivo, "sin_stock": not alcanza, "faltantes": faltantes}


def _agregar_costos(pedidos: list) -> None:
    """Solo para admin: agrega costo_estimado y ganancia a cada pedido.
    - Despachado: se toma de la venta que generó (el costo real fijado al aprobar).
    - Anulado: 0.
    - Pendiente: se calcula con los costos actuales (es un estimado; se fija al aprobar)."""
    ids_ventas = []
    for p in pedidos:
        if p.get("estado") == "Despachado" and p.get("venta_asociada_id"):
            try:
                ids_ventas.append(oid(p["venta_asociada_id"]))
            except Exception:
                pass
    ventas = {str(v["_id"]): v for v in db.ventas.find(
        {"_id": {"$in": ids_ventas}}, {"costo_estimado": 1, "ganancia": 1})} if ids_ventas else {}

    resumen_cafe = resumen_emp = productos = None
    for p in pedidos:
        total = float(p.get("total_venta") or 0.0)
        estado = p.get("estado")
        venta = ventas.get(str(p.get("venta_asociada_id") or ""))
        if estado == "Anulado":
            p["costo_estimado"], p["ganancia"], p["costo_proyectado"] = 0.0, 0.0, False
        elif estado == "Despachado" and venta is not None:
            costo = float(venta.get("costo_estimado") or 0.0)
            p["costo_estimado"] = costo
            p["ganancia"] = float(venta["ganancia"]) if venta.get("ganancia") is not None else total - costo
            p["costo_proyectado"] = False
        else:
            if resumen_cafe is None:  # se cargan una sola vez, y solo si hay algún pedido por estimar
                resumen_cafe, resumen_emp = resumen_inventario(), resumen_empaques()
                productos = list(db.productos.find({}, {"nombre": 1, "costo_por_libra": 1, "precio_venta": 1}))
            costo = float(costo_estimado(p.get("items", []), resumen_cafe, resumen_emp, productos))
            p["costo_estimado"], p["ganancia"], p["costo_proyectado"] = costo, total - costo, True


def _marcar_sin_inventario(pedidos: list) -> None:
    """Marca cada pedido pendiente con sin_stock según el inventario de HOY (no el del día en que se creó):
    un pedido no se puede cumplir si lo comprometido de alguno de sus insumos supera lo que hay físicamente."""
    pendientes = [p for p in pedidos if p.get("estado") == "Pendiente"]
    if not pendientes:
        return
    cafe = {t["nombre"]: t for t in resumen_inventario()["productos_stock"]}
    emp = resumen_empaques()
    for p in pendientes:
        falta = False
        for it in p.get("items", []):
            t = cafe.get(it.get("nombre"))
            if t is None or t["gramos_comprometidos"] > t["gramos_fisicos"] + 0.01:
                falta = True
        for k, req in empaques_requeridos(p.get("items", [])).items():
            if req and emp[k]["comprometidos"] > emp[k]["disponibles"]:
                falta = True
        p["sin_stock"] = falta


@router.get("")
def listar_cotizaciones(user: dict = Depends(get_current_user)):
    admin = es_admin(user)
    filtro = {} if admin else {"vendedor": user["username"]}
    salida = []
    for c in db.cotizaciones.find(filtro, {"historial_ediciones": 0}).sort("fecha", -1):
        c = fix_id(c)
        if c.get("tipo_pago") == "Efectivo":
            c["tipo_pago"] = "Contado"
        c.setdefault("estado", "Pendiente")
        salida.append(c)
    _marcar_sin_inventario(salida)
    if admin:  # los costos y ganancias nunca se envían a los vendedores
        _agregar_costos(salida)
    return salida


@router.put("/{cotizacion_id}")
def editar_pedido(cotizacion_id: str, datos: VentaCreate, user: dict = Depends(get_current_user)):
    """Edita un pedido que todavía NO se ha despachado, conservando su consecutivo."""
    pedido = _pedido_o_404(cotizacion_id)
    estado = pedido.get("estado", "Pendiente")
    if estado != "Pendiente":
        raise HTTPException(status_code=400, detail=f"Solo se pueden editar pedidos pendientes. Este pedido está '{estado}'.")
    exigir_dueno_o_admin(user, pedido)
    if not datos.items:
        raise HTTPException(status_code=400, detail="El pedido debe tener al menos un producto. Si ya no aplica, anúlalo.")

    items = limpiar_items(datos.items, datos.tipo_venta)
    tipo_venta = tipo_venta_efectivo(datos.tipo_venta, items)
    es_obsequio = tipo_venta == "Obsequio"
    total_nuevo = 0.0 if es_obsequio else sum(i["subtotal"] for i in items)
    # Se revisa lo libre SIN contar este mismo pedido (ya tiene reservado lo que tenía antes)
    alcanza, faltantes = evaluar_stock(items, resumen_inventario(pedido["_id"]), resumen_empaques(pedido["_id"]))

    res = db.cotizaciones.update_one(
        {"_id": pedido["_id"], "estado": {"$in": ["Pendiente", None]}},  # evita editar si lo despacharon mientras tanto
        {
            "$set": {
                "cliente": datos.cliente or "Cliente General",
                "tipo_pago": normalizar_pago(datos.tipo_pago, es_obsequio),
                "tipo_venta": tipo_venta,
                "total_venta": total_nuevo,
                "items": items,
                "sin_stock": not alcanza,
                "faltantes": faltantes,
                "editado_en": ahora(),
                "editado_por": user["username"],
            },
            "$push": {"historial_ediciones": {
                "fecha": ahora(), "usuario": user["username"],
                "total_anterior": float(pedido.get("total_venta", 0.0)), "total_nuevo": total_nuevo,
                "items_anteriores": pedido.get("items", []),
            }},
            # consecutivo_str, fecha, vendedor y creado_en NO se tocan
        },
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=409, detail="El pedido cambió de estado mientras lo editabas. Recarga la lista.")
    return {"id": cotizacion_id, "consecutivo": pedido.get("consecutivo_str", ""), "total_venta": total_nuevo,
            "sin_stock": not alcanza, "faltantes": faltantes, "mensaje": "Pedido actualizado correctamente"}


@router.post("/{cotizacion_id}/despachar")
def despachar_pedido(cotizacion_id: str, user: dict = Depends(get_current_user)):
    pedido = _pedido_o_404(cotizacion_id)
    exigir_dueno_o_admin(user, pedido)

    # Se marca primero como "Despachando" de forma atómica: si dos personas pulsan
    # "Despachar" a la vez, solo una genera la venta.
    tomado = db.cotizaciones.find_one_and_update(
        {"_id": pedido["_id"], "estado": {"$in": ["Pendiente", None]}},
        {"$set": {"estado": "Despachando"}},
    )
    if not tomado:
        raise HTTPException(status_code=400, detail=f"Este pedido ya está '{pedido.get('estado')}' y no se puede despachar.")

    try:
        items = pedido.get("items", [])
        for it in items:  # combos creados antes de guardar el valor del café: se fija con el precio actual
            if it.get("combo") and it.get("cafe_valor") is None and not it.get("costo_real"):
                prod = db.productos.find_one({"nombre": it.get("nombre"), "gramaje": 250}) or {}
                it["cafe_valor"] = float(prod.get("precio_venta") or 0.0)
        resumen_cafe = resumen_inventario()
        resumen_emp = resumen_empaques()
        alcanza, faltantes = evaluar_stock(items, resumen_cafe, resumen_emp)
        costo_est = costo_estimado(items, resumen_cafe, resumen_emp)

        tipo_venta = pedido.get("tipo_venta", "Normal")
        tipo_pago = normalizar_pago(pedido.get("tipo_pago", "Contado"), tipo_venta == "Obsequio")
        total_venta = float(pedido.get("total_venta", 0.0))
        consecutivo_venta = siguiente_consecutivo("factura_num")
        estado_despacho = "Completo" if alcanza else "Pendiente"

        res_venta = db.ventas.insert_one({
            "consecutivo_str": consecutivo_venta,
            "pedido_origen_id": str(pedido["_id"]),
            "consecutivo_pedido": pedido.get("consecutivo_str", ""),
            "fecha": fecha_hoy_colombia(),
            "cliente": pedido.get("cliente", "Cliente General"),
            "vendedor": pedido.get("vendedor", user["username"]),
            "tipo_pago": tipo_pago,
            "tipo_venta": tipo_venta,
            "estado_despacho": estado_despacho,
            "faltantes": faltantes,
            "estado_credito": "Pendiente" if (tipo_pago == "Crédito" and tipo_venta != "Obsequio") else "N/A",
            "total_venta": total_venta,
            "costo_estimado": costo_est,
            "ganancia": total_venta - costo_est,
            "items": items,
            "creado_en": ahora(),
        })
    except Exception:
        db.cotizaciones.update_one({"_id": pedido["_id"]}, {"$set": {"estado": "Pendiente"}})
        raise

    db.cotizaciones.update_one({"_id": pedido["_id"]}, {"$set": {
        "estado": "Despachado", "venta_asociada_id": str(res_venta.inserted_id),
    }})
    return {"id_venta": str(res_venta.inserted_id), "consecutivo": consecutivo_venta,
            "estado_despacho": estado_despacho, "mensaje": "Pedido despachado y convertido a venta exitosamente"}


@router.get("/{cotizacion_id}/pdf")
def descargar_cotizacion_pdf(cotizacion_id: str, user: dict = Depends(get_current_user)):
    pedido = _pedido_o_404(cotizacion_id)
    exigir_dueno_o_admin(user, pedido)
    pdf_bytes = generar_factura_pdf(pedido, pedido.get("items", []), es_cotizacion=True)
    num = pedido.get("consecutivo_str", str(cotizacion_id)[:8])
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=Pedido_{num}.pdf"})


@router.get("/{cotizacion_id}/whatsapp")
def contacto_whatsapp_pedido(cotizacion_id: str, user: dict = Depends(get_current_user)):
    pedido = _pedido_o_404(cotizacion_id)
    exigir_dueno_o_admin(user, pedido)
    if pedido.get("estado") == "Anulado":
        raise HTTPException(status_code=400, detail="El pedido está anulado; no se puede enviar.")
    return {"telefono": telefono_whatsapp(pedido.get("cliente", "")),
            "cliente": pedido.get("cliente", ""), "numero": pedido.get("consecutivo_str", ""),
            "total": float(pedido.get("total_venta", 0.0))}


@router.put("/{cotizacion_id}/anular")
@router.delete("/{cotizacion_id}")
def anular_cotizacion(cotizacion_id: str, user: dict = Depends(get_current_user)):
    pedido = _pedido_o_404(cotizacion_id)
    exigir_dueno_o_admin(user, pedido)
    if pedido.get("estado") in ("Despachado", "Despachando"):
        raise HTTPException(status_code=400, detail="Este pedido ya fue despachado; anula la venta en su lugar.")
    db.cotizaciones.update_one({"_id": pedido["_id"]}, {"$set": {
        "estado": "Anulado", "total_venta": 0.0, "anulado_en": ahora(), "anulado_por": user["username"],
    }})
    return {"mensaje": "Pedido anulado correctamente"}
