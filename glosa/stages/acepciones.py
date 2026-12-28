"""Emite las acepciones definitivas, con ID fijo, a partir de las candidatas.

De cada lema vigente entran las acepciones que definen algo. Si no tiene
ninguna, entran las que haya (variantes sin destino, sin definición), para que
la palabra no desaparezca; las vacías quedan marcadas `sin_definicion`.

El ID de una acepción ya conocida se reusa por su clave de origen. Si la clave
cambió porque la fuente retocó el texto, se busca por parecido entre las que el
volcado nuevo ya no trae: muy parecida, mismo ID; dudosa, ID nuevo y marca.
"""

from __future__ import annotations

import json
import sqlite3
from difflib import SequenceMatcher

from .. import ids
from .base import Etapa

SEGURO, DUDOSO = 0.9, 0.6


class Acepciones(Etapa):
    nombre = "acepciones"
    version = "1"
    descripcion = "Crea las acepciones y les asigna ID, reusando el que ya tenían."
    por_transaccion = 500
    entidades_sql = (
        "SELECT l.id AS id FROM lema l WHERE NOT EXISTS (SELECT 1 FROM depuracion d"
        " WHERE d.entidad = 'lema' AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')"
        " ORDER BY l.id"
    )

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        lema_id = int(entidad_id)
        candidatas = conn.execute(
            "SELECT a.id, a.clave, a.definicion, a.idioma_def, a.datos, a.clase, a.fuente_id,"
            " u.nombre AS fuente FROM entrada_origen e JOIN acepcion_candidata a ON a.entrada_id = e.id"
            " JOIN fuente u ON u.id = a.fuente_id WHERE e.lema_id = ?"
            # De cada fuente, solo su último volcado.
            " AND NOT EXISTS (SELECT 1 FROM fuente n WHERE n.nombre = u.nombre AND n.id > u.id)"
            " ORDER BY a.fuente_id, e.id, a.orden", (lema_id,)).fetchall()
        utiles = [c for c in candidatas if c["clase"] in ("propia", "abreviatura")] or candidatas
        claves = {(c["fuente"], c["clave"]) for c in candidatas}
        sueltas = {f["id"]: f["definicion"] for f in conn.execute(
            "SELECT a.id, a.definicion, o.fuente_nombre, o.clave FROM acepcion a"
            " JOIN acepcion_origen o ON o.acepcion_id = a.id WHERE a.lema_id = ?", (lema_id,))
            if (f["fuente_nombre"], f["clave"]) not in claves and f["definicion"]}
        for orden, c in enumerate(utiles):
            self._guardar(conn, lema_id, orden, c, sueltas)

    def _guardar(self, conn: sqlite3.Connection, lema_id: int, orden: int, c: sqlite3.Row,
                 sueltas: dict[str, str]) -> None:
        aid = ids.id_para_origen(conn, c["fuente"], c["clave"])
        duda = None
        if aid is None and sueltas and c["definicion"]:
            parecido, otra = max((SequenceMatcher(None, c["definicion"], d).ratio(), i)
                                 for i, d in sueltas.items())
            if parecido >= SEGURO:
                aid = otra
                del sueltas[otra]
            elif parecido >= DUDOSO:
                duda = f"se parece ({parecido:.2f}) a {otra}, que la fuente ya no trae"
        if aid is None:
            aid = ids.emitir(conn)
        conn.execute(
            "INSERT INTO acepcion (id, lema_id, orden, definicion, idioma_def, fuente_id)"
            " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET orden = excluded.orden,"
            " definicion = excluded.definicion, fuente_id = excluded.fuente_id"
            " WHERE origen = 'fuente'",
            (aid, lema_id, orden, c["definicion"], c["idioma_def"], c["fuente_id"]))
        conn.execute(
            "INSERT INTO acepcion_origen (fuente_nombre, clave, acepcion_id, visto_en)"
            " VALUES (?, ?, ?, ?) ON CONFLICT (fuente_nombre, clave) DO UPDATE SET"
            " visto_en = excluded.visto_en", (c["fuente"], c["clave"], aid, c["fuente_id"]))
        _marcar(conn, self, aid, "posible_misma_acepcion", "revisar", duda)
        _marcar(conn, self, aid, "sin_definicion", "excluir",
                None if c["definicion"] else "la fuente no trae definición")

        conn.execute("DELETE FROM marca WHERE acepcion_id = ? AND fuente_id IN"
                     " (SELECT id FROM fuente WHERE nombre = ?)", (aid, c["fuente"]))
        conn.execute("INSERT OR IGNORE INTO marca (acepcion_id, tipo, valor, fuente_id)"
                     " SELECT ?, tipo, valor, ? FROM marca_candidata WHERE candidata_id = ?",
                     (aid, c["fuente_id"], c["id"]))
        for ejemplo in json.loads(c["datos"]).get("examples", []):
            texto = ejemplo["text"].strip()
            if texto:
                conn.execute(
                    "INSERT INTO ejemplo (acepcion_id, texto, origen, fuente_id)"
                    " SELECT :a, :t, 'fuente', :f WHERE NOT EXISTS (SELECT 1 FROM ejemplo"
                    " WHERE acepcion_id = :a AND texto = :t)",
                    {"a": aid, "t": texto, "f": c["fuente_id"]})


def _marcar(conn: sqlite3.Connection, etapa: Etapa, aid: str, criterio: str, efecto: str,
            detalle: str | None) -> None:
    """Pone la marca, o la saca si `detalle` es None."""
    if detalle is None:
        conn.execute("DELETE FROM depuracion WHERE entidad = 'acepcion' AND entidad_id = ?"
                     " AND criterio = ? AND etapa = ?", (aid, criterio, etapa.nombre))
        return
    conn.execute(
        "INSERT INTO depuracion (entidad, entidad_id, criterio, detalle, efecto, etapa, version_etapa)"
        " VALUES ('acepcion', ?, ?, ?, ?, ?, ?) ON CONFLICT (entidad, entidad_id, criterio)"
        " DO UPDATE SET detalle = excluded.detalle, version_etapa = excluded.version_etapa",
        (aid, criterio, detalle, efecto, etapa.nombre, etapa.version))
