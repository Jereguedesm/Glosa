"""Traducciones a todos los idiomas, desde un volcado que ya se ingirió.

La ingesta guarda solo las traducciones a los idiomas activos. Esta segunda pasada
suma las demás para las entradas que participan de algún par de traducción."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Callable

from .. import db
from .kaikki import IngestaError, _abrir, _json, sha256_de

LOTE = 2000


def _agrupar(entrada: dict) -> dict[str, dict[str, list[str]]]:
    """{sentido: {idioma: [palabras]}}; "#2" es la tercera acepción de la entrada."""
    salida: dict[str, dict[str, list[str]]] = {}

    def sumar(sentido: str, t: dict) -> None:
        if t.get("word") and (idioma := t.get("lang_code") or t.get("code")):
            salida.setdefault(sentido, {}).setdefault(idioma, []).append(t["word"])

    for t in entrada.get("translations") or []:
        sumar(t.get("sense") or t.get("sense_index") or "", t)
    for i, sense in enumerate(entrada.get("senses") or []):
        for t in sense.get("translations") or []:
            sumar(f"#{i}", t)
    return salida


def ingerir(conn: sqlite3.Connection, ruta: Path,
            al_avanzar: Callable[[int, int], None] | None = None) -> int:
    """Cuántas entradas quedaron con traducciones. Repetirla da lo mismo."""
    if not ruta.is_file():
        raise IngestaError(f"no existe el archivo {ruta}")
    fuente = conn.execute("SELECT id FROM fuente WHERE sha256 = ?", (sha256_de(ruta),)).fetchone()
    if not fuente:
        raise IngestaError("ese volcado no es ninguno de los ya ingeridos")
    faltan = dict(conn.execute(
        "SELECT e.desplazamiento, e.id FROM entrada_origen e WHERE e.fuente_id = ? AND e.lema_id IN"
        " (SELECT origen_lema_id FROM par_traduccion UNION SELECT destino_lema_id FROM par_traduccion)",
        (fuente[0],)).fetchall())
    total, hechas, donde = len(faltan), 0, 0
    lote: list[tuple[int, str]] = []

    def guardar() -> None:
        with db.transaccion(conn):
            conn.executemany("INSERT INTO entrada_traducciones (entrada_id, datos) VALUES (?, ?)"
                             " ON CONFLICT (entrada_id) DO UPDATE SET datos = excluded.datos", lote)
        lote.clear()

    with _abrir(ruta) as f:
        while faltan and (linea := f.readline()):
            entrada_id = faltan.pop(donde, None)
            donde += len(linea)
            if entrada_id is None or b'"translations"' not in linea:
                continue
            if datos := _agrupar(json.loads(linea)):
                lote.append((entrada_id, _json(datos)))
                hechas += 1
                if len(lote) >= LOTE:
                    guardar()
                    if al_avanzar:
                        al_avanzar(total - len(faltan), total)
    guardar()
    return hechas
