"""Pares de traducción → acepciones: los directos se guardan sin modelo."""

from __future__ import annotations

import json
import re
import sqlite3

from .base import Etapa

_PALABRA = re.compile(r"\w{3,}")


def acepciones_de_lema(conn: sqlite3.Connection, lema_id: int) -> list[tuple[str, str]]:
    return [tuple(f) for f in conn.execute(
        "SELECT id, definicion FROM acepcion WHERE lema_id = ? AND definicion IS NOT NULL"
        " ORDER BY orden", (lema_id,))]


def acepciones_de_origen(conn: sqlite3.Connection, entrada_id: int,
                         sentido: str | None) -> list[tuple[str, str]]:
    """Acepciones de la entrada que pueden ser la del par: una sola si el número
    o la glosa que da la fuente la identifican, y si no, todas."""
    filas = conn.execute(
        "SELECT a.id, a.definicion, c.datos FROM acepcion_candidata c JOIN fuente u ON u.id = c.fuente_id"
        " JOIN acepcion_origen o ON o.fuente_nombre = u.nombre AND o.clave = c.clave"
        " JOIN acepcion a ON a.id = o.acepcion_id"
        " WHERE c.entrada_id = ? AND a.definicion IS NOT NULL ORDER BY c.orden", (entrada_id,)).fetchall()
    todas = [(f[0], f[1]) for f in filas]
    if len(todas) < 2 or not sentido:
        return todas
    numeros = {n for n in re.split(r"[^\w.]+", sentido) if n}
    por_numero = [(f[0], f[1]) for f in filas if json.loads(f[2]).get("sense_index") in numeros]
    if por_numero:
        return por_numero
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
