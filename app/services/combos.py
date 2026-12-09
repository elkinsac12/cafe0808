"""Combo Navideño: prensa francesa + café de 250 g + caja de regalo + relleno + postal.

El café sale del inventario como cualquier bolsa de 250 g (café, bolsa y etiqueta). El resto del combo
(prensa, caja, relleno y postal) se maneja como un solo "kit" con un costo fijo editable.
La configuración (costo del kit y precio de venta por variedad) vive en db.configuracion, documento "combos".
"""
from app.database import db

ETIQUETA_COMBO = "Combo Navideño"
_ID = "combos"
_DEFECTO = {
    "kit_costo": 27500.0,
    "precios": {"BLEND": 61000.0, "CHIROSO": 68000.0, "BOURBON ROSADO": 73000.0},
}


def _norm(nombre: str) -> str:
    return " ".join(str(nombre or "").upper().split())


def config_combos() -> dict:
    doc = db.configuracion.find_one({"_id": _ID}) or {}
    precios = dict(_DEFECTO["precios"])
    precios.update({_norm(k): float(v) for k, v in (doc.get("precios") or {}).items()})
    return {"kit_costo": float(doc.get("kit_costo", _DEFECTO["kit_costo"])), "precios": precios}


def guardar_config_combos(kit_costo: float, precios: dict) -> dict:
    db.configuracion.update_one(
        {"_id": _ID},
        {"$set": {"kit_costo": float(kit_costo), "precios": {_norm(k): float(v) for k, v in precios.items()}}},
        upsert=True,
    )
    return config_combos()


def precio_combo(nombre_cafe: str, cfg: dict = None) -> float:
    cfg = cfg or config_combos()
    return float(cfg["precios"].get(_norm(nombre_cafe), 0.0))
