import json

import pytest

from glosa import config, stages
from glosa.ingest import kaikki
from glosa.stages.pares import resumen


def _entrada(palabra, idioma, sentidos, traducciones=(), pos="noun"):
    otro = "en" if idioma == "es" else "es"
    return {"word": palabra, "pos": pos, "lang_code": idioma,
            "senses": [s if isinstance(s, dict) else {"glosses": [s]} for s in sentidos],
            "translations": [{"word": w, "lang_code": otro, **({"sense": s} if s else {})}
                             for w, s in traducciones]}


@pytest.fixture
def pares(conn, tmp_path):
    datos = {
        "es": [
            _entrada("ajo", "es", ["Planta de bulbo comestible."], [("garlic", None)]),
            _entrada("banco", "es", ["Empresa financiera.", "Asiento largo."],
                     [("bank", None), ("bench", None)]),
            _entrada("casa", "es", ["Edificio para vivir."]),
            _entrada("casas", "es", [{"glosses": ["Forma del plural de casa."], "tags": ["form-of", "plural"],
                                      "form_of": [{"word": "casa"}]}]),
            _entrada("nota", "es", ["Escrito breve.", "Sonido."], [("note", "1"), ("note", "2")]),
        ],
        "en": [
            _entrada("garlic", "en", ["A plant with an edible bulb."], [("ajo", "plant"), ("ajo", "plant")]),
            _entrada("bank", "en", ["An institution.", "A sandbank."],
                     [("banco", "institution"), ("banco", "sandbank")]),
            _entrada("houses", "en", ["A noble family."], [("casas", None), ("inexistente", None)]),
            _entrada("note", "en", ["A short message.", "A sound."], [("nota", "message"), ("nota", "sound")]),
        ],
    }
    cfg = config.cargar()
    for idioma, entradas in datos.items():
        ruta = tmp_path / f"{idioma}.jsonl"
        ruta.write_text("".join(json.dumps(e) + "\n" for e in entradas), encoding="utf-8")
        kaikki.ingerir(conn, ruta, idioma, cfg=cfg)
    norma = stages.obtener("normalizacion")
    norma.cfg = cfg
    assert stages.ejecutar(conn, norma).errores == 0
    for version in ("1", "otra"):       # repetir da lo mismo
        etapa = stages.obtener("pares")
        etapa.version = version
        assert stages.ejecutar(conn, etapa).errores == 0
    return conn


def _de(conn, origen):
    return [tuple(f) for f in conn.execute(
        "SELECT p.palabra, d.forma, p.estado, p.por_forma FROM par_traduccion p"
        " JOIN lema o ON o.id = p.origen_lema_id LEFT JOIN lema d ON d.id = p.destino_lema_id"
        " WHERE o.forma = ? ORDER BY p.fila", (origen,))]


def test_reglas(pares):
    # Una acepción por lado y se listan mutuamente: directa, contada una vez.
    assert sorted(f[2] for f in _de(pares, "ajo") + _de(pares, "garlic")) == [
        "directa", "repetida", "repetida"]
    # Una fila contra dos: la suelta es alguna de las otras.
    assert [f[2] for f in _de(pares, "bank")] == ["modelo", "modelo"]
    assert _de(pares, "banco") == [("bank", "bank", "repetida", 0), ("bench", None, "sin_destino", 0)]
    # La forma va a su lema. Nadie devuelve el enlace: decide el modelo.
    assert _de(pares, "houses") == [("casas", "casa", "modelo", 1), ("inexistente", None, "sin_destino", 0)]
    # Varias filas de cada lado: no se sabe cuál es cuál, no se unifica.
    assert {f[2] for f in _de(pares, "nota") + _de(pares, "note")} == {"modelo"}


def test_resumen_por_franja(pares):
    lema = pares.execute("SELECT id FROM lema WHERE forma = 'bank'").fetchone()[0]
    pares.execute("INSERT INTO frecuencia_combinada (lema_id, zipf, zipf_max, listas, franja)"
                  " VALUES (?, 5.1, 5.2, 3, 'muy_comun')", (lema,))
    estados, franjas = resumen(pares)
    assert estados == {"modelo": 7, "directa": 1, "repetida": 3, "sin_destino": 2}
    assert franjas == {"muy_comun": 2, "sin_dato": 5}
