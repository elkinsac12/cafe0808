"""Análisis de ventas (solo administrador)."""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.database import db
from app.security import require_admin
from app.services.analisis import analizar_ventas
from app.services.inventario import costo_estimado, resumen_empaques, resumen_inventario

router = APIRouter(prefix="/api/analisis", tags=["análisis"], dependencies=[Depends(require_admin)])


@router.get("")
def analisis(dias: Optional[int] = Query(default=90, ge=0, le=3650)):
    """dias=0 analiza todo el historial."""
    filtro = {"tipo_venta": {"$nin": ["Anulado", "Obsequio"]}, "estado_despacho": {"$ne": "Anulado"}}
    if dias:
        desde = (datetime.utcnow() - timedelta(hours=5) - timedelta(days=dias)).strftime("%Y-%m-%d")
        filtro["fecha"] = {"$gte": desde}
    ventas = list(db.ventas.find(filtro, {
        "cliente": 1, "fecha": 1, "items": 1, "costo_estimado": 1, "tipo_venta": 1, "estado_despacho": 1}))
    resumen_cafe, resumen_emp = resumen_inventario(), resumen_empaques()
    productos = list(db.productos.find({}, {"nombre": 1, "costo_por_libra": 1}))
    return analizar_ventas(ventas, lambda it: costo_estimado([it], resumen_cafe, resumen_emp, productos))
