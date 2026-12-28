"""Ingesta de listas de frecuencia: "palabra cantidad" por línea.

La lista cuenta palabras sueltas, tal como aparecen en los textos. La frecuencia
de una entrada suma la de su lema y la de sus formas ("correr" + "corrió" +
"corriendo"...), así que esta ingesta va después de la etapa normalizacion.

Límites de la fuente: no distingue categorías ("vino" suma para el sustantivo y
para "venir"), no cuenta locuciones y no separa mayúsculas. Sin dato no quiere
decir que la palabra no se use.
"""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from .. import db
from ..config import Config
from .comun import registrar_fuente, sha256_de
from .kaikki import IngestaError


def leer(ruta: Path) -> dict[str, int]:
    cuentas: dict[str, int] = {}
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            palabra, _, n = linea.strip().rpartition(" ")
            if palabra and n.isdigit():
                palabra = palabra.casefold()
                cuentas[palabra] = cuentas.get(palabra, 0) + int(n)
    return cuentas


def ingerir(conn: sqlite3.Connection, ruta: Path, idioma: str, cfg: Config,
            fecha: str | None = None) -> int:
    """Carga la frecuencia de los lemas del idioma. Devuelve cuántos tienen dato."""
    if not ruta.is_file():
        raise IngestaError(f"no existe el archivo {ruta}")
    if idioma not in {i.codigo for i in cfg.activos}:
        raise IngestaError(f"el idioma '{idioma}' no está activo en la configuración")
    if conn.execute("SELECT 1 FROM lema WHERE idioma = ? LIMIT 1", (idioma,)).fetchone() and not (
            conn.execute("SELECT 1 FROM etapa_estado WHERE etapa = 'normalizacion' LIMIT 1").fetchone()):
        raise IngestaError("primero corré la etapa normalizacion: hacen falta las formas de cada lema")
    datos = cfg.idiomas[idioma].fuentes.get("frecuencia") or {}
    nombre, licencia = datos.get("nombre"), datos.get("licencia")
    if not nombre or not licencia or "por-definir" in (nombre, licencia):
        raise IngestaError(f"falta nombre o licencia de la fuente frecuencia de '{idioma}'")
    cuentas = leer(ruta)
    total = sum(cuentas.values())
    if not total:
        raise IngestaError(f"{ruta} no tiene líneas 'palabra cantidad'")

    # Cada lema junta sus formas distintas; el set evita contar dos veces una
    # forma que figura con varias categorías.
    palabras: dict[int, set[str]] = {}
    for lema_id, forma in conn.execute(
            "SELECT id, forma FROM lema l WHERE idioma = ? AND NOT EXISTS (SELECT 1 FROM depuracion d"
            " WHERE d.entidad = 'lema' AND d.entidad_id = CAST(l.id AS TEXT)"
            " AND d.efecto = 'excluir')", (idioma,)):
        palabras[lema_id] = {forma.casefold()}
    for destino, forma in conn.execute(
            "SELECT f.destino_lema_id, l.forma FROM forma f JOIN lema l ON l.id = f.lema_id"
            " WHERE f.destino_lema_id IS NOT NULL AND l.idioma = ?", (idioma,)):
        if destino in palabras:
            palabras[destino].add(forma.casefold())
    suma = {i: sum(cuentas.get(p, 0) for p in ps) for i, ps in palabras.items()}
    rangos = {n: r for r, n in enumerate(sorted({n for n in suma.values() if n}, reverse=True), 1)}
    filas = [(i, rangos[n], n * 1e6 / total) for i, n in suma.items() if n]

    with db.transaccion(conn):
        fuente_id = registrar_fuente(conn, nombre=nombre, licencia=licencia, idioma=idioma,
                                     url=datos.get("url"), fecha_volcado=fecha,
                                     sha256=sha256_de(ruta))
        conn.execute("DELETE FROM frecuencia WHERE fuente_id = ?", (fuente_id,))
        conn.executemany("INSERT INTO frecuencia (lema_id, fuente_id, rango, por_millon)"
                         f" VALUES (?, {int(fuente_id)}, ?, ?)", filas)
    return len(filas)


def zipf(por_millon: float) -> float:
    """Escala logarítmica: 1 es una vez cada 100 millones de palabras; 6, mil por millón."""
    return math.log10(por_millon) + 3


def cortes(conn: sqlite3.Connection, minimos: list[float]) -> list[tuple[str, int, int, list[int]]]:
    """Por idioma: entradas de una palabra, locuciones, y cuántas de las primeras
    quedarían con cada mínimo de zipf. Solo informa, no marca nada."""
    salida = []
    for (idioma,) in conn.execute("SELECT codigo FROM idioma ORDER BY codigo").fetchall():
        filas = conn.execute(
            "SELECT instr(l.forma, ' ') > 0, (SELECT MAX(f.por_millon) FROM frecuencia f"
            " WHERE f.lema_id = l.id) FROM lema l WHERE l.idioma = ? AND NOT EXISTS ("
            "SELECT 1 FROM depuracion d WHERE d.entidad = 'lema'"
            " AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')", (idioma,)).fetchall()
        valores = [f[1] for f in filas if not f[0]]
        salida.append((idioma, len(valores), len(filas) - len(valores),
                       [sum(v is not None and zipf(v) >= m for v in valores) for m in minimos]))
    return salida
