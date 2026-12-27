from __future__ import annotations

import pytest

from glosa import config, db


@pytest.fixture
def conn(tmp_path):
    """Base en disco (WAL real), con los idiomas de config/idiomas.yaml."""
    c = db.conectar(tmp_path / "glosa.db")
    with db.transaccion(c):
        config.sincronizar_idiomas(c, config.cargar())
    yield c
    c.close()


@pytest.fixture
def con_datos(conn):
    """Unas pocas acepciones mínimas para probar etapas y export."""
    from glosa import ids

    def agregar(forma: str, definicion: str, idioma: str = "es", pos: str = "ADJ") -> str:
        with db.transaccion(conn):
            lema_id = conn.execute(
                "INSERT INTO lema (forma, idioma, pos) VALUES (?, ?, ?)"
                " ON CONFLICT DO UPDATE SET forma = excluded.forma RETURNING id",
                (forma, idioma, pos),
            ).fetchone()[0]
            aid = ids.emitir(conn)
            conn.execute(
                "INSERT INTO acepcion (id, lema_id, definicion, idioma_def) VALUES (?, ?, ?, ?)",
                (aid, lema_id, definicion, idioma),
            )
        return aid

    return _ConDatos(conn, agregar)


class _ConDatos:
    """La conexión de siempre, más un atajo `agregar` para crear acepciones."""

    def __init__(self, conn, agregar):
        self._conn = conn
        self.agregar = agregar

    def __getattr__(self, nombre):
        return getattr(self._conn, nombre)
