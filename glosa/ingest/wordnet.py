"""Ingesta opcional de WordNets con enlaces a CILI (Open English WordNet,
MCR para español; más adelante OdeNet para alemán y OpenWordnet-PT).

ESTADO: pendiente. Sirve para completar acepcion.cili y así enlazar
acepciones entre idiomas sin depender solo de las tablas de traducción.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def ingerir(conn: sqlite3.Connection, ruta: Path, idioma: str) -> int:
    raise NotImplementedError("La ingesta de WordNet todavía no está implementada.")
