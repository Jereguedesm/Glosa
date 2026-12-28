import json

import pytest

from glosa import config, controles
from glosa.db import RAIZ

DISTINTIVAS = {i.codigo: i.palabras_distintivas for i in config.cargar().activos}


def _def(lema, original, texto, idioma="es"):
    return controles.definicion(lema, original, texto, idioma, DISTINTIVAS)


def test_definicion_aceptada():
    assert _def("danza", "Acción de danzar.", "Movimiento del cuerpo al compás de la música.") is None


@pytest.mark.parametrize("texto", [
    "Forma suavizada de un intensificador vulgar.",
    "Que muestra pereza o falta de energía.",
])
def test_rechaza_espanol_donde_va_ingles(texto):
    assert _def("slothy", "Like a sloth.", texto, "en") == "otro_idioma"


def test_rechaza_ingles_donde_va_espanol():
    assert _def("pereza", "x", "The quality of being slow to act.") == "otro_idioma"


def test_rechaza_vacia_larga_y_repetida():
    assert _def("danza", "Acción de danzar.", " ") == "sin_respuesta"
    assert _def("danza", "Acción de danzar.", "que " * 41) == "muy_larga"
    assert _def("danza", "Acción de danzar.", "Lo que hace quien danza.") == "repite_raiz"


def test_nombre_propio_del_original_se_puede_repetir():
    original = "Seguidor de Venustiano Carranza."
    assert _def("carrancista", original, "Partidario de Venustiano Carranza.") is None
    assert _def("carrancista", original, "Partidario del carrancismo.") == "repite_raiz"


def test_ejemplo():
    def ej(texto):
        return controles.ejemplo("derretirse", texto, "es", DISTINTIVAS)
    assert ej("El chocolate se derretía en la taza.") is None
    assert ej("El hielo se volvió agua en la taza.") == "sin_lema"
    assert ej("Se derritió.") == "muy_corta"
    assert ej("El hielo " + "se derretía " * 10) == "muy_larga"


def test_ejemplo_con_otro_verbo_parecido():
    lemas = {"aterrizó": {"aterrizar"}, "aterró": {"aterrar"}, "cansé": {"cansar"},
             "derrite": {"derretir"}, "crept": {"creep"}, "de": {"de"}}
    def ej(lema, texto):
        return controles.ejemplo(lema, texto, "es", DISTINTIVAS, lambda p: lemas.get(p, set()))
    assert ej("aterrar", "El barco aterrizó en el puerto.") == "otra_palabra"
    assert ej("aterrar", "El barco aterró en el puerto.") is None
    assert ej("cansarse", "Me cansé mucho en la subida.") is None
    assert ej("derretirse", "La manteca se derrite al sol.") is None     # la raíz cambia
    assert ej("derretirse", "Un vaso de agua fría.") == "sin_lema"
    assert controles.ejemplo("creep on", "The thief crept on the guard.", "en", DISTINTIVAS,
                             lambda p: lemas.get(p, set())) is None
    assert ej("aterrar", "Los barcos aterrarían en el puerto.") is None     # forma sin datos


def test_equivalencia():
    assert controles.equivalencia("directa", "ninguna") is None
    assert controles.equivalencia("no_corresponde", "ninguna") is None
    assert controles.equivalencia("lexica", "mas_amplia") is None
    assert controles.equivalencia("lexica", "ninguna") == "direccion_incoherente"
    assert controles.equivalencia("directa", "mas_amplia") == "direccion_incoherente"
    assert controles.equivalencia("otra", "ninguna") == "categoria_invalida"


def test_palabras_distintivas_no_se_pisan():
    assert all(DISTINTIVAS.values())
    assert not set(DISTINTIVAS["es"]) & set(DISTINTIVAS["en"])


def test_prompts_declaran_un_esquema_valido():
    rutas = sorted((RAIZ / "prompts").glob("*@*.md"))
    assert rutas
    for ruta in rutas:
        cabecera, cuerpo = ruta.read_text(encoding="utf-8").removeprefix("---\n").split("\n---\n", 1)
        esquema = json.loads(cabecera.removeprefix("esquema: "))
        assert set(esquema["required"]) == set(esquema["properties"])
        assert cuerpo.strip()
