"""Exportación a JSONL: una acepción por línea, con todo lo que la acompaña.

Niveles:
  * completo: todas las acepciones, con sus marcas de depuración.
  * curado:   excluye acepciones (o acepciones de lemas) marcadas con
              efecto = 'excluir'. Las marcadas 'revisar' se incluyen.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

NIVELES = ("completo", "curado")

_EXCLUIDA = (
    "EXISTS (SELECT 1 FROM depuracion d WHERE d.efecto = 'excluir' AND ("
    " (d.entidad = 'acepcion' AND d.entidad_id = a.id) OR"
    " (d.entidad = 'lema' AND d.entidad_id = CAST(l.id AS TEXT))))"
)


def _filas(conn: sqlite3.Connection, sql: str, params: tuple | dict) -> list[dict]:
    return [dict(f) for f in conn.execute(sql, params)]


def _frecuencia(conn: sqlite3.Connection, lema_id: int) -> dict | None:
    """De la palabra, no de la acepción. El perfil es una estimación estadística."""
    f = conn.execute("SELECT franja, zipf, perfil_estimado FROM frecuencia_combinada"
                     " WHERE lema_id = ?", (lema_id,)).fetchone()
    return dict(f) if f else None


def _entrada(conn: sqlite3.Connection, a: sqlite3.Row) -> dict:
    aid = a["id"]
    return {
        "id": aid,
        "lema": a["forma"],
        "idioma": a["idioma"],
        "pos": a["pos"],
        "tipo_entrada": a["tipo_entrada"],
        "etiqueta": a["etiqueta"],
        "definicion": a["definicion"],
        "idioma_def": a["idioma_def"],
        "cili": a["cili"],
        "origen": a["origen"],
        "frecuencia": _frecuencia(conn, a["lema_id"]),
        "definicion_base": [f[0] for f in conn.execute(
            "SELECT l.forma FROM definicion_enlace d JOIN lema l ON l.id = d.lema_id"
            " WHERE d.acepcion_id = ? ORDER BY l.forma", (aid,))],
        "variantes": [f[0] for f in conn.execute(
            "SELECT DISTINCT l.forma FROM forma f JOIN lema l ON l.id = f.lema_id"
            " WHERE f.destino_lema_id = ? AND f.tipo = 'variante' ORDER BY l.forma",
            (a["lema_id"],))],
        "marcas": _filas(conn, "SELECT tipo, valor FROM marca WHERE acepcion_id = ?"
                         " ORDER BY tipo, valor", (aid,)),
        "ejemplos": _filas(conn, "SELECT texto, origen FROM ejemplo WHERE acepcion_id = ?"
                           " ORDER BY id", (aid,)),
        "relaciones": _filas(conn, "SELECT tipo, destino_id AS destino, estado FROM relacion"
                             " WHERE origen_id = ? ORDER BY tipo, destino_id", (aid,)),
        "equivalencias": _filas(
            conn,
            "SELECT t.destino_id AS destino, l2.forma AS destino_lema, l2.idioma AS destino_idioma,"
            " t.categoria, t.direccion, t.registro_distinto, t.estado, t.origen, t.seguridad"
            " FROM traduccion t LEFT JOIN lema l2 ON l2.id = t.destino_lema_id"
            " WHERE t.origen_id = :a AND t.estado <> 'rechazada'"
            # Cada par se guarda una vez: del otro lado se lee al revés.
            " UNION SELECT t.origen_id, l2.forma, l2.idioma, t.categoria,"
            " CASE t.direccion WHEN 'mas_amplia' THEN 'mas_estrecha' WHEN 'mas_estrecha' THEN 'mas_amplia' END,"
            " t.registro_distinto, t.estado, t.origen, t.seguridad FROM traduccion t JOIN acepcion a2 ON a2.id = t.origen_id"
            " JOIN lema l2 ON l2.id = a2.lema_id WHERE t.destino_id = :a AND t.estado <> 'rechazada'"
            " ORDER BY 2, 1",
            {"a": aid},
        ),
        "depuracion": _filas(conn, "SELECT criterio, efecto, detalle FROM depuracion"
                             " WHERE entidad = 'acepcion' AND entidad_id = ?"
                             " ORDER BY criterio", (aid,)),
    }


def exportar(conn: sqlite3.Connection, destino: str | Path, nivel: str = "completo",
             zipf_minimo: float | None = None) -> int:
    """Escribe el JSONL y devuelve cuántas acepciones exportó."""
    if nivel not in NIVELES:
        raise ValueError(f"nivel inválido: {nivel} (opciones: {', '.join(NIVELES)})")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    condiciones, params = [], ()
    if nivel == "curado":
        condiciones.append(f"NOT {_EXCLUIDA}")
    if zipf_minimo is not None:     # las listas no cuentan locuciones: no se cortan
        condiciones.append("(instr(l.forma, ' ') > 0 OR EXISTS (SELECT 1 FROM frecuencia_combinada f"
                           " WHERE f.lema_id = l.id AND f.zipf_max >= ?))")
        params = (zipf_minimo,)
    filtro = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    sql = (
        "SELECT a.*, l.forma, l.idioma, l.pos, l.tipo_entrada"
        " FROM acepcion a JOIN lema l ON l.id = a.lema_id "
        f"{filtro} ORDER BY l.idioma, l.forma, a.orden, a.id"
    )
    n = 0
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for a in conn.execute(sql, params):
            f.write(json.dumps(_entrada(conn, a), ensure_ascii=False) + "\n")
            n += 1
    tmp.replace(destino)  # escritura atómica: nunca queda un archivo a medias
    return n
