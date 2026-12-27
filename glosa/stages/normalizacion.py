"""Separa las formas flexionadas y las variantes de los lemas.

Con reglas, sin modelo. Clasifica cada acepción candidata y decide por lema:
  * si todas sus acepciones con contenido son flexiones o variantes, el lema
    se marca 'excluir' y queda en la tabla forma, apuntando a su entrada;
  * si alguna define algo, el lema se queda ('gafas', 'cansado' adjetivo).
No borra nada: escribe marcas en depuracion, que se recalculan.

De dónde sale la clase de una acepción:
  1. Los campos form_of y alt_of de wiktextract. alt_of también cubre siglas y
     acortamientos, que no son variantes de la misma palabra y se quedan.
  2. Si no hay campo, los patrones de texto del idioma (config/idiomas.yaml).
     Solo valen si la palabra de destino está en la base.

Lo que las reglas no resuelven se marca 'revisar' (ver DUDAS).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import OrderedDict
from dataclasses import dataclass, field

from .. import config
from .base import Etapa

ABREVIATURA = {"abbreviation", "initialism", "acronym", "clipping", "ellipsis", "contraction"}
MISMA_PALABRA = {"alternative", "misspelling", "pronunciation-spelling"}
# form_of también cubre derivados ("agent noun of...") y variantes ("rare form
# of..."). En los idiomas con flexiones_etiquetadas, solo es flexión si lleva una
# de estas etiquetas, o ninguna.
FLEXION = {"plural", "singular", "present", "past", "participle", "gerund", "indicative",
           "subjunctive", "imperative", "infinitive", "comparative", "superlative",
           "genitive", "possessive", "attributive"}
DERIVADA = {"diminutive", "augmentative", "agent", "feminine", "masculine", "noun-from-verb",
            "causative", "ordinal", "euphemistic", "in-compounds", "reflexive"}
DUDAS = {
    "forma_sin_lema": "flexión de una palabra que no está en la base (se excluye igual)",
    "variante_sin_lema": "variante de una palabra que no está en la base (se conserva)",
    "ciclo_de_formas": "dos o más entradas que solo remiten una a otra (se conserva)",
    "forma_con_definicion": "marcada como forma, pero con texto propio (se conserva)",
    "marca_sin_destino": "marcada como forma sin decir de qué palabra (se conserva)",
    "posible_forma": "el texto parece de forma o variante, pero no hay destino claro"
                     " (se conserva)",
}
_PARENTESIS = re.compile(r"\([^()]*\)")
_SUBINDICES = str.maketrans("", "", "₀₁₂₃₄₅₆₇₈₉")
_MAX_CACHE = 100_000


@dataclass
class Resumen:
    """Clasificación de un lema a partir de sus acepciones candidatas."""
    forma: str
    idioma: str
    pos: str
    clases: list[tuple[int, str]] = field(default_factory=list)        # (candidata, clase)
    destinos: dict[tuple[str, str], None] = field(default_factory=dict)  # (tipo, palabra)
    dudas: dict[str, str] = field(default_factory=dict)                # criterio -> detalle

    @property
    def solo_formas(self) -> bool:
        clases = {c for _, c in self.clases} - {"vacia"}
        return bool(clases) and clases <= {"flexion", "variante"}

    @property
    def es_flexion(self) -> bool:
        return any(tipo == "flexion" for tipo, _ in self.destinos)


def _tras_punto_y_coma(definicion: str) -> str:
    """'plural of X; the colonies of...' -> 'the colonies of...', sin paréntesis."""
    anterior = None
    while anterior != definicion:
        anterior, definicion = definicion, _PARENTESIS.sub("", definicion)
    return definicion.partition(";")[2].strip()


class Normalizacion(Etapa):
    nombre = "normalizacion"
    version = "2"
    descripcion = "Separa formas flexionadas y variantes de los lemas."
    por_transaccion = 500
    entidades_sql = "SELECT CAST(id AS TEXT) AS id FROM lema ORDER BY lema.id"

    def __init__(self, cfg: config.Config | None = None):
        self.cfg = cfg
        self._patrones: dict[str, list[tuple[str, re.Pattern]]] | None = None
        self._cache: OrderedDict[int, Resumen] = OrderedDict()

    # --- clasificación -----------------------------------------------------

    def _config(self) -> config.Config:
        if self.cfg is None:
            self.cfg = config.cargar()
        return self.cfg

    def _etiquetadas(self, idioma: str) -> bool:
        i = self._config().idiomas.get(idioma)
        return bool(i and i.flexiones_etiquetadas)

    def _patrones_de(self, idioma: str) -> list[tuple[str, re.Pattern]]:
        if self._patrones is None:
            cfg = self._config()
            self._patrones = {
                i.codigo: [(tipo, re.compile(p, re.IGNORECASE))
                           for tipo, lista in i.patrones.items() for p in lista]
                for i in cfg.idiomas.values()
            }
        return self._patrones.get(idioma, [])

    def _por_texto(self, conn, r: Resumen, definicion: str) -> tuple[str, list[str]] | None:
        """(tipo, destinos) según los patrones; destinos vacío si no están en la base."""
        for tipo, patron in self._patrones_de(r.idioma):
            m = patron.match(definicion)
            if not m:
                continue
            hallados = []
            for bruto in m.groupdict().values():
                if not bruto:
                    continue
                palabra = bruto.translate(_SUBINDICES).strip(" «»\"“”")
                for opcion in (palabra, palabra.rstrip(". ")):
                    if opcion != r.forma and conn.execute(
                            "SELECT 1 FROM lema WHERE idioma = ? AND forma = ?",
                            (r.idioma, opcion)).fetchone():
                        hallados.append(opcion)
                        break
            return tipo, hallados
        return None

    def _clasificar(self, conn, r: Resumen, definicion: str | None, bruto: str) -> str:
        if not definicion:
            return "vacia"
        marcada = '"form_of"' in bruto or '"alt_of"' in bruto
        tipo, destinos = None, []
        if marcada:
            datos = json.loads(bruto)
            etiquetas = set(datos.get("tags") or [])
            if datos.get("form_of"):
                propias = etiquetas - {"form-of"}
                if self._etiquetadas(r.idioma) and propias and not propias & FLEXION:
                    if propias & DERIVADA:
                        return "propia"
                    if propias & ABREVIATURA:
                        return "abreviatura"
                    tipo = "variante"
                else:
                    tipo = "flexion"
            elif etiquetas & ABREVIATURA and not etiquetas & MISMA_PALABRA:
                return "abreviatura"
            else:
                tipo = "variante"
            destinos = [d["word"].strip() for d in datos.get("form_of") or datos["alt_of"]
                        if (d.get("word") or "").strip()]
            resto = _tras_punto_y_coma(definicion)
            if len(resto.split()) >= 3 and not any(
                    p.match(resto) for _, p in self._patrones_de(r.idioma)):
                r.dudas.setdefault("forma_con_definicion", definicion)
                return "propia"
        else:
            sin_destino = '"form-of"' in bruto or '"alt-of"' in bruto
            hallado = self._por_texto(conn, r, definicion)
            if hallado is None:
                if sin_destino:
                    if set(json.loads(bruto).get("tags") or []) & ABREVIATURA:
                        return "abreviatura"
                    r.dudas.setdefault("marca_sin_destino", definicion)
                return "propia"
            tipo, destinos = hallado
            if not destinos:
                r.dudas.setdefault("posible_forma", definicion)
                return "propia"
        destinos = [d for d in destinos if d != r.forma]
        if not destinos:
            r.dudas.setdefault("marca_sin_destino", definicion)
            return "propia"
        for d in destinos:
            r.destinos[(tipo, d)] = None
        return tipo

    def resumen(self, conn: sqlite3.Connection, lema_id: int) -> Resumen:
        if lema_id in self._cache:
            self._cache.move_to_end(lema_id)
            return self._cache[lema_id]
        r = Resumen(*conn.execute("SELECT forma, idioma, pos FROM lema WHERE id = ?",
                                  (lema_id,)).fetchone())
        for cid, definicion, datos in conn.execute(
            "SELECT a.id, a.definicion, a.datos FROM entrada_origen e"
            " JOIN acepcion_candidata a ON a.entrada_id = e.id"
            " WHERE e.lema_id = ? ORDER BY e.id, a.orden", (lema_id,)).fetchall():
            r.clases.append((cid, self._clasificar(conn, r, definicion, datos)))
        self._cache[lema_id] = r
        if len(self._cache) > _MAX_CACHE:
            self._cache.popitem(last=False)
        return r

    # --- destino -----------------------------------------------------------

    def _candidatos(self, conn, r: Resumen, palabra: str) -> list[int]:
        """Lemas con esa forma, primero los de la misma categoría."""
        for forma in dict.fromkeys((palabra, palabra.replace("’", "'"))):
            filas = conn.execute(
                "SELECT id FROM lema WHERE idioma = ? AND forma = ? ORDER BY pos <> ?, id",
                (r.idioma, forma, r.pos)).fetchall()
            if filas:
                return [f[0] for f in filas]
        return []

    def _entrada_final(self, conn, lema_id: int,
                       palabras: list[str]) -> tuple[int | None, bool]:
        """Entrada que se queda, siguiendo la cadena desde `palabras`.

        Devuelve (lema, ciclo). ciclo = la cadena vuelve al lema de partida
        sin encontrar ninguna entrada, así que ese lema no se puede excluir.
        """
        r = self.resumen(conn, lema_id)
        cola = [o for p in palabras for o in self._candidatos(conn, r, p)]
        vistos: dict[int, None] = {}
        ciclo = False
        while cola:
            actual = cola.pop(0)
            if actual == lema_id:
                ciclo = True
            elif actual not in vistos:
                vistos[actual] = None
                r = self.resumen(conn, actual)
                if not r.solo_formas:
                    return actual, False
                cola += [o for _, p in r.destinos for o in self._candidatos(conn, r, p)]
        if ciclo:
            return None, True
        # No hay entrada con definición: sirve la primera que se conserve igual.
        return next((v for v in vistos if self._se_conserva(conn, v)), None), False

    def _se_conserva(self, conn, lema_id: int) -> bool:
        r = self.resumen(conn, lema_id)
        if not r.solo_formas:
            return True
        final, ciclo = self._entrada_final(conn, lema_id, [p for _, p in r.destinos])
        return final is None and (ciclo or not r.es_flexion)

    # --- etapa -------------------------------------------------------------

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        lema_id = int(entidad_id)
        r = self.resumen(conn, lema_id)
        conn.executemany("UPDATE acepcion_candidata SET clase = ? WHERE id = ?",
                         [(clase, cid) for cid, clase in r.clases])

        marcas = {criterio: (detalle, "revisar") for criterio, detalle in r.dudas.items()}
        filas, ciclo = [], False
        for tipo, palabra in r.destinos:
            final, vuelve = self._entrada_final(conn, lema_id, [palabra])
            ciclo = ciclo or vuelve
            filas.append((lema_id, tipo, palabra, final))
        if r.solo_formas:
            nombres = ", ".join(dict.fromkeys(p for _, p in r.destinos))
            hay_entrada = any(f[3] is not None for f in filas)
            criterio = "forma_flexionada" if r.es_flexion else "variante_ortografica"
            if hay_entrada:
                marcas[criterio] = (nombres, "excluir")
            elif ciclo:
                marcas["ciclo_de_formas"] = (nombres, "revisar")
            elif r.es_flexion:
                marcas[criterio] = (nombres, "excluir")
                marcas["forma_sin_lema"] = (nombres, "revisar")
            else:
                marcas["variante_sin_lema"] = (nombres, "revisar")

        # Todo esto se deriva de las candidatas: se recalcula entero.
        conn.execute("DELETE FROM forma WHERE lema_id = ?", (lema_id,))
        conn.executemany("INSERT INTO forma (lema_id, tipo, destino_forma, destino_lema_id)"
                         " VALUES (?, ?, ?, ?)", filas)
        conn.execute("DELETE FROM depuracion WHERE entidad = 'lema' AND entidad_id = ?"
                     " AND etapa = ?", (entidad_id, self.nombre))
        conn.executemany(
            "INSERT INTO depuracion (entidad, entidad_id, criterio, detalle, efecto, etapa,"
            " version_etapa) VALUES ('lema', ?, ?, ?, ?, ?, ?)",
            [(entidad_id, c, d, efecto, self.nombre, self.version)
             for c, (d, efecto) in marcas.items()])
