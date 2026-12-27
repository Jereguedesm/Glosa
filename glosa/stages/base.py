"""Motor de etapas: idempotentes, reanudables, una transacción por entidad.

Cada etapa declara:
  * nombre y version (cambiar la versión hace que todo se reprocese);
  * entidades_sql: consulta que devuelve, en una columna `id`, las entidades
    que le corresponden (acepciones, lemas...), en orden estable;
  * procesar(conn, entidad_id): el trabajo sobre una entidad.

El motor procesa cada entidad dentro de una transacción que también escribe
su fila en etapa_estado. Si se corta la luz a mitad de camino, la entidad
quedó hecha entera o no quedó nada, y `glosa run` retoma por la siguiente
pendiente. Procesar dos veces la misma entidad debe dar el mismo resultado
(idempotencia): las etapas usan upserts, no inserts ciegos.

Una entidad que falla queda con estado 'error' y su detalle; el resto sigue.
Los errores se reintentan con `glosa run --etapa X --reintentar-errores`.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import db

LOTE = 500


class EtapaNoImplementada(NotImplementedError):
    pass


class Etapa:
    nombre: str = ""
    version: str = "0"
    descripcion: str = ""
    implementada: bool = True
    entidades_sql: str = ""

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        raise NotImplementedError

    # --- consultas comunes -------------------------------------------------

    def _pendientes_sql(self) -> str:
        return (
            f"SELECT e.id FROM ({self.entidades_sql}) AS e"
            " WHERE NOT EXISTS (SELECT 1 FROM etapa_estado s"
            "   WHERE s.etapa = ? AND s.entidad_id = e.id AND s.version = ?)"
            " LIMIT ?"
        )

    def pendientes(self, conn: sqlite3.Connection, limite: int = LOTE) -> list[str]:
        filas = conn.execute(self._pendientes_sql(), (self.nombre, self.version, limite))
        return [str(f[0]) for f in filas]

    def contar(self, conn: sqlite3.Connection) -> dict[str, int]:
        total = conn.execute(f"SELECT COUNT(*) FROM ({self.entidades_sql})").fetchone()[0]
        hecho, error = conn.execute(
            "SELECT"
            " COALESCE(SUM(estado = 'hecho'), 0), COALESCE(SUM(estado = 'error'), 0)"
            " FROM etapa_estado WHERE etapa = ? AND version = ?",
            (self.nombre, self.version),
        ).fetchone()
        return {"total": total, "hecho": hecho, "error": error,
                "pendiente": max(total - hecho - error, 0)}


@dataclass
class Resultado:
    procesadas: int = 0
    errores: int = 0
    respaldo: Path | None = None


def _marcar(conn: sqlite3.Connection, etapa: Etapa, entidad_id: str,
            estado: str, detalle: str | None = None) -> None:
    conn.execute(
        "INSERT INTO etapa_estado (etapa, entidad_id, version, estado, detalle)"
        " VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (etapa, entidad_id) DO UPDATE SET"
        "   version = excluded.version, estado = excluded.estado,"
        "   detalle = excluded.detalle,"
        "   actualizado_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (etapa.nombre, entidad_id, etapa.version, estado, detalle),
    )


def ejecutar(
    conn: sqlite3.Connection,
    etapa: Etapa,
    *,
    limite: int | None = None,
    reintentar_errores: bool = False,
    carpeta_respaldo: str | Path | None = None,
    al_avanzar: Callable[[int, int], None] | None = None,
) -> Resultado:
    """Corre la etapa sobre todas sus entidades pendientes (o hasta `limite`)."""
    if not etapa.implementada:
        raise EtapaNoImplementada(f"la etapa '{etapa.nombre}' todavía no está implementada")

    if reintentar_errores:
        with db.transaccion(conn):
            conn.execute(
                "DELETE FROM etapa_estado WHERE etapa = ? AND estado = 'error'",
                (etapa.nombre,),
            )

    with db.transaccion(conn):
        corrida_id = conn.execute(
            "INSERT INTO corrida (etapa, version) VALUES (?, ?)",
            (etapa.nombre, etapa.version),
        ).lastrowid

    res = Resultado()
    while True:
        tope = LOTE if limite is None else min(LOTE, limite - res.procesadas - res.errores)
        if tope <= 0:
            break
        lote = etapa.pendientes(conn, tope)
        if not lote:
            break
        for entidad_id in lote:
            try:
                with db.transaccion(conn):
                    etapa.procesar(conn, entidad_id)
                    _marcar(conn, etapa, entidad_id, "hecho")
                res.procesadas += 1
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as exc:  # noqa: BLE001 - se registra y se sigue
                with db.transaccion(conn):
                    _marcar(conn, etapa, entidad_id, "error", f"{type(exc).__name__}: {exc}")
                res.errores += 1
        with db.transaccion(conn):
            conn.execute(
                "UPDATE corrida SET procesadas = ?, errores = ? WHERE id = ?",
                (res.procesadas, res.errores, corrida_id),
            )
        if al_avanzar:
            al_avanzar(res.procesadas, res.errores)

    if carpeta_respaldo is not None and res.procesadas:
        res.respaldo = db.respaldar(conn, carpeta_respaldo, etapa.nombre)

    with db.transaccion(conn):
        conn.execute(
            "UPDATE corrida SET terminada_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),"
            " procesadas = ?, errores = ?, respaldo = ? WHERE id = ?",
            (res.procesadas, res.errores, str(res.respaldo) if res.respaldo else None,
             corrida_id),
        )
    return res
