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


def test_etapa_marca_y_desmarca(con_datos):
    conn = con_datos
    circ = conn.agregar("apabullante", "Que apabulla.")
    sana = conn.agregar("casa", "Edificio para habitar.", pos="NOUN")
    res = stages.ejecutar(conn, stages.obtener("circulares"))
    assert res.procesadas == 2
    marcas = conn.execute(
        "SELECT entidad_id, efecto FROM depuracion WHERE criterio = 'definicion_circular'"
    ).fetchall()
    assert [(m[0], m[1]) for m in marcas] == [(circ, "revisar")]

    # Se corrige la definición y se reprocesa con una versión nueva: la marca se va,
    # la acepción sigue ahí.
    with db.transaccion(conn):
        conn.execute("UPDATE acepcion SET definicion = 'Que deja sin palabras.' WHERE id = ?",
                     (circ,))
    etapa = stages.obtener("circulares")
    etapa.version = "1-test"
    stages.ejecutar(conn, etapa)
    assert conn.execute("SELECT COUNT(*) FROM depuracion").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM acepcion").fetchone()[0] == 2
    assert sana
