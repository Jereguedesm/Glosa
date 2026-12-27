"""Ingesta de volcados de Wiktionary extraídos por wiktextract (kaikki.org).

Lee un JSONL (o .jsonl.gz, sin descomprimirlo en disco), una entrada por
línea, y se queda con las entradas cuyo `lang_code` es el idioma pedido. Por
cada una guarda:
  * el lema, con su categoría en UPOS (glosa.ingest.pos);
  * la entrada (entrada_origen), con relaciones y traducciones a idiomas
    activos;
  * cada acepción como candidata sin ID (acepcion_candidata). El ID lo asigna
    la etapa `acepciones`, que consulta acepcion_origen para no renumerar.

Clave de origen de una acepción:
    <word>|<pos>|<etymology_number>|<senseid o hash de la glosa normalizada>
Las subacepciones heredan el senseid de la principal: si un senseid se repite
dentro de la entrada, se le agrega el hash de la glosa (`<senseid>#h:...`), para
que la clave no dependa del orden. Si aun así la clave se repite en el volcado
(misma glosa), la segunda lleva `~2`, la tercera `~3`...

Reanudable: cada lote se confirma en una transacción junto con el
desplazamiento leído, en etapa_estado (etapa 'ingest:<fuente>'). Ahí
'hecho' significa "hecho hasta ese desplazamiento"; `completa` en el detalle
dice si se llegó al final del volcado.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

from .. import config, db
from .comun import registrar_fuente, sha256_de
from .pos import a_upos

VERSION = "1"
LOTE_ENTRADAS = 1000
LOTE_LINEAS = 100_000
MAX_ERRORES_DETALLADOS = 20

RELACIONES = ("synonyms", "antonyms", "hypernyms", "hyponyms", "meronyms", "holonyms")
CAMPOS_ACEPCION = ("glosses", "raw_glosses", "tags", "raw_tags", "topics", "categories",
                   "qualifier", "form_of", "alt_of", "sense_index", "senseid") + RELACIONES
CAMPOS_ENTRADA = ("pos_title", "tags", "raw_tags", "categories") + RELACIONES
CAMPOS_EJEMPLO = ("text", "ref", "type")

_FECHA = re.compile(r"(\d{4})-?(\d{2})-?(\d{2})")


class IngestaError(RuntimeError):
    pass


@dataclass
class Estado:
    """Avance de una ingesta; se guarda como JSON en etapa_estado.detalle."""
    desplazamiento: int = 0
    lineas: int = 0
    entradas: int = 0
    candidatas: int = 0
    errores: int = 0
    completa: bool = False
    detalle_errores: list[str] = field(default_factory=list)

    def error(self, donde: int, exc: Exception) -> None:
        self.errores += 1
        if len(self.detalle_errores) < MAX_ERRORES_DETALLADOS:
            self.detalle_errores.append(f"byte {donde}: {type(exc).__name__}: {exc}")


def _json(datos: Any) -> str:
    return json.dumps(datos, ensure_ascii=False, separators=(",", ":"))


def _elegir(d: dict, campos: tuple[str, ...]) -> dict:
    return {c: d[c] for c in campos if d.get(c)}


def _glosas(sense: dict) -> list[str]:
    return [g.strip() for g in sense.get("glosses") or [] if g and g.strip()]


def _senseid(sense: dict) -> str:
    valor = sense.get("senseid") or ""
    return ",".join(map(str, valor)) if isinstance(valor, list) else str(valor)


def _hash_glosa(sense: dict) -> str:
    texto = unicodedata.normalize("NFC", "\n".join(_glosas(sense))).casefold()
    return "h:" + hashlib.sha256(" ".join(texto.split()).encode("utf-8")).hexdigest()[:16]


def claves_de(entrada: dict) -> list[str]:
    """Clave de origen de cada acepción, sin el sufijo que desempata repetidas."""
    senses = entrada.get("senses") or []
    veces = Counter(map(_senseid, senses))
    prefijo = (f"{entrada['word']}|{entrada.get('pos') or ''}|"
               f"{entrada.get('etymology_number') or ''}|")
    claves = []
    for sense in senses:
        sid = _senseid(sense)
        if not sid:
            sid = _hash_glosa(sense)
        elif veces[sid] > 1:
            sid = f"{sid}#{_hash_glosa(sense)}"
        claves.append(prefijo + sid)
    return claves


def _datos_acepcion(sense: dict) -> dict:
    datos = _elegir(sense, CAMPOS_ACEPCION)
    ejemplos = [_elegir(e, CAMPOS_EJEMPLO) for e in sense.get("examples") or [] if e.get("text")]
    if ejemplos:
        datos["examples"] = ejemplos
    return datos


def _datos_entrada(entrada: dict, destinos: set[str]) -> dict:
    datos = _elegir(entrada, CAMPOS_ENTRADA)
    traducciones = [
        {c: v for c, v in t.items() if c not in ("lang", "code")}
        for t in entrada.get("translations") or []
        if t.get("word") and (t.get("lang_code") or t.get("code")) in destinos
    ]
    if traducciones:
        datos["translations"] = traducciones
    return datos


def _guardar(conn: sqlite3.Connection, fuente_id: int, idioma: str, destinos: set[str],
             donde: int, entrada: dict) -> int | None:
    """Guarda una entrada y sus acepciones. None si ya estaba guardada."""
    if conn.execute("SELECT 1 FROM entrada_origen WHERE fuente_id = ? AND desplazamiento = ?",
                    (fuente_id, donde)).fetchone():
        return None
    pos_fuente = entrada.get("pos") or ""
    pos, tipo = a_upos(pos_fuente)
    llave = (entrada["word"], idioma, pos, tipo)
    conn.execute("INSERT INTO lema (forma, idioma, pos, tipo_entrada, fuente_id)"
                 " VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", (*llave, fuente_id))
    lema_id = conn.execute("SELECT id FROM lema WHERE forma = ? AND idioma = ? AND pos = ?"
                           " AND tipo_entrada = ?", llave).fetchone()[0]
    etimologia = entrada.get("etymology_number")
    entrada_id = conn.execute(
        "INSERT INTO entrada_origen (fuente_id, desplazamiento, lema_id, pos_fuente,"
        " etimologia, datos) VALUES (?, ?, ?, ?, ?, ?)",
        (fuente_id, donde, lema_id, pos_fuente,
         str(etimologia) if etimologia else None, _json(_datos_entrada(entrada, destinos))),
    ).lastrowid
    senses = entrada.get("senses") or []
    for orden, (sense, base) in enumerate(zip(senses, claves_de(entrada))):
        glosas = _glosas(sense)
        clave = base
        repeticion = 1
        # Las glosas anidadas van de lo general a lo particular: la última es
        # la de esta acepción, y la lista entera queda en datos.
        while not conn.execute(
            "INSERT INTO acepcion_candidata (entrada_id, fuente_id, clave, orden,"
            " definicion, idioma_def, datos) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (fuente_id, clave) DO NOTHING",
            (entrada_id, fuente_id, clave, orden, glosas[-1] if glosas else None,
             idioma, _json(_datos_acepcion(sense))),
        ).rowcount:
            repeticion += 1
            clave = f"{base}~{repeticion}"
    return len(senses)


def _guardar_estado(conn: sqlite3.Connection, etapa: str, entidad: str, est: Estado) -> None:
    conn.execute(
        "INSERT INTO etapa_estado (etapa, entidad_id, version, estado, detalle)"
        " VALUES (?, ?, ?, 'hecho', ?)"
        " ON CONFLICT (etapa, entidad_id) DO UPDATE SET version = excluded.version,"
        " estado = excluded.estado, detalle = excluded.detalle,"
        " actualizado_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (etapa, entidad, VERSION, _json(est.__dict__)),
    )


def _abrir(ruta: Path):
    with open(ruta, "rb") as f:
        comprimido = f.read(2) == b"\x1f\x8b"
    return gzip.open(ruta, "rb") if comprimido else open(ruta, "rb")


def _lotes(f, est: Estado, idioma: str,
           limite: int | None) -> Iterator[list[tuple[int, dict]]]:
    """Lotes de (desplazamiento, entrada) del idioma. Avanza `est` al leer."""
    # Descarte barato: si el código no aparece en la línea no hace falta parsearla.
    filtro = re.compile(rb'"lang_code"\s*:\s*"' + re.escape(idioma.encode()) + rb'"')
    lote: list[tuple[int, dict]] = []
    leidas = en_lote = 0
    while limite is None or leidas < limite:
        linea = f.readline()
        if not linea:
            est.completa = True
            break
        donde = est.desplazamiento
        est.desplazamiento += len(linea)
        est.lineas += 1
        leidas += 1
        en_lote += 1
        if filtro.search(linea):
            try:
                entrada = json.loads(linea)
                if entrada.get("lang_code") == idioma:
                    if not entrada.get("word"):
                        raise ValueError("entrada sin 'word'")
                    lote.append((donde, entrada))
            except ValueError as exc:
                est.error(donde, exc)
        if len(lote) >= LOTE_ENTRADAS or en_lote >= LOTE_LINEAS:
            yield lote
            lote, en_lote = [], 0
    yield lote


def ingerir(
    conn: sqlite3.Connection,
    ruta: Path,
    idioma: str,
    *,
    cfg: config.Config | None = None,
    fecha: str | None = None,
    limite: int | None = None,
    al_avanzar: Callable[[Estado], None] | None = None,
) -> Estado:
    """Ingiere (o retoma) un volcado. `limite` es el máximo de líneas a leer ahora."""
    ruta = Path(ruta)
    if not ruta.is_file():
        raise IngestaError(f"no existe el archivo {ruta}")
    cfg = cfg or config.cargar()
    activos = {i.codigo: i for i in cfg.activos}
    if idioma not in activos:
        raise IngestaError(f"'{idioma}' no es un idioma activo en la configuración")
    datos_fuente = activos[idioma].fuentes.get("wiktionary") or {}
    nombre, licencia = datos_fuente.get("nombre"), datos_fuente.get("licencia")
    if not nombre or not licencia:
        raise IngestaError(f"falta nombre o licencia de la fuente wiktionary de '{idioma}'")
    if fecha is None and (m := _FECHA.search(ruta.name)):
        fecha = "-".join(m.groups())

    huella = sha256_de(ruta)
    with db.transaccion(conn):
        fuente_id = registrar_fuente(conn, nombre=nombre, licencia=licencia, idioma=idioma,
                                     url=datos_fuente.get("url"), fecha_volcado=fecha,
                                     sha256=huella)
    etapa, entidad = f"ingest:{nombre}", f"{fuente_id}:{idioma}"
    fila = conn.execute("SELECT detalle FROM etapa_estado WHERE etapa = ? AND entidad_id = ?"
                        " AND version = ?", (etapa, entidad, VERSION)).fetchone()
    est = Estado(**json.loads(fila[0])) if fila else Estado()
    if est.completa:
        return est

    destinos = set(activos) - {idioma}
    with _abrir(ruta) as f:
        try:
            f.seek(est.desplazamiento)
            for lote in _lotes(f, est, idioma, limite):
                with db.transaccion(conn):
                    for donde, entrada in lote:
                        conn.execute("SAVEPOINT entrada")
                        try:
                            n = _guardar(conn, fuente_id, idioma, destinos, donde, entrada)
                            if n is not None:
                                est.entradas += 1
                                est.candidatas += n
                        except Exception as exc:  # noqa: BLE001 - se registra y se sigue
                            conn.execute("ROLLBACK TO entrada")
                            est.error(donde, exc)
                        conn.execute("RELEASE entrada")
                    _guardar_estado(conn, etapa, entidad, est)
                if al_avanzar:
                    al_avanzar(est)
        except (EOFError, gzip.BadGzipFile) as exc:
            raise IngestaError(f"{ruta.name} está incompleto o dañado ({exc}); "
                               "volver a bajarlo") from exc
    return est
