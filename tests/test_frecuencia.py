import json

import pytest

from glosa import cli, config, db, stages
from glosa.export import jsonl
from glosa.ingest import frecuencia
from glosa.ingest.kaikki import IngestaError


@pytest.fixture
def lista(tmp_path):
    ruta = tmp_path / "es.txt"
    ruta.write_text("correr 500\ncorrió 300\nCasa 199\nraro 1\nlínea mala\n", encoding="utf-8")
    return ruta


@pytest.fixture
def base(con_datos):
    ids = {f: con_datos.agregar(f, "Algo.", pos=p) for f, p in (
        ("correr", "VERB"), ("casa", "NOUN"), ("raro", "ADJ"), ("jagüel", "NOUN"),
        ("casa de campo", "NOUN"))}
    conn = con_datos
    with db.transaccion(conn):
        verbo = conn.execute("SELECT id FROM lema WHERE forma = 'correr'").fetchone()[0]
        forma = conn.execute("INSERT INTO lema (forma, idioma, pos) VALUES ('corrió', 'es', 'VERB')"
                             " RETURNING id").fetchone()[0]
        conn.execute("INSERT INTO forma VALUES (?, 'flexion', 'correr', ?)", (forma, verbo))
        conn.execute("INSERT INTO depuracion (entidad, entidad_id, criterio, efecto, etapa,"
                     " version_etapa) VALUES ('lema', ?, 'forma_flexionada', 'excluir', 'x', '1')",
                     (str(forma),))
        conn.execute("INSERT INTO etapa_estado (etapa, entidad_id, version, estado)"
                     " VALUES ('normalizacion', '1', '2', 'hecho')")
    conn.ids = ids
    return conn


def _datos(conn):
    return {f[0]: (f[1], round(f[2])) for f in conn.execute(
        "SELECT l.forma, f.rango, f.por_millon FROM frecuencia f JOIN lema l ON l.id = f.lema_id")}


def test_suma_las_formas_y_es_idempotente(base, lista):
    esperado = {"correr": (1, 800_000), "casa": (2, 199_000), "raro": (3, 1_000)}
    for _ in range(2):
        assert frecuencia.ingerir(base, lista, "es", config.cargar()) == 3
        assert _datos(base) == esperado
    assert base.execute("SELECT COUNT(*) FROM fuente").fetchone()[0] == 1


def test_cortes_y_export(base, lista, tmp_path):
    frecuencia.ingerir(base, lista, "es", config.cargar())
    por_idioma = {c[0]: c[1:] for c in frecuencia.cortes(base, [1, 6.5, 8])}
    assert por_idioma["es"] == (4, 1, [3, 2, 2])
    salida = tmp_path / "x.jsonl"
    jsonl.exportar(base, salida, "completo", zipf_minimo=6.5)
    assert {json.loads(x)["lema"] for x in salida.read_text(encoding="utf-8").splitlines()} == {
        "correr", "casa", "casa de campo"}


def test_pide_normalizar_antes(con_datos, lista):
    con_datos.agregar("casa", "Algo.")
    with pytest.raises(IngestaError, match="normalizacion"):
        frecuencia.ingerir(con_datos, lista, "es", config.cargar())
    assert "frecuencia" not in stages.REGISTRO
    assert cli.FUENTES[1] == "frecuencia"
