"""Ingesta de listas de frecuencia: subtítulos, Wikipedia y libros.

Cada lista cuenta palabras sueltas, tal como aparecen en los textos. La frecuencia
de una entrada suma la de su lema y la de sus formas ("correr" + "corrió" +
"corriendo"...), así que esta ingesta va después de la etapa normalizacion.

Límites: no distinguen categorías ("vino" suma para el sustantivo y
para "venir"), no cuentan locuciones y no separan mayúsculas. Sin dato no quiere
decir que la palabra no se use.
"""

from __future__ import annotations

import hashlib
import math
import sqlite3
from pathlib import Path
from typing import Callable

from .. import db
from ..config import Config
from . import ngrams
from .comun import registrar_fuente, sha256_de
from .kaikki import IngestaError


LISTAS = ("subtitulos", "wikipedia", "libros")
# Zipf mínimo de cada franja. "rara" exige además serlo en todas las listas.
FRANJAS = (("muy_comun", 5.0), ("comun", 3.5), ("poco_comun", 2.0))
# Una lista tiene que superar a las otras dos por esto (0,7 en Zipf es 5 veces más)
# para sugerir un perfil, y la palabra tener un uso mínimo: con pocos casos es azar.
VENTAJA, ZIPF_FIABLE = 0.7, 1.5
_PERFIL = {"libros": "escrito", "subtitulos": "oral", "wikipedia": "tecnico"}
Avance = Callable[[int, int], None]


def leer(ruta: Path) -> dict[str, int]:
    """Lista de texto: la primera columna es la palabra y la segunda, la cantidad."""
    cuentas: dict[str, int] = {}
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            partes = linea.rstrip("\n").split("\t") if "\t" in linea else linea.split()
            if len(partes) >= 2 and partes[1].isdigit():
                palabra = partes[0].casefold()
                cuentas[palabra] = cuentas.get(palabra, 0) + int(partes[1])
    return cuentas


def _palabras(conn: sqlite3.Connection, idioma: str) -> dict[int, set[str]]:
    """Cada lema con sus formas distintas; el set evita contar dos veces una
    forma que figura con varias categorías."""
    palabras: dict[int, set[str]] = {}
    for lema_id, forma in conn.execute(
            "SELECT id, forma FROM lema l WHERE idioma = ? AND NOT EXISTS (SELECT 1 FROM depuracion d"
            " WHERE d.entidad = 'lema' AND d.entidad_id = CAST(l.id AS TEXT)"
            " AND d.efecto = 'excluir')", (idioma,)):
        palabras[lema_id] = {forma.casefold()}
    for destino, forma in conn.execute(
            "SELECT f.destino_lema_id, l.forma FROM forma f JOIN lema l ON l.id = f.lema_id"
            " WHERE f.destino_lema_id IS NOT NULL AND l.idioma = ?", (idioma,)):
        if destino in palabras:
            palabras[destino].add(forma.casefold())
    return palabras


def ingerir(conn: sqlite3.Connection, ruta: Path, idioma: str, cfg: Config,
            fecha: str | None = None, lista: str = "subtitulos",
            trabajo: Path | None = None, al_avanzar: Avance | None = None) -> int:
    """Carga una lista para los lemas del idioma. Devuelve cuántos tienen dato.

    `ruta` es un archivo; para 'libros', la carpeta con los .gz del idioma
    (`archivos` en la configuración) y su archivo de totales.
    """
    if not ruta.exists():
        raise IngestaError(f"no existe {ruta}")
    if idioma not in {i.codigo for i in cfg.activos}:
        raise IngestaError(f"el idioma '{idioma}' no está activo en la configuración")
    if not conn.execute("SELECT 1 FROM etapa_estado WHERE etapa = 'normalizacion' LIMIT 1").fetchone():
        raise IngestaError("primero corré la etapa normalizacion: hacen falta las formas de cada lema")
    datos = (cfg.idiomas[idioma].fuentes.get("frecuencia") or {}).get(lista) or {}
    nombre, licencia = datos.get("nombre"), datos.get("licencia")
    if not nombre or not licencia:
        raise IngestaError(f"falta nombre o licencia de la lista '{lista}' de '{idioma}'")
    palabras = _palabras(conn, idioma)

    if lista == "libros":
        archivos = sorted(ruta.glob(datos["archivos"]))
        totales = ruta / datos["totales"]
        if not archivos or not totales.is_file():
            raise IngestaError(f"faltan en {ruta} los archivos {datos['archivos']} o {datos['totales']}")
        vocabulario = set().union(*palabras.values()) if palabras else set()
        cuentas = ngrams.contar(archivos, vocabulario, trabajo or ruta, al_avanzar=al_avanzar)
        total = ngrams.leer_total(totales)
        huella = hashlib.sha256("".join(
            f"{a.name}:{a.stat().st_size}\n" for a in archivos).encode()).hexdigest()
    else:
        cuentas = leer(ruta)
        total, huella = sum(cuentas.values()), sha256_de(ruta)
    if not total:
        raise IngestaError(f"{ruta} no tiene conteos legibles")

    suma = {i: sum(cuentas.get(p, 0) for p in ps) for i, ps in palabras.items()}
    rangos = {n: r for r, n in enumerate(sorted({n for n in suma.values() if n}, reverse=True), 1)}
    filas = [(i, rangos[n], n * 1e6 / total) for i, n in suma.items() if n]

    with db.transaccion(conn):
        fuente_id = registrar_fuente(conn, nombre=nombre, licencia=licencia, idioma=idioma,
                                     url=datos.get("url"), fecha_volcado=fecha, sha256=huella)
        # Una versión nueva de la lista reemplaza a la anterior.
        conn.execute("DELETE FROM frecuencia WHERE lista = ? AND fuente_id IN"
                     " (SELECT id FROM fuente WHERE idioma = ?)", (lista, idioma))
        conn.executemany("INSERT INTO frecuencia (lema_id, fuente_id, lista, rango, por_millon)"
                         f" VALUES (?, {int(fuente_id)}, '{lista}', ?, ?)", filas)
        _combinar(conn, idioma)
    return len(filas)


