"""Corrige el costo/ganancia de ventas de Combo Navideño mal costeadas.

Uso (desde la carpeta del proyecto, con el .env cargado como siempre):
  python -m app.corregir_combos                      -> SOLO MUESTRA qué cambiaría (no guarda nada)
  python -m app.corregir_combos --forzar 0163        -> incluye facturas que se vendieron como café normal pero eran combo
  python -m app.corregir_combos --aplicar            -> guarda los cambios
  python -m app.corregir_combos --forzar 0163 --aplicar
Regla: costo del combo = valor de venta del café de 250 g + costo del kit.
"""
import argparse
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app.database import db
from app.services.combos import ETIQUETA_COMBO, config_combos
from app.services.inventario import costo_estimado, resumen_empaques, resumen_inventario


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--forzar", nargs="*", default=[], help="N° de factura a tratar como combo (ej. 0163)")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()

    cfg = config_combos()
    kit = cfg["kit_costo"]
    productos = list(db.productos.find({}, {"nombre": 1, "costo_por_libra": 1, "precio_venta": 1}))
    por_id = {str(p["_id"]): p for p in productos}
    cafe, emp = resumen_inventario(), resumen_empaques()
    forzar = set(a.forzar)
    cambios = 0

    for v in db.ventas.find({"tipo_venta": {"$ne": "Anulado"}}):
        num = v.get("consecutivo_str", "")
        items = [dict(i) for i in v.get("items", [])]
        tocado = False
        for it in items:
            es_combo = bool(it.get("combo"))
            if not es_combo and num in forzar and int(it.get("gramaje", 0)) == 250:
                it["combo"] = True
                it["presentacion"] = ETIQUETA_COMBO
                es_combo = tocado = True
            if es_combo:
                if not float(it.get("kit_costo") or 0) or it.get("cafe_valor") is None:
                    tocado = True
                    it["kit_costo"] = kit
                    if it.get("cafe_valor") is None:
                        p = por_id.get(str(it.get("producto_id")))
                        it["cafe_valor"] = float((p or {}).get("precio_venta") or 0)
        if not tocado:
            continue
        nuevo = costo_estimado(items, cafe, emp, productos)
        total = float(v.get("total_venta") or 0)
        print(f"Factura {num} {v.get('cliente','')}: costo {v.get('costo_estimado')} -> {nuevo} | ganancia {v.get('ganancia')} -> {total - nuevo}")
        cambios += 1
        if a.aplicar:
            db.ventas.update_one({"_id": v["_id"]}, {"$set": {"items": items, "costo_estimado": nuevo, "ganancia": total - nuevo}})

    print(f"\n{cambios} factura(s) {'corregidas' if a.aplicar else 'por corregir (no se guardó nada; usa --aplicar)'}")


if __name__ == "__main__":
    main()
