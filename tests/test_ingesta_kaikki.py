from __future__ import annotations

import gzip
import json

import pytest

from glosa import cli
from glosa.ingest import kaikki


def _e(word, *senses, lang="es", pos="noun", **extra):
    return {"word": word, "lang_code": lang, "pos": pos, "senses": list(senses), **extra}


def _s(glosa, **extra):
    return {"glosses": [glosa], **extra}


ENTRADAS = [
    _e("banco", _s("Asiento largo.", examples=[{"text": "Un banco.", "extra": 1}, {}]),
       _s("Entidad financiera.", tags=["feminine"], synonyms=[{"word": "banca"}]),
       translations=[{"word": "bench", "lang_code": "en", "lang": "Inglés", "sense_index": "1"},
                     {"word": "Bank", "lang_code": "de", "lang": "Alemán"}]),
    # Otro idioma, aunque nombre al español en sus traducciones.
    _e("bench", _s("A seat."), lang="en", translations=[{"word": "banco", "lang_code": "es"}]),
    _e("banco", _s("Asiento  LARGO.")),            # misma clave tras normalizar
    _e("correr", {"tags": ["no-gloss"]}, pos="verb"),
    _e("free", {"glosses": ["General.", "Particular."], "senseid": ["es:x"]},
       pos="adj", etymology_number="2"),
]


def _escribir(ruta, entradas=ENTRADAS):
    texto = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entradas).encode()
    ruta.write_bytes(gzip.compress(texto) if ruta.suffix == ".gz" else texto)
    return ruta


def _foto(conn):
    return [tuple(f) for t in ("lema", "entrada_origen", "acepcion_candidata")
            for f in conn.execute(f"SELECT * FROM {t} ORDER BY id")]


@pytest.fixture
def volcado(tmp_path):
    return _escribir(tmp_path / "es-wiktionary-2026-12-01.jsonl.gz")


def test_ingesta(conn, volcado):
    est = kaikki.ingerir(conn, volcado, "es")
    assert (est.lineas, est.entradas, est.candidatas, est.errores) == (5, 4, 5, 0)
    assert est.completa
    f = conn.execute("SELECT nombre, fecha_volcado, length(sha256) FROM fuente").fetchone()
    assert tuple(f) == ("kaikki-es-wiktionary", "2026-12-01", 64)
    lemas = {tuple(x) for x in conn.execute("SELECT forma, pos FROM lema")}
    assert lemas == {("banco", "NOUN"), ("correr", "VERB"), ("free", "ADJ")}
    # No se emiten IDs: eso es de la etapa `acepciones`.
    assert conn.execute("SELECT COUNT(*) FROM id_emitido").fetchone()[0] == 0

    datos = json.loads(conn.execute("SELECT datos FROM entrada_origen ORDER BY id").fetchone()[0])
    assert datos["translations"] == [{"word": "bench", "lang_code": "en", "sense_index": "1"}]
    c = conn.execute("SELECT clave, definicion, datos FROM acepcion_candidata ORDER BY id").fetchall()
    assert json.loads(c[0]["datos"])["examples"] == [{"text": "Un banco."}]
    assert json.loads(c[1]["datos"])["synonyms"] == [{"word": "banca"}]
    assert c[2]["clave"] == c[0]["clave"] + "~2"
    assert c[3]["definicion"] is None
    assert (c[4]["clave"], c[4]["definicion"]) == ("free|adj|2|es:x", "Particular.")


def test_repetir_no_cambia_nada(conn, volcado):
    kaikki.ingerir(conn, volcado, "es")
    antes = _foto(conn)
    kaikki.ingerir(conn, volcado, "es")
    conn.execute("DELETE FROM etapa_estado")  # aun perdiendo el avance
    kaikki.ingerir(conn, volcado, "es")
    assert _foto(conn) == antes


@pytest.mark.parametrize("nombre", ["v.jsonl", "v.jsonl.gz"])
def test_reanudar_da_lo_mismo(conn, tmp_path, nombre):
    from glosa import config, db
    ruta = _escribir(tmp_path / nombre)
    kaikki.ingerir(conn, ruta, "es")
    otra = db.conectar(tmp_path / "otra.db")
    config.sincronizar_idiomas(otra, config.cargar())
    vueltas = 0
    while not kaikki.ingerir(otra, ruta, "es", limite=1).completa:
        vueltas += 1
    assert vueltas == len(ENTRADAS)
    assert _foto(otra) == _foto(conn)
    otra.close()


def test_corte_en_un_lote_no_deja_nada_a_medias(conn, volcado, monkeypatch):
    original = kaikki._guardar

    def cortar(*a):
        original(*a)
        raise KeyboardInterrupt

    monkeypatch.setattr(kaikki, "_guardar", cortar)
    with pytest.raises(KeyboardInterrupt):
        kaikki.ingerir(conn, volcado, "es")
    assert _foto(conn) == []
    monkeypatch.setattr(kaikki, "_guardar", original)
    assert kaikki.ingerir(conn, volcado, "es").entradas == 4


def test_lineas_malas_se_registran_y_sigue(conn, tmp_path):
    ruta = tmp_path / "v.jsonl"
    buena = json.dumps(_e("mesa", _s("Mueble.")))
    mala_db = json.dumps(_e(["no", "texto"], _s("x")))
    ruta.write_text(f'{{"lang_code": "es", roto\n{mala_db}\n{buena}\n', encoding="utf-8")
    est = kaikki.ingerir(conn, ruta, "es")
    assert (est.entradas, est.errores, est.completa) == (1, 2, True)
    assert est.detalle_errores[0].startswith("byte 0: ")


def test_gz_truncado(conn, volcado):
    volcado.write_bytes(volcado.read_bytes()[:-20])
    with pytest.raises(kaikki.IngestaError, match="incompleto"):
        kaikki.ingerir(conn, volcado, "es")


def test_volcado_nuevo_conserva_claves(conn, tmp_path):
    kaikki.ingerir(conn, _escribir(tmp_path / "a.jsonl"), "es")
    kaikki.ingerir(conn, _escribir(tmp_path / "b.jsonl", [_e("alfa", _s("Letra."))] + ENTRADAS), "es")
    claves = [{f[0] for f in conn.execute(
        "SELECT clave FROM acepcion_candidata WHERE fuente_id = ?", (i,))} for i in (1, 2)]
    assert claves[0] < claves[1]


def test_idioma_inactivo(conn, volcado):
    with pytest.raises(kaikki.IngestaError, match="activo"):
        kaikki.ingerir(conn, volcado, "de")


def test_cli(tmp_path, volcado, capsys):
    base = ["--db", str(tmp_path / "g.db")]
    args = [*base, "ingest", "--fuente", "kaikki", "--idioma", "es", "--archivo", str(volcado),
            "--sin-respaldo"]
    assert cli.main([*args, "--limite", "1"]) == 0
    assert "parcial" in capsys.readouterr().out
    assert cli.main(args) == 0
    assert "completa: 4 entradas" in capsys.readouterr().out
    assert cli.main([*base, "status"]) == 0


def test_senseid_heredado_no_depende_del_orden():
    def sub(glosa):
        return {"glosses": ["Parte superior.", glosa], "senseid": ["en:parte"]}
    a, b, nueva = sub("De una persona."), sub("De un clavo."), sub("De un río.")
    antes = kaikki.claves_de(_e("head", a, b, lang="en"))
    despues = kaikki.claves_de(_e("head", nueva, a, b, lang="en"))
    assert len(set(despues)) == 3
    assert despues[1:] == antes
