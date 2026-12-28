"""Prepara los pares de traducción: resuelve con código lo que no necesita al modelo.

1. Lleva cada traducción a su entrada; si es una forma ("manzanas"), a su lema.
   Si no hay entrada vigente, queda sin_destino.
2. Unifica el par contado desde los dos lados (manzana → apple, apple → manzana).
3. Marca directa cuando las dos palabras tienen una sola acepción y se listan
   mutuamente.

El orden de proceso sale de la frecuencia (ver `resumen`), no se guarda acá.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass

from .base import Etapa

_VIGENTE = ("NOT EXISTS (SELECT 1 FROM depuracion d WHERE d.entidad = 'lema'"
            " AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')")


@dataclass
class _Fila:
    entrada: int
    n: int
    origen: int
    destino: int | None
    palabra: str
    sentido: str | None
    por_forma: bool
    estado: str = "modelo"


class Pares(Etapa):
    nombre = "pares"
    version = "2"
    descripcion = "Resuelve con código los pares de traducción que no necesitan al modelo."
    # Unificar mira todos los pares a la vez: es una sola entidad, entera o nada.
    entidades_sql = "SELECT 'todos' AS id"

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        filas = self._leer(conn)
        self._unificar(filas)
        self._directas(conn, filas)
        conn.execute("DELETE FROM par_traduccion")
        conn.executemany(
            "INSERT INTO par_traduccion VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ((f.entrada, f.n, f.origen, f.destino, f.palabra, f.sentido, int(f.por_forma), f.estado)
             for f in filas))

    def _leer(self, conn: sqlite3.Connection) -> list[_Fila]:
        cache: dict[tuple[str, str, str], tuple[int | None, bool]] = {}
        filas = []
        for e in conn.execute(
                "SELECT e.id, e.lema_id, l.pos, e.datos FROM entrada_origen e JOIN lema l"
                f" ON l.id = e.lema_id WHERE instr(e.datos, '\"translations\"') > 0 AND {_VIGENTE}"
                " ORDER BY e.id"):
            for n, t in enumerate(json.loads(e["datos"])["translations"]):
                palabra = t["word"].strip()
                clave = (palabra, t.get("lang_code") or t["code"], e["pos"])
                if clave not in cache:
                    cache[clave] = _destino(conn, *clave)
                destino, por_forma = cache[clave]
                filas.append(_Fila(e["id"], n, e["lema_id"], destino, palabra,
                                   t.get("sense") or t.get("sense_index"), por_forma,
                                   "modelo" if destino else "sin_destino"))
        return filas

    @staticmethod
    def _unificar(filas: list[_Fila]) -> None:
        # Dentro de un lado: misma acepción de origen y mismo destino.
        vistas = set()
        lados: dict[tuple[int, int], list[_Fila]] = defaultdict(list)
        for f in filas:
            if f.destino is None:
                continue
            clave = (f.entrada, f.destino, f.sentido)
            if clave in vistas:
                f.estado = "repetida"
            else:
                vistas.add(clave)
                lados[f.origen, f.destino].append(f)
        # Entre lados: si uno trae una sola fila, es alguna de las del otro. Con
        # varias en ambos no se sabe cuál es cuál, y no se unifica.
        for (a, b), ida in lados.items():
            vuelta = lados.get((b, a))
            if vuelta and a < b and min(len(ida), len(vuelta)) == 1:
                for f in ida if len(ida) < len(vuelta) else vuelta:
                    f.estado = "repetida"

    @staticmethod
    def _directas(conn: sqlite3.Connection, filas: list[_Fila]) -> None:
        listados = {(f.origen, f.destino) for f in filas if f.destino}
        cache: dict[int, bool] = {}

        def unica(lema_id: int) -> bool:
            if lema_id not in cache:
                cache[lema_id] = conn.execute(
                    "SELECT COUNT(*) FROM entrada_origen e JOIN acepcion_candidata a"
                    " ON a.entrada_id = e.id WHERE e.lema_id = ?"
                    " AND a.clase IN ('propia','abreviatura')", (lema_id,)).fetchone()[0] == 1
            return cache[lema_id]

        hechas = set()
        for f in filas:
            if (f.estado == "modelo" and (f.destino, f.origen) in listados
                    and unica(f.origen) and unica(f.destino)):
                # Con una sola acepción por lado, otra fila del mismo par no agrega nada.
                par = frozenset((f.origen, f.destino))
                f.estado = "repetida" if par in hechas else "directa"
                hechas.add(par)


def _destino(conn: sqlite3.Connection, palabra: str, idioma: str, pos: str) -> tuple[int | None, bool]:
    """Entrada vigente de la traducción, y si se llegó por una forma. Prefiere
    la misma categoría que el origen."""
    fila = conn.execute(
        f"SELECT l.id FROM lema l WHERE l.forma = ? AND l.idioma = ? AND {_VIGENTE}"
        " ORDER BY l.pos <> ?, l.id LIMIT 1", (palabra, idioma, pos)).fetchone()
    if fila:
        return fila[0], False
    fila = conn.execute(
        "SELECT l.id FROM lema o JOIN forma f ON f.lema_id = o.id JOIN lema l"
        f" ON l.id = f.destino_lema_id WHERE o.forma = ? AND o.idioma = ? AND {_VIGENTE}"
        " ORDER BY l.pos <> ?, l.id LIMIT 1", (palabra, idioma, pos)).fetchone()
    return (fila[0], True) if fila else (None, False)


def resumen(conn: sqlite3.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """Pares por estado y, de los que van al modelo, por franja de frecuencia:
    la de la palabra más frecuente del par."""
    estados = dict(conn.execute("SELECT estado, COUNT(*) FROM par_traduccion GROUP BY 1").fetchall())
    franjas: Counter[str] = Counter()
    for zo, fo, zd, fd in conn.execute(
            "SELECT o.zipf, o.franja, d.zipf, d.franja FROM par_traduccion p"
            " LEFT JOIN frecuencia_combinada o ON o.lema_id = p.origen_lema_id"
            " LEFT JOIN frecuencia_combinada d ON d.lema_id = p.destino_lema_id"
            " WHERE p.estado = 'modelo'"):
        franjas[max((zo or -99, fo), (zd or -99, fd), key=lambda x: x[0])[1] or "sin_dato"] += 1
    return estados, dict(franjas)
