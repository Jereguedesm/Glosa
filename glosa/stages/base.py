"""Motor de etapas: idempotentes, reanudables, cada entidad entera o nada.

Cada etapa declara:
  * nombre y version (cambiar la versión hace que todo se reprocese);
  * entidades_sql: consulta que devuelve, en una columna `id`, las entidades
    que le corresponden (acepciones, lemas...), en orden estable;
  * procesar(conn, entidad_id): el trabajo sobre una entidad.

El motor procesa cada entidad dentro de una transacción (propia, o de un grupo
si la etapa declara por_transaccion) que también escribe su fila en etapa_estado. Si se corta la luz a mitad de camino, la entidad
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
from typing import Any, Callable

from .. import db

LOTE = 500


class EtapaNoImplementada(NotImplementedError):
    pass


class Detener(Exception):
    """Corta la corrida sin marcar la entidad: el problema no es de ella."""


class Etapa:
    nombre: str = ""
    version: str = "0"
    descripcion: str = ""
    implementada: bool = True
    entidades_sql: str = ""
    # Entidades por transacción. Más de una sirve para etapas de millones de
    # entidades cortas: cada una va en su SAVEPOINT, así que sigue quedando
    # entera o nada, y un corte solo obliga a rehacer el último grupo.
    por_transaccion: int = 1
    usa_modelo: bool = False
    aviso_cada: int | None = None   # entidades entre avisos de avance
    preparado: Any = None

    def preparar(self, conn: sqlite3.Connection, entidad_id: str) -> Any:
        """Trabajo lento y sin escrituras (llamar al modelo). Corre fuera de la
        transacción, para no bloquear la base; procesar lo lee en self.preparado."""
        return None

    def preparar_grupo(self, conn: sqlite3.Connection, ids: list[str]) -> dict[str, Any]:
        """Prepara juntas las entidades de una transacción. La que falla lleva su
        excepción como valor. Se redefine cuando conviene pedirle al modelo de a muchas."""
        salida: dict[str, Any] = {}
        for entidad_id in ids:
            try:
                salida[entidad_id] = self.preparar(conn, entidad_id)
            except Detener:
                raise
            except Exception as exc:  # noqa: BLE001 - se registra y se sigue
                salida[entidad_id] = exc
        return salida

    def iniciar(self, conn: sqlite3.Connection) -> None:
        """Antes de la primera entidad, si hay alguna pendiente."""

    def cerrar(self) -> None:
        """Al terminar, también después de una pausa o un error."""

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
    pausada: bool = False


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
    pausar: Callable[[], bool] = lambda: False,
) -> Resultado:
    """Corre la etapa sobre todas sus entidades pendientes (o hasta `limite`).

    `pausar` se consulta antes de cada transacción: si da True, la corrida para ahí."""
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
    # Los pendientes se piden una sola vez: volver a pedirlos en cada lote
    # recorrería de nuevo todo lo ya hecho.
    pendientes = etapa.pendientes(conn, -1 if limite is None else max(limite, 0))
    paso = etapa.aviso_cada or max(LOTE, len(pendientes) // 50)
    try:
        if pendientes:
            etapa.iniciar(conn)
        for inicio in range(0, len(pendientes), paso):
            lote = pendientes[inicio:inicio + paso]
            for i in range(0, len(lote), etapa.por_transaccion):
                if pausar():
                    res.pausada = True
                    break
                grupo = lote[i:i + etapa.por_transaccion]
                preparados = etapa.preparar_grupo(conn, grupo)
                with db.transaccion(conn):
                    for entidad_id in grupo:
                        conn.execute("SAVEPOINT entidad")
                        try:
                            if isinstance(preparados[entidad_id], Exception):
                                raise preparados[entidad_id]
                            etapa.preparado = preparados[entidad_id]
                            etapa.procesar(conn, entidad_id)
                            _marcar(conn, etapa, entidad_id, "hecho")
                            res.procesadas += 1
                        except Exception as exc:  # noqa: BLE001 - se registra y se sigue
                            conn.execute("ROLLBACK TO entidad")
                            _marcar(conn, etapa, entidad_id, "error", f"{type(exc).__name__}: {exc}")
                            res.errores += 1
                        conn.execute("RELEASE entidad")
            with db.transaccion(conn):
                conn.execute(
                    "UPDATE corrida SET procesadas = ?, errores = ? WHERE id = ?",
                    (res.procesadas, res.errores, corrida_id),
                )
            if al_avanzar:
                al_avanzar(res.procesadas, res.errores)
            if res.pausada:
                break
    finally:
        etapa.cerrar()

    if carpeta_respaldo is not None and res.procesadas and not res.pausada:
        res.respaldo = db.respaldar(conn, carpeta_respaldo, etapa.nombre)

    with db.transaccion(conn):
        conn.execute(
            "UPDATE corrida SET terminada_en = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),"
            " procesadas = ?, errores = ?, respaldo = ? WHERE id = ?",
            (res.procesadas, res.errores, str(res.respaldo) if res.respaldo else None,
             corrida_id),
        )
    return res
