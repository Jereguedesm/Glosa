"""Registro, uso y región de cada acepción, según las etiquetas de la fuente.

Va por acepción y no por palabra: "bancar" es coloquial solo en uno de sus
sentidos. Las equivalencias están en config/marcas.yaml.
"""

from __future__ import annotations

import json
import sqlite3

import yaml

from ..db import RAIZ
from .base import Etapa


def cargar_marcas() -> dict[str, tuple[str, str]]:
    """Etiqueta de la fuente → (tipo, valor)."""
    with open(RAIZ / "config" / "marcas.yaml", encoding="utf-8") as f:
        datos = yaml.safe_load(f)
    return {etiqueta: (tipo, str(valor)) for tipo, m in datos.items() for etiqueta, valor in m.items()}


class Registro(Etapa):
    nombre = "registro"
    version = "1"
    descripcion = "Marca registro, uso y región de cada acepción según las etiquetas de la fuente."
    por_transaccion = 1000
    entidades_sql = (
        "SELECT l.id AS id FROM lema l WHERE NOT EXISTS (SELECT 1 FROM depuracion d"
        " WHERE d.entidad = 'lema' AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')"
        " ORDER BY l.id"
    )
    _marcas: dict[str, tuple[str, str]] | None = None

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        if self._marcas is None:
            self._marcas = cargar_marcas()
        for c in conn.execute(
                "SELECT a.id, a.datos FROM entrada_origen e JOIN acepcion_candidata a"
                " ON a.entrada_id = e.id WHERE e.lema_id = ?", (int(entidad_id),)).fetchall():
            datos = json.loads(c["datos"])
            marcas = {self._marcas[t] for t in datos.get("tags", []) + datos.get("raw_tags", [])
                      if t in self._marcas}
            conn.execute("DELETE FROM marca_candidata WHERE candidata_id = ?", (c["id"],))
            conn.executemany("INSERT INTO marca_candidata VALUES (?, ?, ?)",
                             [(c["id"], *m) for m in sorted(marcas)])
