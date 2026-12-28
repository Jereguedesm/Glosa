"""Detección por código de definiciones circulares.

Que una definición use una palabra de la familia del lema no la hace mala.
Cada una cae en una de estas clases:

  * correcta: además de esa palabra dice algo ("acebal: sitio poblado de acebos");
  * enlace:   es una fórmula vacía ("que apabulla"), pero la palabra base está
              bien definida: se enlaza y se muestran juntas;
  * modelo:   fórmula vacía y ninguna base que la explique, ni siquiera siguiendo
              la cadena. Conserva su definición y se marca para revisar. Si la
              palabra base está en el diccionario pero sin definición, además se
              enlaza ("equiparse: equipar (uso pronominal)").

Las palabras que no dicen nada por sí solas ("acción", "relativo") salen de
`palabras_vacias`, en config/idiomas.yaml.
"""

from __future__ import annotations

import math
import re
import sqlite3
import unicodedata
from collections import defaultdict
from typing import Iterable, Mapping, NamedTuple

from .. import config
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


class Definicion(NamedTuple):
    clave: str
    lema_id: int
    lema: str
    idioma: str
    texto: str


def es_vacia(texto: str, familia: Iterable[str], vacias: frozenset[str]) -> bool:
    """Sin las palabras de la familia ni las vacías, ¿no queda nada?"""
    fuera = set(familia)
    return not any(p not in fuera and p not in vacias and len(p) > 2
                   for p in _PALABRA.findall(_normalizar(texto)))


def clasificar(
    definiciones: Iterable[Definicion],
    destinos: Mapping[tuple[str, str], set[str]],
    vacias: Mapping[str, frozenset[str]],
    sin_definir: Mapping[tuple[str, str], int] = {},
) -> dict[str, tuple[str, list[int]]]:
    """Clase y lemas base de cada definición que usa una palabra de su familia.

    `destinos` lleva cada forma flexionada, normalizada, a sus lemas: "apabulla"
    no es una entrada, "apabullar" sí. `sin_definir` son las entradas que la
    fuente trae sin definición. Las que no usan su familia no aparecen.
    """
    explica: dict[tuple[str, str], int] = {}    # palabra → lema que la explica
    propias: set[tuple[str, str]] = set()       # las que tienen definición propia
    clases: dict[str, tuple[str, list[int]]] = {}
    formulas = []
    for d in definiciones:
        nodo = (d.idioma, _normalizar(d.lema))
        familia = coincidencias(d.lema, d.texto)
        if familia and es_vacia(d.texto, familia, vacias.get(d.idioma, frozenset())):
            bases = sorted({(d.idioma, x) for p in familia for x in
                            {_normalizar(p)} | destinos.get((d.idioma, _normalizar(p)), set())})
            formulas.append((d, nodo, bases))
            continue
        propias.add(nodo)
        explica.setdefault(nodo, d.lema_id)
        if familia:
            clases[d.clave] = ("correcta", [])

    def utiles(nodo, bases):
        # La propia palabra solo vale si otra entrada suya la define de verdad.
        return [b for b in bases if b in explica and (b != nodo or b in propias)]

    while True:     # una fórmula explicada por su base explica a su vez a otras
        nuevas = {nodo: d.lema_id for d, nodo, bases in formulas
                  if nodo not in explica and utiles(nodo, bases)}
        if not nuevas:
            break
        explica.update(nuevas)
    for d, nodo, bases in formulas:
        lemas = sorted({explica[b] for b in utiles(nodo, bases)})
        clases[d.clave] = ("enlace", lemas) if lemas else (
            "modelo", sorted({sin_definir[b] for b in bases if b in sin_definir and b != nodo}))
    return clases


class Circulares(Etapa):
    nombre = "circulares"
    version = "3"
    descripcion = "Enlaza las definiciones vacías con su palabra base y marca las que no tienen."
    por_transaccion = 500
    entidades_sql = (
        "SELECT a.id AS id FROM acepcion a JOIN lema l ON l.id = a.lema_id"
        " WHERE a.definicion IS NOT NULL AND a.idioma_def = l.idioma"
        " ORDER BY a.id"
    )
    _clases: dict[str, tuple[str, list[int]]] | None = None

    def _clasificar(self, conn: sqlite3.Connection) -> dict[str, tuple[str, list[int]]]:
        cfg = getattr(self, "cfg", None) or config.cargar()
        destinos = defaultdict(set)
        for f in conn.execute("SELECT l.idioma, l.forma, f.destino_forma FROM forma f"
                              " JOIN lema l ON l.id = f.lema_id"):
            destinos[f[0], _normalizar(f[1])].add(_normalizar(f[2]))
        definiciones = (Definicion(*f) for f in conn.execute(
            "SELECT a.id, l.id, l.forma, l.idioma, a.definicion FROM acepcion a"
            " JOIN lema l ON l.id = a.lema_id"
            " WHERE a.definicion IS NOT NULL AND a.idioma_def = l.idioma ORDER BY a.id"))
        return clasificar(definiciones, destinos, {
            i.codigo: frozenset(map(_normalizar, i.palabras_vacias)) for i in cfg.activos}, {
            (f[0], _normalizar(f[1])): f[2] for f in conn.execute(
                "SELECT l.idioma, l.forma, l.id FROM lema l JOIN acepcion a ON a.lema_id = l.id"
                " GROUP BY l.id HAVING COUNT(a.definicion) = 0")})

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        if self._clases is None:    # mira toda la base: una vez por corrida
            self._clases = self._clasificar(conn)
        clase, lemas = self._clases.get(entidad_id, ("sin_familia", []))
        # Marcas y enlaces se recalculan en cada versión; las entradas nunca se borran.
        conn.execute("DELETE FROM definicion_enlace WHERE acepcion_id = ?", (entidad_id,))
        conn.executemany("INSERT INTO definicion_enlace (acepcion_id, lema_id) VALUES (?, ?)",
                         [(entidad_id, x) for x in lemas])
        if clase == "modelo":
            conn.execute(
                "INSERT INTO depuracion"
                " (entidad, entidad_id, criterio, detalle, efecto, etapa, version_etapa)"
                " VALUES ('acepcion', ?, ?, 'fórmula vacía sin palabra base que la explique',"
                "   'revisar', ?, ?)"
                " ON CONFLICT (entidad, entidad_id, criterio) DO UPDATE SET"
                "   detalle = excluded.detalle, version_etapa = excluded.version_etapa,"
                "   marcado_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
                (entidad_id, CRITERIO, self.nombre, self.version),
            )
        else:
            conn.execute(
                "DELETE FROM depuracion WHERE entidad = 'acepcion' AND entidad_id = ?"
                " AND criterio = ? AND etapa = ?",
                (entidad_id, CRITERIO, self.nombre),
            )
