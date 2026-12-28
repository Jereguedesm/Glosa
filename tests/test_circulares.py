from __future__ import annotations

import pytest

from glosa import db, stages
from glosa.stages.circulares import coincidencias, es_circular


@pytest.mark.parametrize("lema, definicion", [
    ("apabullante", "Que apabulla."),
    ("correr", "Acción de correr."),
    ("tomar el pelo", "Tomar el pelo a alguien; burlarse."),
    ("Árbol", "Planta con forma de arbol."),          # sin importar tildes ni mayúsculas
    ("rápidamente", "De manera rápida."),
    ("happiness", "The state of being happy."),          # independiente del idioma
])
def test_detecta(lema, definicion):
    assert es_circular(lema, definicion), coincidencias(lema, definicion)


@pytest.mark.parametrize("lema, definicion", [
    ("casa", "Edificio para habitar."),
    ("ir", "Moverse de un lugar a otro."),
    ("canción", "Composición en verso que se canta."),
    ("rojo", ""),
])
def test_no_detecta(lema, definicion):
    assert not es_circular(lema, definicion)


def _clases(conn):
    enlaces = {}
    for a, forma in conn.execute("SELECT d.acepcion_id, l.forma FROM definicion_enlace d"
                                 " JOIN lema l ON l.id = d.lema_id"):
        enlaces.setdefault(a, []).append(forma)
    marcas = {f[0] for f in conn.execute(
        "SELECT entidad_id FROM depuracion WHERE criterio = 'definicion_circular'")}
    return enlaces, marcas


def test_correcta_enlace_o_modelo(con_datos):
    conn, a = con_datos, con_datos.agregar
    a("acebo", "Arbusto de hojas espinosas.", pos="NOUN")
    correcta = a("acebal", "Sitio poblado de acebos.", pos="NOUN")
    a("danzar", "Moverse al compás de la música.", pos="VERB")
    danza = a("danza", "Acción y efecto de danzar.", pos="NOUN")
    cadena = a("danzante", "Relativo a la danza.")
    a("starch", "A white powder found in plants.", "en", "NOUN")
    ingles = a("starchy", "Of or pertaining to starch.", "en")
    sustantivo = a("metaphor", "A figure of speech.", "en", "NOUN")
    verbo = a("metaphor", "To use a metaphor.", "en", "VERB")
    sin_base = a("mascujador", "Que mascuja.")
    ciclo = [a("filmar", "Hacer una filmación.", pos="VERB"),
             a("filmación", "Acción de filmar.", pos="NOUN")]
    stages.ejecutar(conn, stages.obtener("circulares"))
    enlaces, marcas = _clases(conn)
    assert enlaces == {danza: ["danzar"], cadena: ["danza"], ingles: ["starch"], verbo: ["metaphor"]}
    assert marcas == {sin_base, *ciclo}
    assert not {correcta, sustantivo} & (marcas | set(enlaces))


def test_enlaza_a_traves_de_la_forma_conjugada(con_datos):
    conn = con_datos
    conn.agregar("apabullar", "Dejar a alguien confuso.", pos="VERB")
    circ = conn.agregar("apabullante", "Que apabulla.")
    with db.transaccion(conn):
        forma, lema = (conn.execute(
            "INSERT INTO lema (forma, idioma, pos) VALUES (?, 'es', 'VERB')"
            " ON CONFLICT DO UPDATE SET forma = excluded.forma RETURNING id", (f,)).fetchone()[0]
            for f in ("apabulla", "apabullar"))
        conn.execute("INSERT INTO forma VALUES (?, 'flexion', 'apabullar', ?)", (forma, lema))
    stages.ejecutar(conn, stages.obtener("circulares"))
    assert _clases(conn) == ({circ: ["apabullar"]}, set())


def test_etapa_marca_y_desmarca(con_datos):
    conn = con_datos
    circ = conn.agregar("apabullante", "Que apabulla.")
    conn.agregar("casa", "Edificio para habitar.", pos="NOUN")
    assert stages.ejecutar(conn, stages.obtener("circulares")).procesadas == 2
    assert _clases(conn) == ({}, {circ})
    # Se corrige la definición y se reprocesa con una versión nueva: la marca se va,
    # la acepción sigue ahí.
    with db.transaccion(conn):
        conn.execute("UPDATE acepcion SET definicion = 'Que deja sin palabras.' WHERE id = ?",
                     (circ,))
    etapa = stages.obtener("circulares")
    etapa.version = "2-test"
    stages.ejecutar(conn, etapa)
    assert _clases(conn) == ({}, set())
    assert conn.execute("SELECT COUNT(*) FROM acepcion").fetchone()[0] == 2
