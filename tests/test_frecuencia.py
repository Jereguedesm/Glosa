import gzip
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
        "SELECT l.forma, f.rango, f.por_millon FROM frecuencia f JOIN lema l ON l.id = f.lema_id"
        " WHERE f.lista = 'subtitulos'")}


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


def test_tres_listas_y_regla_protectora(base, lista, tmp_path):
    cfg = config.cargar()
    frecuencia.ingerir(base, lista, "es", cfg)
    wiki = tmp_path / "wiki.tsv"
    wiki.write_text("word\tcount\tarticles\ncasa\t999\t10\ncorrer\t1\t1\n", encoding="utf-8")
    assert frecuencia.ingerir(base, wiki, "es", cfg, lista="wikipedia") == 2

    libros = tmp_path / "libros"
    libros.mkdir()
    for n, lineas in enumerate((
            # Mayúsculas, años viejos, etiquetas de categoría y palabras ajenas.
            "Jagüel\t1900,900,9\t1950,30,3\t2000,20,2\njagüel\t2019,50,5\njagüel_NOUN\t2019,70,7\n",
            "corrió\t1960,100,1\nxyz\t2000,5,1\nraro\t1800,7,1\n")):
        with gzip.open(libros / f"spa-1-{n}.gz", "wt", encoding="utf-8") as f:
            f.write(lineas)
    (libros / "spa-totalcounts-1").write_text("\t1900,99999,1,1\t1950,400,1,1\t2019,600,1,1\t",
                                              encoding="utf-8")
    for _ in range(2):
        assert frecuencia.ingerir(base, libros, "es", cfg, lista="libros", trabajo=tmp_path) == 2
    datos = {f[0]: tuple(f)[1:] for f in base.execute(
        "SELECT l.forma, c.zipf_max, c.listas, c.libros_menos_subtitulos"
        " FROM frecuencia_combinada c JOIN lema l ON l.id = c.lema_id")}
    # Solo está en los libros, 100 de cada 1000 palabras: no es rara.
    assert datos["jagüel"][:2] == (8.0, 1) and datos["jagüel"][2] > 0
    assert datos["correr"][1] == 3 and datos["correr"][2] < 0
    assert datos["raro"][1] == 1
    assert dict((c[0], c[3]) for c in frecuencia.cortes(base, [7.9]))["es"] == [3]
    assert base.execute("SELECT COUNT(*) FROM fuente").fetchone()[0] == 3


def test_franja_y_perfil():
    piso = dict.fromkeys(frecuencia.LISTAS, 0.01)
    assert [frecuencia.franja(z, z) for z in (6, 4, 2.5, 1)] == [
        "muy_comun", "comun", "poco_comun", "rara"]
    assert frecuencia.franja(1.8, 2.2) == "poco_comun"      # no es rara en todas
    assert frecuencia.perfil({"libros": 10, "subtitulos": 1, "wikipedia": 1}, piso) == "escrito"
    assert frecuencia.perfil({"subtitulos": 10}, piso) == "oral"
    assert frecuencia.perfil({"wikipedia": 10, "libros": 1}, piso) == "tecnico"
    assert frecuencia.perfil({"wikipedia": 10, "libros": 9}, piso) is None
    assert frecuencia.perfil({"libros": 0.02}, piso) is None        # muy pocos casos
    assert frecuencia.perfil({"libros": 10}, {"libros": 0.01}) is None      # faltan listas
