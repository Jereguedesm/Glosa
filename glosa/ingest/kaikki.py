"""Ingesta de volcados de Wiktionary extraídos por wiktextract (kaikki.org).

ESTADO: pendiente de implementar. Corre en la PC, con el volcado ya bajado a
data/raw/ (ver docs/ingesta.md). Este módulo fija la interfaz.

Formato esperado: JSONL, una entrada por línea, con campos como
`word`, `lang_code`, `pos`, `etymology_number`, `senses` (cada una con
`glosses`, `tags`, `examples`, `synonyms`, `antonyms`, a veces `senseid`) y
`translations` (con `word`, `lang_code`, `sense`).

Plan de implementación:
  1. Registrar el volcado en `fuente` (nombre lógico de config/idiomas.yaml,
     sha256 del archivo y fecha declarada).
  2. Leer en streaming (los volcados pesan GB) y filtrar por lang_code.
  3. Guardar lemas con pos mapeado a UPOS (glosa.ingest.pos).
  4. Guardar cada sense como acepción candidata, con su clave de origen:
     `<word>|<pos>|<etymology_number>|<senseid o hash de la glosa normalizada>`.
     La asignación de ID la hace la etapa `acepciones` consultando
     acepcion_origen, para no renumerar entre volcados.
  5. Ingesta reanudable: guardar cada N líneas el desplazamiento leído en
     etapa_estado (etapa 'ingest:<fuente>') dentro de la misma transacción.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def ingerir(conn: sqlite3.Connection, ruta: Path, idioma: str) -> int:
    raise NotImplementedError(
        "La ingesta de kaikki todavía no está implementada: corre en la PC, "
        "con el volcado en data/raw/. Ver docs/ingesta.md."
    )
