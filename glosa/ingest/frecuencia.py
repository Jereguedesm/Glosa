"""Ingesta de listas de frecuencia.

ESTADO: pendiente. La fuente concreta se elige al implementarla y debe tener
licencia compatible con CC BY-SA 4.0 (se anota en config/idiomas.yaml).
Formato esperado: palabra y frecuencia (o rango) por línea.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def ingerir(conn: sqlite3.Connection, ruta: Path, idioma: str) -> int:
    raise NotImplementedError("La ingesta de frecuencias todavía no está implementada.")
