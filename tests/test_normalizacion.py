from __future__ import annotations

import csv
import json

import pytest

from glosa import cli, config, db, stages
from glosa.ingest import kaikki


def _s(glosa, **extra):
    return {"glosses": [glosa], **extra}


def _forma(glosa, *destinos):
    return _s(glosa, form_of=[{"word": d} for d in destinos], tags=["form-of"])


def _alt(glosa, destino, *tags):
    return _s(glosa, alt_of=[{"word": destino}], tags=["alt-of", *tags])


@pytest.fixture
def base(conn, tmp_path):
    """Ingiere entradas (palabra, pos, *acepciones), corre la etapa y mira el resultado."""
    class Base:
        def correr(self, *entradas, idioma="es"):
            ruta = tmp_path / f"{idioma}.jsonl"
            ruta.write_text("".join(
                json.dumps({"word": p, "pos": pos, "lang_code": idioma, "senses": s}) + "\n"
                for p, pos, *s in entradas), encoding="utf-8")
            assert kaikki.ingerir(conn, ruta, idioma).errores == 0
            res = stages.ejecutar(conn, stages.obtener("normalizacion"))
            assert res.errores == 0
            return self

        def marcas(self, palabra, pos=None):
            return {f[0]: f[1] for f in conn.execute(
                "SELECT d.criterio, d.efecto FROM depuracion d JOIN lema l"
                " ON d.entidad_id = CAST(l.id AS TEXT) WHERE d.entidad = 'lema'"
                " AND l.forma = ? AND l.pos = COALESCE(?, l.pos)", (palabra, pos))}

        def destinos(self, palabra):
            return [tuple(f) for f in conn.execute(
                "SELECT f.tipo, f.destino_forma, d.forma FROM forma f"
                " JOIN lema l ON l.id = f.lema_id LEFT JOIN lema d ON d.id = f.destino_lema_id"
                " WHERE l.forma = ? ORDER BY 2", (palabra,))]
    return Base()


EXCLUIDA = {"forma_flexionada": "excluir"}
VARIANTE = {"variante_ortografica": "excluir"}


def test_flexion_apunta_a_su_lema(base):
    base.correr(("correr", "verb", _s("Ir rápido.")),
                ("corrió", "verb", _forma("Tercera persona (él; usted, 2.ª persona) de correr.",
                                          "correr")))
    assert base.marcas("corrió") == EXCLUIDA
    assert base.destinos("corrió") == [("flexion", "correr", "correr")]
    assert base.marcas("correr") == {}


def test_significado_propio_se_queda(base):
    base.correr(("cansar", "verb", _s("Causar cansancio.")),
                ("cansado", "adj", _s("Que siente cansancio.")),
                ("cansado", "participle", _s("Participio de cansar o de cansarse.")),
                ("gafa", "noun", _s("Grapa.")),
                ("gafas", "noun", _forma("Forma del plural de gafa.", "gafa"),
                 _s("Anteojos.")))
    assert base.marcas("cansado", "ADJ") == {}
    assert base.marcas("cansado", "VERB") == EXCLUIDA
    assert base.marcas("gafas") == {}
    # Aunque se quede, también lleva a 'gafa'.
    assert base.destinos("gafas") == [("flexion", "gafa", "gafa")]


@pytest.mark.parametrize("glosa, marcas", [
    ("Grafía obsoleta de tío.", VARIANTE),
    ("Variante poco usada de tío (familiar).", VARIANTE),
    ("Gerundio irregular de tío.", EXCLUIDA),
    ("Variante de la lengua eslava del antiguo serbocroata.", {"posible_forma": "revisar"}),
    ("Diminutivo de tío.", {}),
    ("Forma de modulación de señales.", {}),
])
def test_patrones_es(base, glosa, marcas):
    base.correr(("tío", "noun", _s("Hermano del padre.")), ("x", "noun", _s(glosa)))
    assert base.marcas("x") == marcas


def test_en_variantes_y_siglas(base):
    base.correr(("color", "noun", _s("Hue.")), ("free kick", "noun", _s("A kick.")),
                ("colour", "noun", _alt("Alternative spelling of color.", "color", "alternative")),
                ("kolor", "noun", _s("Filter-avoidance spelling of color (“hue”).")),
                ("free", "noun", _alt("Abbreviation of free kick.", "free kick", "abbreviation")),
                ("hue", "noun", _s("Synonym of color.")), idioma="en")
    assert base.marcas("colour") == base.marcas("kolor") == VARIANTE
    assert base.marcas("free") == base.marcas("hue") == {}


