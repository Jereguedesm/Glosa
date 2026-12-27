from __future__ import annotations

import sqlite3

import pytest

from glosa import db

ESQUEMA = db.RAIZ / "schema" / "schema.sql"


def test_migraciones_idempotentes(tmp_path):
    ruta = tmp_path / "g.db"
    c = db.conectar(ruta)
    v = db.version_esquema(c)
    assert v >= 1
    assert db.migrar(c) == []
    c.close()
    c2 = db.conectar(ruta)
    assert db.version_esquema(c2) == v


def test_wal_y_claves_foraneas(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_schema_sql_al_dia():
    """schema/schema.sql debe coincidir con aplicar todas las migraciones.

    Si falla: correr `glosa esquema --escribir` y commitear el resultado.
    """
    c = db.conectar(":memory:")
    assert ESQUEMA.read_text(encoding="utf-8") == db.volcar_esquema(c)


def _lema(conn, forma="banco", idioma="es"):
    with db.transaccion(conn):
        return conn.execute(
            "INSERT INTO lema (forma, idioma, pos) VALUES (?, ?, 'NOUN')", (forma, idioma)
        ).lastrowid


def test_pos_solo_upos(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute("INSERT INTO lema (forma, idioma, pos) VALUES ('x', 'es', 'sustantivo')")


def test_idioma_debe_existir(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute("INSERT INTO lema (forma, idioma, pos) VALUES ('Haus', 'de', 'NOUN')")


def test_traduccion_direccion_solo_lexica(con_datos):
    conn = con_datos
    a = conn.agregar("banco", "Asiento largo.", pos="NOUN")
    b = conn.agregar("bench", "A long seat.", idioma="en", pos="NOUN")
    with db.transaccion(conn):
        conn.execute(
            "INSERT INTO traduccion (origen_id, destino_id, categoria, direccion, origen)"
            " VALUES (?, ?, 'lexica', 'mas_amplia', 'fuente')", (a, b))
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute(
                "INSERT INTO traduccion (origen_id, destino_lema_id, categoria, direccion, origen)"
                " VALUES (?, 1, 'directa', 'mas_estrecha', 'fuente')", (a,))


def test_traduccion_necesita_destino(con_datos):
    conn = con_datos
    a = conn.agregar("banco", "Asiento largo.", pos="NOUN")
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute(
                "INSERT INTO traduccion (origen_id, categoria, origen)"
                " VALUES (?, 'directa', 'fuente')", (a,))


def test_categoria_invalida(con_datos):
    conn = con_datos
    a = conn.agregar("banco", "Asiento largo.", pos="NOUN")
    lema_en = _lema(conn, "bench", "en")
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute(
                "INSERT INTO traduccion (origen_id, destino_lema_id, categoria, origen)"
                " VALUES (?, ?, 'aproximada', 'fuente')", (a, lema_en))


def test_relacion_no_reflexiva(con_datos):
    conn = con_datos
    a = conn.agregar("rojo", "Del color de la sangre.")
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute(
                "INSERT INTO relacion (origen_id, destino_id, tipo, origen)"
                " VALUES (?, ?, 'sinonimo', 'fuente')", (a, a))


def test_transaccion_revierte(conn):
    with pytest.raises(RuntimeError):
        with db.transaccion(conn):
            conn.execute("INSERT INTO lema (forma, idioma, pos) VALUES ('mesa', 'es', 'NOUN')")
            raise RuntimeError("corte simulado")
    assert conn.execute("SELECT COUNT(*) FROM lema").fetchone()[0] == 0


def test_respaldo(conn, tmp_path):
    _lema(conn, "mesa")
    destino = db.respaldar(conn, tmp_path / "resp", "prueba")
    copia = sqlite3.connect(destino)
    assert copia.execute("SELECT forma FROM lema").fetchone()[0] == "mesa"
    copia.close()
