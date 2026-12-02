"""Pedidos que llegan desde la landing: se arman en el servidor con los precios del sistema.

El navegador solo dice qué producto, tamaño, molienda y cantidad quiere; los precios y totales
nunca se toman de lo que envíe el cliente.
"""
import re
import unicodedata

MOLIENDAS = ("Grano", "Media", "Fina", "Gruesa")


def _norm(t) -> str:
    t = unicodedata.normalize("NFKD", str(t or "").strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _limpio(t, largo) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f<>]", " ", str(t or ""))).strip()[:largo]


def armar_pedido(datos: dict, productos: list):
    """Devuelve (items, total, observaciones). Lanza ValueError si ninguna línea corresponde a un producto con precio."""
    catalogo = {(_norm(p.get("nombre")), int(p.get("gramaje") or 0)): p for p in productos if p.get("precio_venta")}
    items, notas = [], []
    for it in datos.get("items", []):
        p = catalogo.get((_norm(it.get("producto")), int(it.get("gramaje") or 0)))
        if not p:
            continue
        cant = max(1, min(int(it.get("cantidad") or 1), 100))
        molienda = it.get("molienda") if it.get("molienda") in MOLIENDAS else "Grano"
        precio = float(p["precio_venta"])
        gramaje = int(p["gramaje"])
        items.append({
            "producto_id": str(p.get("_id", "")) or None,
            "nombre": p.get("nombre", ""),
            "gramaje": gramaje,
            "cantidad": cant,
            "descuento": 0.0,
            "presentacion": "Grano" if molienda == "Grano" else "Molido",
            "gramos_totales": gramaje * cant,
            "precio_unitario": precio,
            "subtotal": precio * cant,
            "molienda": molienda,
        })
        notas.append(f"{cant} x {p.get('nombre', '')} {gramaje}g · {molienda} · Tostión Medio")
    if not items:
        raise ValueError("Ningún producto del pedido coincide con el catálogo.")
    ciudad = _limpio(datos.get("ciudad"), 80)
    obs = "Pedido desde la landing. " + "; ".join(notas) + (f". Ciudad/barrio: {ciudad}" if ciudad else "")
    return items, sum(i["subtotal"] for i in items), obs
