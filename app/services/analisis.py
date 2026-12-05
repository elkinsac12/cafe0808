"""Análisis de ventas: qué café se vende más, cuál deja más ganancia y qué clientes compran más.

Los ingresos salen de los subtotales de cada línea de la factura. El costo de cada línea se estima con los
costos actuales (café + bolsa + etiqueta) y se ajusta para que la suma de la factura coincida con el costo
que quedó guardado en la venta; así los totales cuadran con el módulo de Reportes.
"""

EXCLUIDOS = ("Anulado", "Obsequio")


def _acum(d, clave, ing, gan, gramos, unidades):
    r = d.setdefault(clave, {"nombre": clave, "ingresos": 0.0, "ganancia": 0.0, "gramos": 0, "unidades": 0})
    r["ingresos"] += ing
    r["ganancia"] += gan
    r["gramos"] += gramos
    r["unidades"] += unidades
    return r


def _cerrar(d):
    filas = []
    for r in d.values():
        r["ingresos"] = round(r["ingresos"])
        r["ganancia"] = round(r["ganancia"])
        r["margen"] = round(100 * r["ganancia"] / r["ingresos"], 1) if r["ingresos"] else 0.0
        kg = r["gramos"] / 1000
        r["ganancia_kg"] = round(r["ganancia"] / kg) if kg else 0
        filas.append(r)
    return filas


def analizar_ventas(ventas, costear) -> dict:
    prod, cli, mes, pres, tam = {}, {}, {}, {}, {}
    n = sin_cliente = 0
    tot_ing = tot_gan = 0.0
    for v in ventas:
        if v.get("tipo_venta") in EXCLUIDOS or v.get("estado_despacho") == "Anulado":
            continue
        items = v.get("items") or []
        if not items:
            continue
        estimados = [float(costear(i)) for i in items]
        suma_est = sum(estimados)
        guardado = v.get("costo_estimado")
        factor = float(guardado) / suma_est if guardado is not None and suma_est > 0 else 1.0
        nombre_cli = (v.get("cliente") or "").strip() or "Cliente General"
        clave_mes = str(v.get("fecha") or "")[:7]
        n += 1
        ing_v = gan_v = 0.0
        gramos_v = 0
        for it, est in zip(items, estimados):
            ing = float(it.get("subtotal") or 0.0)
            gan = ing - est * factor
            gr = int(it.get("gramos_totales") or 0)
            un = int(it.get("cantidad") or 0)
            ing_v += ing
            gan_v += gan
            gramos_v += gr
            _acum(prod, (it.get("nombre") or "Sin nombre").strip(), ing, gan, gr, un)
            _acum(pres, (it.get("presentacion") or "Sin dato").strip(), ing, gan, gr, un)
            _acum(tam, f"{int(it.get('gramaje') or 0)} g", ing, gan, gr, un)
        tot_ing += ing_v
        tot_gan += gan_v
        if clave_mes:
            _acum(mes, clave_mes, ing_v, gan_v, gramos_v, 0)
        if nombre_cli.lower() == "cliente general":
            sin_cliente += 1
        else:
            r = _acum(cli, nombre_cli, ing_v, gan_v, gramos_v, 0)
            r["compras"] = r.get("compras", 0) + 1

    productos = sorted(_cerrar(prod), key=lambda r: -r["ingresos"])
    clientes = sorted(_cerrar(cli), key=lambda r: -r["ingresos"])
    meses = sorted(_cerrar(mes), key=lambda r: r["nombre"])
    return {
        "resumen": {
            "ventas": n, "ingresos": round(tot_ing), "ganancia": round(tot_gan),
            "margen": round(100 * tot_gan / tot_ing, 1) if tot_ing else 0.0,
            "ticket": round(tot_ing / n) if n else 0, "ventas_sin_cliente": sin_cliente,
        },
        "productos": productos,
        "presentaciones": sorted(_cerrar(pres), key=lambda r: -r["ingresos"]),
        "tamanos": sorted(_cerrar(tam), key=lambda r: -r["ingresos"]),
        "clientes": clientes[:15],
        "meses": meses,
    }