def franja(medio: float, maximo: float) -> str:
    for nombre, minimo in FRANJAS:
        if medio >= minimo:
            return nombre
    return "poco_comun" if maximo >= FRANJAS[-1][1] else "rara"


def perfil(valores: dict[str, float], piso: dict[str, float]) -> str | None:
    """Estimación: en qué tipo de texto aparece mucho más. None si no hay una clara."""
    if not _PERFIL.keys() <= piso.keys() or zipf(max(valores.values())) < ZIPF_FIABLE:
        return None
    z = sorted(((zipf(valores.get(lista, piso[lista])), lista) for lista in _PERFIL), reverse=True)
    return _PERFIL[z[0][1]] if z[0][0] - z[1][0] >= VENTAJA else None


def _combinar(conn: sqlite3.Connection, idioma: str) -> None:
    """Rehace el resumen por lema con todas las listas cargadas del idioma."""
    valores: dict[int, dict[str, float]] = {}
    for lema_id, lista, pm in conn.execute(
            "SELECT f.lema_id, f.lista, f.por_millon FROM frecuencia f JOIN fuente u"
            " ON u.id = f.fuente_id WHERE u.idioma = ?", (idioma,)):
        valores.setdefault(lema_id, {})[lista] = pm
    piso: dict[str, float] = {}     # lo menos que registra cada lista
    for v in valores.values():
        for lista, pm in v.items():
            piso[lista] = min(pm, piso.get(lista, pm))

    def diferencia(v: dict[str, float]) -> float | None:
        # Si falta en una de las dos se usa el piso de esa lista: la diferencia
        # real es esa o mayor.
        if not {"libros", "subtitulos"} <= piso.keys() or not {"libros", "subtitulos"} & v.keys():
            return None
        return round(zipf(v.get("libros", piso["libros"]))
                     - zipf(v.get("subtitulos", piso["subtitulos"])), 3)

    conn.execute("DELETE FROM frecuencia_combinada WHERE lema_id IN"
                 " (SELECT id FROM lema WHERE idioma = ?)", (idioma,))
    filas = []
    for i, v in valores.items():
        medio, maximo = zipf(sum(v.values()) / len(piso)), zipf(max(v.values()))
        filas.append((i, round(medio, 3), round(maximo, 3), len(v), diferencia(v),
                      franja(medio, maximo), perfil(v, piso)))
    conn.executemany("INSERT INTO frecuencia_combinada (lema_id, zipf, zipf_max, listas,"
                     " libros_menos_subtitulos, franja, perfil_estimado)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?)", filas)


def zipf(por_millon: float) -> float:
    """Escala logarítmica: 1 es una vez cada 100 millones de palabras; 6, mil por millón."""
    return math.log10(por_millon) + 3


def cortes(conn: sqlite3.Connection, minimos: list[float]) -> list[tuple[str, int, int, list[int]]]:
    """Por idioma: entradas de una palabra, locuciones, y cuántas de las primeras
    quedarían con cada mínimo de zipf en alguna lista. Solo informa, no marca nada."""
    salida = []
    for (idioma,) in conn.execute("SELECT codigo FROM idioma ORDER BY codigo").fetchall():
        filas = conn.execute(
            "SELECT instr(l.forma, ' ') > 0, f.zipf_max FROM lema l LEFT JOIN frecuencia_combinada f"
            " ON f.lema_id = l.id WHERE l.idioma = ? AND NOT EXISTS ("
            "SELECT 1 FROM depuracion d WHERE d.entidad = 'lema'"
            " AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')", (idioma,)).fetchall()
        valores = [f[1] for f in filas if not f[0]]
        salida.append((idioma, len(valores), len(filas) - len(valores),
                       [sum(v is not None and v >= m for v in valores) for m in minimos]))
    return salida
