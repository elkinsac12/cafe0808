"""Datos públicos para la landing. Solo nombre, presentación y precio: nunca costos."""
import threading
import time
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.database import db
from app.services.inventario import ahora, evaluar_stock, siguiente_consecutivo
from app.services.pedidos_web import MOLIENDAS, _limpio, armar_pedido

router = APIRouter(prefix="/api/public", tags=["público"])

_CACHE_SEG = 60
_cache = {"t": 0.0, "datos": None}
_lock = threading.Lock()


@router.get("/precios")
def precios_publicos(response: Response):
    """Precios vigentes del sistema. Se guardan 60 s en memoria para que muchas visitas
    a la landing no golpeen la base de datos."""
    with _lock:
        if _cache["datos"] is None or time.monotonic() - _cache["t"] > _CACHE_SEG:
            try:
                _cache["datos"] = [
                    {"nombre": p.get("nombre", ""), "gramaje": int(p.get("gramaje") or 0),
                     "precio": float(p.get("precio_venta") or 0)}
                    for p in db.productos.find({}, {"nombre": 1, "gramaje": 1, "precio_venta": 1})
                    if p.get("precio_venta")
                ]
            except Exception:
                _cache["datos"] = _cache["datos"] or []
            _cache["t"] = time.monotonic()
        datos = _cache["datos"]
    response.headers["Cache-Control"] = "public, max-age=60"
    return datos



# ---------------- Pedidos desde la landing ----------------
_LIMITE_IP, _VENTANA_IP = 5, 600          # 5 pedidos por IP cada 10 minutos
_LIMITE_GLOBAL, _VENTANA_GLOBAL = 60, 3600  # y 60 por hora en total
_intentos = {}
_global = []
_lock_pedidos = threading.Lock()


def _ip(request: Request) -> str:
    adelante = request.headers.get("x-forwarded-for", "")
    return (adelante.split(",")[0].strip() or (request.client.host if request.client else "?"))[:64]


def _permitido(ip: str) -> bool:
    ahora_t = time.monotonic()
    with _lock_pedidos:
        recientes = [t for t in _intentos.get(ip, []) if ahora_t - t < _VENTANA_IP]
        _global[:] = [t for t in _global if ahora_t - t < _VENTANA_GLOBAL]
        if len(recientes) >= _LIMITE_IP or len(_global) >= _LIMITE_GLOBAL:
            _intentos[ip] = recientes
            return False
        recientes.append(ahora_t)
        _intentos[ip] = recientes
        _global.append(ahora_t)
        if len(_intentos) > 2000:   # evita que el diccionario crezca sin límite
            for k in [k for k, v in _intentos.items() if not v or ahora_t - v[-1] > _VENTANA_IP]:
                _intentos.pop(k, None)
        return True


class LineaPedidoWeb(BaseModel):
    producto: str = Field(min_length=1, max_length=60)
    gramaje: int = Field(gt=0, le=10_000)
    cantidad: int = Field(gt=0, le=100)
    molienda: str = Field(default="Grano", max_length=20)


class PedidoWeb(BaseModel):
    ref: str = Field(pattern=r"^[A-Z0-9]{4,10}$")
    items: List[LineaPedidoWeb] = Field(min_length=1, max_length=20)
    nombre: Optional[str] = Field(default="", max_length=80)
    ciudad: Optional[str] = Field(default="", max_length=120)


@router.post("/pedido", status_code=201)
def registrar_pedido_web(data: PedidoWeb, request: Request):
    """Deja el pedido de la landing en el módulo Pedidos (estado Pendiente). El mensaje de WhatsApp lo abre la landing."""
    existente = db.cotizaciones.find_one({"ref_web": data.ref}, {"consecutivo_str": 1})
    if existente:   # el cliente tocó el botón varias veces: no se duplica
        return {"ok": True, "consecutivo": existente.get("consecutivo_str", "")}
    if not _permitido(_ip(request)):
        raise HTTPException(status_code=429, detail="Demasiados pedidos seguidos. Intenta de nuevo en unos minutos.")
    try:
        items, total, obs = armar_pedido(data.model_dump(), list(db.productos.find()))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    alcanza, faltantes = evaluar_stock(items)
    consecutivo = siguiente_consecutivo("cotizacion_num")
    db.cotizaciones.insert_one({
        "consecutivo_str": consecutivo,
        "fecha": (datetime.utcnow() - timedelta(hours=5)).strftime("%Y-%m-%d"),
        "cliente": _limpio(data.nombre, 60) or "Cliente Landing",
        "vendedor": "Landing",
        "tipo_pago": "Contado",
        "tipo_venta": "Normal",
        "estado": "Pendiente",
        "total_venta": total,
        "items": items,
        "sin_stock": not alcanza,
        "faltantes": faltantes,
        "origen": "Landing",
        "ref_web": data.ref,
        "ciudad": _limpio(data.ciudad, 80),
        "observaciones": obs,
        "creado_en": ahora(),
    })
    return {"ok": True, "consecutivo": consecutivo}
