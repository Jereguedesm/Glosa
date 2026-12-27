"""Detección por código de definiciones circulares.

Una definición es candidata a circular si contiene el propio lema o una
palabra que comparte con él una raíz larga ("apabullante: que apabulla").
Es una heurística independiente del idioma: marca para revisar, no excluye.
La reescritura la hace después la etapa modelo_circulares.

Pendiente (etapa aparte, necesita mirar toda la base): ciclos de dos pasos,
donde A se define con B y B con A.
"""

from __future__ import annotations

import math
import re
import sqlite3
import unicodedata

from .base import Etapa

CRITERIO = "definicion_circular"
_PALABRA = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", re.UNICODE)


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _prefijo_comun(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def raiz_minima(lema: str, palabra: str) -> int:
    """Largo mínimo de prefijo compartido para considerar que dos palabras se
    derivan una de otra: el 60 % de la más corta, y nunca menos de 4 letras."""
    return max(4, math.ceil(0.6 * min(len(lema), len(palabra))))


def coincidencias(lema: str, definicion: str) -> list[str]:
    """Palabras de la definición que repiten el lema o comparten su raíz."""
    if not lema or not definicion:
        return []
    lema_n = _normalizar(lema.strip())
    def_n = _normalizar(definicion)
    if " " in lema_n:  # locución: buscar la locución entera
        return [lema] if re.search(rf"\b{re.escape(lema_n)}\b", def_n) else []
    encontradas = []
    for palabra in _PALABRA.findall(def_n):
        if palabra == lema_n:
            encontradas.append(palabra)
        elif (len(lema_n) >= 4 and len(palabra) >= 4
              and _prefijo_comun(palabra, lema_n) >= raiz_minima(lema_n, palabra)):
            encontradas.append(palabra)
    return encontradas


def es_circular(lema: str, definicion: str) -> bool:
    return bool(coincidencias(lema, definicion))


class Circulares(Etapa):
    nombre = "circulares"
    version = "1"
    descripcion = "Marca para revisar las definiciones que contienen el lema o su raíz."
    entidades_sql = (
        "SELECT a.id AS id FROM acepcion a JOIN lema l ON l.id = a.lema_id"
        " WHERE a.definicion IS NOT NULL AND a.idioma_def = l.idioma"
        " ORDER BY a.id"
    )

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        fila = conn.execute(
            "SELECT l.forma, a.definicion FROM acepcion a JOIN lema l ON l.id = a.lema_id"
            " WHERE a.id = ?",
            (entidad_id,),
        ).fetchone()
        encontradas = coincidencias(fila["forma"], fila["definicion"])
        if encontradas:
            conn.execute(
                "INSERT INTO depuracion"
                " (entidad, entidad_id, criterio, detalle, efecto, etapa, version_etapa)"
                " VALUES ('acepcion', ?, ?, ?, 'revisar', ?, ?)"
                " ON CONFLICT (entidad, entidad_id, criterio) DO UPDATE SET"
                "   detalle = excluded.detalle, version_etapa = excluded.version_etapa,"
                "   marcado_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
                (entidad_id, CRITERIO, ", ".join(encontradas), self.nombre, self.version),
            )
        else:
            # Las marcas se recalculan en cada versión; las entradas nunca se borran.
            conn.execute(
                "DELETE FROM depuracion WHERE entidad = 'acepcion' AND entidad_id = ?"
                " AND criterio = ? AND etapa = ?",
                (entidad_id, CRITERIO, self.nombre),
            )
