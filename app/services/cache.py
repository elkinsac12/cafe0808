"""Caché de cálculos pesados (inventario, empaques, compromisos) y de la sesión del usuario.

Los resúmenes de inventario recorren TODAS las ventas y compras en cada petición. Aquí se guardan en memoria y se
descartan en cuanto cualquier escritura cambia los datos:

- Cada escritura (POST/PUT/DELETE exitosa) sube un contador compartido en MongoDB (db.configuracion "version_datos").
  Los dos procesos del servidor leen ese mismo contador, así que ninguno sirve datos viejos tras una escritura.
- Mientras una petición es una escritura, el caché se salta: las validaciones de stock siempre usan datos frescos.
- El contador se consulta como máximo cada 2 segundos por proceso (1 lectura barata en vez de ~10 consultas).
"""
import contextvars
import copy
import functools
import threading
import time

from app.database import db

_ID = "version_datos"
_TTL_VERSION = 2.0      # segundos entre lecturas del contador
_TTL_USUARIO = 10.0     # segundos que se recuerda a un usuario ya validado

fresco = contextvars.ContextVar("fresco", default=False)

_lock = threading.Lock()
_valores = {}
_ver = {"v": None, "t": 0.0}
_usuarios = {}


def _leer_version() -> int:
    doc = db.configuracion.find_one({"_id": _ID}, {"v": 1}) or {}
    return int(doc.get("v", 0))


def version_datos() -> int:
    ahora = time.monotonic()
    with _lock:
        if _ver["v"] is not None and ahora - _ver["t"] < _TTL_VERSION:
            return _ver["v"]
    v = _leer_version()
    with _lock:
        _ver["v"], _ver["t"] = v, ahora
    return v


def invalidar():
    """Llamar después de cualquier escritura: sube el contador y vacía lo guardado."""
    db.configuracion.update_one({"_id": _ID}, {"$inc": {"v": 1}}, upsert=True)
    with _lock:
        _valores.clear()
        _usuarios.clear()
        _ver["v"] = None


def cacheado(fn):
    """Guarda el resultado de fn por (argumentos, versión de datos). Devuelve copias para que nadie lo altere."""
    @functools.wraps(fn)
    def envoltura(*args, **kwargs):
        if fresco.get():
            return fn(*args, **kwargs)
        clave = (fn.__name__, args, tuple(sorted(kwargs.items())))
        ver = version_datos()
        with _lock:
            hit = _valores.get(clave)
        if hit and hit[0] == ver:
            return copy.deepcopy(hit[1])
        valor = fn(*args, **kwargs)
        with _lock:
            _valores[clave] = (ver, copy.deepcopy(valor))
            if len(_valores) > 200:
                _valores.clear()
        return valor
    return envoltura


# ---- Usuario de la sesión: evita una consulta a la base por cada petición ----

def usuario_en_cache(user_id: str):
    with _lock:
        hit = _usuarios.get(user_id)
    if hit and time.monotonic() - hit[0] < _TTL_USUARIO:
        return hit[1]
    return None


def guardar_usuario(user_id: str, user: dict):
    with _lock:
        _usuarios[user_id] = (time.monotonic(), user)
        if len(_usuarios) > 100:
            _usuarios.clear()
