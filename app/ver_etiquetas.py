"""Muestra si un pedido/venta reservó etiquetas y el estado actual de los empaques.
Uso:  python -m app.ver_etiquetas 0068
"""
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from app.database import db
from app.services.inventario import empaques_requeridos, resumen_empaques


def main():
    num = sys.argv[1] if len(sys.argv) > 1 else None
    if num:
        for col, nombre in ((db.cotizaciones, "Pedido"), (db.ventas, "Venta")):
            for d in col.find({"consecutivo_str": num}):
                print(f"\n{nombre} {num} | tipo_venta: {d.get('tipo_venta')} | estado: {d.get('estado') or d.get('estado_despacho')}")
                for it in d.get("items", []):
                    print(f"  - {it.get('nombre')} {it.get('gramaje')}g x{it.get('cantidad')} | marca_blanca: {it.get('marca_blanca', 'NO EXISTE el campo')}")
                print("  empaques que consume:", empaques_requeridos(d.get("items", [])))
    print("\nEstado actual de empaques (comprometidos = reservados por pedidos pendientes):")
    for k, v in resumen_empaques(None).items():
        print(f"  {k}: disponibles={v.get('disponibles')} comprometidos={v.get('comprometidos')} libres={v.get('libres')}")


if __name__ == "__main__":
    main()