def test_sigue_la_cadena(base):
    base.correr(("colours", "noun", _forma("plural of colour", "colour")),
                ("colour", "noun", _alt("Alternative form of color.", "color", "alternative")),
                ("color", "noun", _s("Hue.")), idioma="en")
    assert base.destinos("colours") == [("flexion", "colour", "color")]


def test_ciclo_nunca_excluye_a_todos(base):
    base.correr(("a", "noun", _alt("Alternative form of b.", "b")),
                ("b", "noun", _alt("Alternative form of a.", "a")),
                ("as", "noun", _forma("plural of a", "a")), idioma="en")
    assert base.marcas("a") == base.marcas("b") == {"ciclo_de_formas": "revisar"}
    assert base.marcas("as") == EXCLUIDA
    assert base.destinos("as")[0][2] in ("a", "b")


def test_destino_que_no_esta(base):
    base.correr(("zs", "noun", _forma("plural of z", "z")),
                ("y", "noun", _alt("Alternative form of w.", "w")),
                ("ys", "noun", _forma("plural of y", "y")), idioma="en")
    assert base.marcas("zs") == {**EXCLUIDA, "forma_sin_lema": "revisar"}
    assert base.marcas("y") == {"variante_sin_lema": "revisar"}
    assert base.destinos("ys") == [("flexion", "y", "y")]


def test_dudosos(base):
    base.correr(("Canada", "name", _s("A country.")),
                ("Canadas", "name", _forma("plural of Canada; the colonies of Upper Canada",
                                           "Canada")),
                ("flasks", "noun", _forma("plural of flask; alternative spelling of flasq.",
                                          "Canada")),
                ("raro", "noun", _s("Something else", tags=["form-of"])),
                ("mismo", "noun", _forma("plural of mismo", "mismo")), idioma="en")
    assert base.marcas("Canadas") == {"forma_con_definicion": "revisar"}
    assert base.marcas("flasks") == EXCLUIDA
    assert base.marcas("raro") == base.marcas("mismo") == {"marca_sin_destino": "revisar"}


def test_clases_y_nada_se_borra(base, conn):
    base.correr(("ir", "verb", _s("Moverse.")), ("va", "verb", _forma("De ir.", "ir")),
                ("nada", "noun", {"tags": ["no-gloss"]}))
    assert [f[0] for f in conn.execute("SELECT clase FROM acepcion_candidata ORDER BY id")] == [
        "propia", "flexion", "vacia"]
    assert base.marcas("nada") == {}


def test_reprocesar_da_lo_mismo(base, conn):
    base.correr(("ir", "verb", _s("Moverse.")), ("va", "verb", _forma("De ir.", "ir")),
                ("q", "noun", _s("Variante de la cosa.")))

    def foto():
        return [tuple(f) for sql in (
            "SELECT * FROM forma", "SELECT entidad_id, criterio, detalle, efecto FROM depuracion"
            " ORDER BY 1, 2", "SELECT id, clase FROM acepcion_candidata") for f in conn.execute(sql)]
    antes = foto()
    etapa = stages.obtener("normalizacion")
    etapa.version = "prueba"
    assert stages.ejecutar(conn, etapa).procesadas == 3
    assert foto() == antes


def test_grupo_con_error_y_corte(con_datos):
    """Con varias entidades por transacción, un error solo afecta a la suya y un
    corte solo obliga a rehacer el último grupo."""
    from test_etapas import Contadora, _poblar
    conn = con_datos
    aids = sorted(_poblar(conn, 10))
    etapa = Contadora(cortar_en=7, fallar={aids[1]})
    etapa.por_transaccion = 4
    with pytest.raises(KeyboardInterrupt):
        stages.ejecutar(conn, etapa)
    assert etapa.contar(conn) == {"total": 10, "hecho": 3, "error": 1, "pendiente": 6}
    assert stages.ejecutar(conn, Contadora()).procesadas == 6
    assert sorted(f[0] for f in conn.execute("SELECT orden FROM acepcion")) == [0] + [1] * 9


