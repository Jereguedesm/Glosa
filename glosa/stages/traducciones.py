"""Pares de traducción → acepciones: los directos se guardan sin modelo."""

from __future__ import annotations

import json
import re
import sqlite3

from .base import Etapa

_PALABRA = re.compile(r"\w{3,}")


def _numeros(sentido: str) -> set[str]:
    """"1,3" y "2-4" → los números de acepción que abarcan."""
    numeros = set(re.findall(r"[\d.]+", sentido))
    for a, b in re.findall(r"(\d+)\s*[-–]\s*(\d+)", sentido):
        numeros |= {str(n) for n in range(int(a), min(int(b), int(a) + 50) + 1)}
    return numeros


def acepciones_de_lema(conn: sqlite3.Connection, lema_id: int) -> list[tuple[str, str]]:
    return [tuple(f) for f in conn.execute(
        "SELECT id, definicion FROM acepcion WHERE lema_id = ? AND definicion IS NOT NULL"
        " ORDER BY orden", (lema_id,))]


def acepciones_de_origen(conn: sqlite3.Connection, entrada_id: int,
                         sentido: str | None) -> list[tuple[str, str]]:
    """Acepciones que pueden ser la del par: las que identifica el número o la
    glosa que da la fuente, y si no, todas.

    Sin glosa se miran todas las entradas de la palabra, la propia primero: la
    fuente numera cada etimología desde 1 y a veces la tabla quedó en otra."""
    con_glosa = bool(sentido) and any(c.isalpha() for c in sentido)
    filas = conn.execute(
        "SELECT a.id, a.definicion, c.datos FROM entrada_origen e"
        + (" JOIN entrada_origen x ON x.id = e.id" if con_glosa else
           " JOIN lema le ON le.id = e.lema_id JOIN lema lx ON lx.forma = le.forma AND lx.idioma = le.idioma"
           " JOIN entrada_origen x ON x.lema_id = lx.id AND +x.fuente_id = e.fuente_id")
        + " JOIN acepcion_candidata c ON c.entrada_id = x.id JOIN fuente u ON u.id = c.fuente_id"
        " JOIN acepcion_origen o ON o.fuente_nombre = u.nombre AND o.clave = c.clave"
        " JOIN acepcion a ON a.id = o.acepcion_id"
        " WHERE e.id = ? AND a.definicion IS NOT NULL ORDER BY x.id <> e.id, x.id, c.orden",
        (entrada_id,)).fetchall()
    todas = [(f[0], f[1]) for f in filas]
    if len(todas) < 2 or not sentido:
        return todas
    if not con_glosa:
        numeros = _numeros(sentido)
        return [(f[0], f[1]) for f in filas
                if json.loads(f[2]).get("sense_index") in numeros] or todas
    buscadas = set(_PALABRA.findall(sentido.casefold()))
    if not buscadas:
        return todas
    puntos = sorted(((len(buscadas & set(_PALABRA.findall(d.casefold()))) / len(buscadas), -i)
                     for i, (_, d) in enumerate(todas)), reverse=True)
    if puntos[0][0] >= 0.6 and puntos[0][0] - puntos[1][0] >= 0.3:
        return [todas[-puntos[0][1]]]
    return [todas[-i] for _, i in puntos]       # primero las más parecidas a la glosa


class Traducciones(Etapa):
    nombre = "traducciones"
    version = "1"
    descripcion = "Guarda como equivalencia directa los pares que el código pudo resolver."
    por_transaccion = 500
    entidades_sql = ("SELECT entrada_id || ':' || fila AS id FROM par_traduccion"
                     " WHERE estado = 'directa' ORDER BY entrada_id, fila")

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        entrada, fila = map(int, entidad_id.split(":"))
        p = conn.execute(
            "SELECT p.origen_lema_id, p.destino_lema_id, e.fuente_id FROM par_traduccion p"
            " JOIN entrada_origen e ON e.id = p.entrada_id WHERE p.entrada_id = ? AND p.fila = ?",
            (entrada, fila)).fetchone()
        origen = acepciones_de_lema(conn, p["origen_lema_id"])
        destino = acepciones_de_lema(conn, p["destino_lema_id"])
        if len(origen) != 1 or len(destino) != 1:
            raise ValueError("un par directo tiene que tener una acepción por lado")
        conn.execute(
            "INSERT INTO traduccion (origen_id, destino_id, destino_lema_id, categoria, estado,"
            " origen, fuente_id) VALUES (?, ?, ?, 'directa', 'confirmada', 'heuristica', ?)"
            " ON CONFLICT (origen_id, destino_id, destino_lema_id) DO NOTHING",
            (origen[0][0], destino[0][0], p["destino_lema_id"], p["fuente_id"]))
