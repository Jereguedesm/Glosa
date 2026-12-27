"""Utilidades compartidas por los ingestores."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path


def sha256_de(ruta: str | Path, bloque: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while trozo := f.read(bloque):
            h.update(trozo)
    return h.hexdigest()


def registrar_fuente(
    conn: sqlite3.Connection,
    *,
    nombre: str,
    licencia: str,
    idioma: str | None = None,
    url: str | None = None,
    fecha_volcado: str | None = None,
    sha256: str | None = None,
) -> int:
    """Registra un volcado en la tabla fuente (o devuelve el ya registrado)."""
    fila = conn.execute(
        "SELECT id FROM fuente WHERE nombre = ? AND sha256 IS ?", (nombre, sha256)
    ).fetchone()
    if fila:
        return fila[0]
    return conn.execute(
        "INSERT INTO fuente (nombre, idioma, url, licencia, fecha_volcado, sha256)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (nombre, idioma, url, licencia, fecha_volcado, sha256),
    ).lastrowid