def test_export_lista_variantes(base, conn, tmp_path):
    from glosa import ids
    from glosa.export import jsonl
    base.correr(("septiembre", "noun", _s("Noveno mes.")),
                ("setiembre", "noun", _s("Variante de septiembre.")))
    with db.transaccion(conn):
        conn.execute("INSERT INTO acepcion (id, lema_id, definicion, idioma_def)"
                     " SELECT ?, id, 'Noveno mes.', 'es' FROM lema WHERE forma = 'septiembre'",
                     (ids.emitir(conn),))
    jsonl.exportar(conn, tmp_path / "s.jsonl")
    assert json.loads((tmp_path / "s.jsonl").read_text("utf-8"))["variantes"] == ["setiembre"]


def test_cli_dudosos(base, conn, tmp_path, capsys):
    base.correr(("q", "noun", _s("Variante de la cosa.")))
    ruta = conn.execute("PRAGMA database_list").fetchone()[2]
    salida = tmp_path / "d.csv"
    assert cli.main(["--db", ruta, "dudosos", "--etapa", "normalizacion",
                     "--salida", str(salida)]) == 0
    assert "posible_forma" in capsys.readouterr().out
    filas = list(csv.reader(salida.read_text("utf-8-sig").splitlines()))
    assert filas[1] == ["es", "posible_forma", "q", "NOUN", "Variante de la cosa."]


@pytest.mark.parametrize("patrones", [
    {"otro": ["(?P<lema>x)"]}, {"flexion": ["("]}, {"flexion": ["sin grupo"]}])
def test_patrones_invalidos(patrones):
    with pytest.raises(config.ConfigError):
        config.validar({"idiomas": {"es": {"nombre": "x", "iso639_3": "spa",
                                          "patrones": patrones}}})


@pytest.mark.parametrize("etiquetas, marcas", [
    (["agent"], {}), (["diminutive"], {}), (["feminine"], {}), (["abbreviation"], {}),
    (["plural"], EXCLUIDA), (["past", "dialectal"], EXCLUIDA), ([], EXCLUIDA),
    (["rare"], VARIANTE),
])
def test_form_of_segun_etiquetas(base, etiquetas, marcas):
    glosa = {**_forma("... of evaluate", "evaluate"), "tags": ["form-of", *etiquetas]}
    base.correr(("evaluate", "verb", _s("To assess.")), ("x", "noun", glosa), idioma="en")
    assert base.marcas("x") == marcas


def test_describir_una_grafia_no_es_serlo(base):
    base.correr(("words", "noun", _s("Speech.")),
                ("spelling", "noun", _s("The manner of spelling of words.")), idioma="en")
    assert base.marcas("spelling") == {}


def test_apostrofo_tipografico(base):
    base.correr(("they're", "phrase", _s("They are.")),
                ("their", "phrase", _alt("Misspelling of they’re.", "they’re", "misspelling")),
                idioma="en")
    assert base.destinos("their") == [("variante", "they’re", "they're")]


def test_destinos_siempre_conservados(base, conn):
    """Con cadenas, círculos, bifurcaciones y huecos, nada apunta a algo excluido."""
    import random
    azar = random.Random(7)
    nombres = [f"p{i}" for i in range(120)]
    entradas = []
    for n in nombres:
        destinos = azar.sample(nombres + ["no-esta"] * 20, azar.choice([1, 1, 2]))
        tipo = azar.random()
        if tipo < 0.08:
            entradas.append((n, "noun", _s("Algo propio.")))
        elif tipo < 0.5:
            entradas.append((n, "noun", _forma("plural of ...", *destinos)))
        else:
            entradas.append((n, "noun", {**_alt("Alternative form of ...", "", "alternative"),
                                         "alt_of": [{"word": d} for d in destinos]}))
    base.correr(*entradas, idioma="en")
    excluidos = {int(f[0]) for f in conn.execute(
        "SELECT entidad_id FROM depuracion WHERE efecto = 'excluir'")}
    sin_lema = {int(f[0]) for f in conn.execute(
        "SELECT entidad_id FROM depuracion WHERE criterio = 'forma_sin_lema'")}
    destinos = conn.execute("SELECT lema_id, destino_lema_id FROM forma"
                            " WHERE destino_lema_id IS NOT NULL").fetchall()
    assert len(excluidos) > 50 and destinos
    assert not {d for _, d in destinos} & excluidos
    assert excluidos - {o for o, _ in destinos} == sin_lema


def test_en_español_las_etiquetas_no_deciden(base):
    glosa = {**_forma("Imperativo de abstener.", "abstener"), "tags": ["form-of", "colloquial"]}
    base.correr(("abstener", "verb", _s("Impedir.")), ("abstén", "verb", glosa))
    assert base.marcas("abstén") == EXCLUIDA
