from __future__ import annotations

import sqlite3

import pytest

from glosa import db, ids


def test_formato():
    for _ in range(1000):
        valor = ids.generar()
        assert ids.es_valido(valor)
        assert len(valor) == ids.LONGITUD
        assert not set(valor) & set("ilou")


def test_es_valido_rechaza():
    for malo in ["", "abc", "ABCDEFGH", "abcdefgi", "abcdefg!", "123456789", None, 12345678]:
        assert not ids.es_valido(malo)


def test_emitir_registra_y_son_unicos(conn):
    with db.transaccion(conn):
        emitidos = [ids.emitir(conn) for _ in range(2000)]
    assert len(set(emitidos)) == len(emitidos)
    n = conn.execute("SELECT COUNT(*) FROM id_emitido").fetchone()[0]
    assert n == 2000


def test_choque_reintenta(conn):
    secuencia = iter(["aaaaaaaa", "aaaaaaaa", "aaaaaaaa", "bbbbbbbb"])
    with db.transaccion(conn):
        primero = ids.emitir(conn, generador=lambda: next(secuencia))
        segundo = ids.emitir(conn, generador=lambda: next(secuencia))
    assert primero == "aaaaaaaa"
    assert segundo == "bbbbbbbb"


def test_nunca_reutiliza_aunque_no_haya_acepcion(conn):
    """Un ID emitido sigue ocupado aunque nunca se haya usado en una acepción."""
    with db.transaccion(conn):
        ids.emitir(conn, generador=lambda: "cccccccc")
    with db.transaccion(conn):
        with pytest.raises(ids.IdAgotadoError):
            ids.emitir(conn, generador=lambda: "cccccccc")


def test_generador_invalido(conn):
    with db.transaccion(conn):
        with pytest.raises(ValueError):
            ids.emitir(conn, generador=lambda: "NOVALIDO")


def test_acepcion_exige_id_emitido(conn):
    with db.transaccion(conn):
        lema_id = conn.execute(
            "INSERT INTO lema (forma, idioma, pos) VALUES ('casa', 'es', 'NOUN')"
        ).lastrowid
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaccion(conn):
            conn.execute(
                "INSERT INTO acepcion (id, lema_id, idioma_def) VALUES ('dddddddd', ?, 'es')",
                (lema_id,),
            )


def test_id_para_origen(con_datos):
    conn = con_datos
    aid = conn.agregar("verde", "Del color de la hierba.")
    with db.transaccion(conn):
        conn.execute(
            "INSERT INTO acepcion_origen (fuente_nombre, clave, acepcion_id) VALUES (?, ?, ?)",
            ("kaikki-es-wiktionary", "verde|adj|1|s1", aid),
        )
    assert ids.id_para_origen(conn, "kaikki-es-wiktionary", "verde|adj|1|s1") == aid
    assert ids.id_para_origen(conn, "kaikki-es-wiktionary", "verde|adj|1|s2") is None
