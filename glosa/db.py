"""Conexión a la base de trabajo, migraciones, transacciones y respaldos.

Decisiones para resistir cortes de luz:
  * journal_mode=WAL y synchronous=FULL: cada transacción confirmada queda en
    disco antes de seguir; un corte deja la base en el último estado
    confirmado, nunca a medias.
  * Una transacción por entidad (ver glosa/stages/base.py).
  * Respaldo con la API de backup de SQLite al cerrar cada etapa.

La base debe estar en un disco local: WAL no funciona bien en unidades de red
ni en carpetas sincronizadas.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Iterator

def _buscar_raiz() -> Path:
    """Carpeta del proyecto: $GLOSA_RAIZ, o la primera carpeta desde el
    directorio actual hacia arriba que tenga config/idiomas.yaml, o la que
    contiene el paquete (instalación con `pip install -e .`)."""
    entorno = os.environ.get("GLOSA_RAIZ")
    if entorno:
        return Path(entorno).resolve()
    actual = Path.cwd().resolve()
    for carpeta in (actual, *actual.parents):
        if (carpeta / "config" / "idiomas.yaml").is_file():
            return carpeta
    return Path(__file__).resolve().parent.parent


RAIZ = _buscar_raiz()
DB_POR_DEFECTO = RAIZ / "data" / "work" / "glosa.db"


def ruta_db(explicita: str | os.PathLike | None = None) -> Path:
    """Ruta de la base: argumento, variable GLOSA_DB o data/work/glosa.db."""
    if explicita:
        return Path(explicita)
    entorno = os.environ.get("GLOSA_DB")
    return Path(entorno) if entorno else DB_POR_DEFECTO


def conectar(ruta: str | os.PathLike | None = None, migrar_ahora: bool = True) -> sqlite3.Connection:
    """Abre la base (la crea si no existe) con la configuración de Glosa."""
    destino = ruta_db(ruta)
    if str(destino) != ":memory:":
        destino.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(destino, isolation_level=None)  # transacciones explícitas
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA cache_size = -262144")   # 256 MB: los ID al azar escriben por toda la tabla
    if str(destino) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    if migrar_ahora:
        migrar(conn)
    return conn


@contextmanager
def transaccion(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE ... COMMIT, o ROLLBACK si algo falla."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _migraciones() -> list[tuple[int, str, str]]:
    """Lista ordenada de (versión, nombre, sql) del paquete glosa.migraciones."""
    encontradas = []
    for archivo in resources.files("glosa").joinpath("migraciones").iterdir():
        nombre = archivo.name
        if not nombre.endswith(".sql"):
            continue
        version = int(nombre.split("_", 1)[0])
        encontradas.append((version, nombre, archivo.read_text(encoding="utf-8")))
    encontradas.sort()
    versiones = [v for v, _, _ in encontradas]
    if versiones != list(range(1, len(versiones) + 1)):
        raise RuntimeError(f"migraciones con numeración rota: {versiones}")
    return encontradas


def version_esquema(conn: sqlite3.Connection) -> int:
    fila = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'migracion'"
    ).fetchone()
    if not fila:
        return 0
    return conn.execute("SELECT COALESCE(MAX(version), 0) FROM migracion").fetchone()[0]


def migrar(conn: sqlite3.Connection) -> list[str]:
    """Aplica las migraciones pendientes, cada una en su transacción.

    Devuelve los nombres de las aplicadas. Es idempotente.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS migracion ("
        " version INTEGER PRIMARY KEY,"
        " nombre TEXT NOT NULL,"
        " aplicada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')))"
    )
    actual = version_esquema(conn)
    aplicadas = []
    for version, nombre, sql in _migraciones():
        if version <= actual:
            continue
        # executescript confirma lo pendiente; por eso se arma la transacción
        # dentro del propio script.
        try:
            conn.executescript(
                "BEGIN IMMEDIATE;\n"
                + sql
                + f"\nINSERT INTO migracion (version, nombre) VALUES ({version}, '{nombre}');\nCOMMIT;"
            )
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        aplicadas.append(nombre)
    return aplicadas


def volcar_esquema(conn: sqlite3.Connection) -> str:
    """Esquema vigente como SQL, en orden estable. Base de schema/schema.sql."""
    filas = conn.execute(
        "SELECT type, name, sql FROM sqlite_master"
        " WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
        " ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END, name"
    ).fetchall()
    cabecera = (
        "-- Esquema vigente de la base de trabajo de Glosa.\n"
        "-- ARCHIVO GENERADO con `glosa esquema --escribir`: no editar a mano.\n"
        "-- Los cambios se hacen con una migración nueva en glosa/migraciones/.\n"
        "-- Los comentarios de cada tabla están en las migraciones y en\n"
        "-- docs/modelo-de-datos.md.\n"
    )
    cuerpo = "\n\n".join(f"{fila['sql'].strip()};" for fila in filas)
    return f"{cabecera}\n{cuerpo}\n"


def respaldar(conn: sqlite3.Connection, carpeta: str | os.PathLike, etiqueta: str) -> Path:
    """Copia consistente de la base con la API de backup de SQLite."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    sello = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destino = carpeta / f"glosa-{etiqueta}-{sello}.db"
    copia = sqlite3.connect(destino)
    try:
        conn.backup(copia)
    finally:
        copia.close()
    return destino
