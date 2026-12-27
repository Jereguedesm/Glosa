from __future__ import annotations

import pytest

from glosa import config


def test_config_del_repo():
    cfg = config.cargar()
    assert {"es", "en"} <= {i.codigo for i in cfg.activos}
    assert ("es", "en") in cfg.pares
    assert cfg.idiomas["es"].iso639_3 == "spa"


def test_sumar_idioma_sin_tocar_codigo(tmp_path):
    datos = {
        "idiomas": {
            "es": {"nombre": "español", "iso639_3": "spa"},
            "de": {"nombre": "alemán", "iso639_3": "deu"},
        },
        "pares": [["es", "de"]],
    }
    cfg = config.validar(datos)
    assert [i.codigo for i in cfg.activos] == ["es", "de"]


@pytest.mark.parametrize("datos", [
    {},
    {"idiomas": {"español": {"nombre": "x", "iso639_3": "spa"}}},
    {"idiomas": {"es": {"nombre": "x", "iso639_3": "es"}}},
    {"idiomas": {"es": {"iso639_3": "spa"}}},
    {"idiomas": {"es": {"nombre": "x", "iso639_3": "spa"}}, "pares": [["es", "fr"]]},
    {"idiomas": {"es": {"nombre": "x", "iso639_3": "spa"}}, "pares": [["es", "es"]]},
])
def test_config_invalida(datos):
    with pytest.raises(config.ConfigError):
        config.validar(datos)
