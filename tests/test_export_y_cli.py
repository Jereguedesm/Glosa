from __future__ import annotations

import json

from glosa import cli, db
from glosa.export import jsonl
from glosa.ingest.pos import a_upos


def test_export_niveles(con_datos, tmp_path):
    conn = con_datos
    buena = conn.agregar("verde", "Del color de la hierba.")
    mala = conn.agregar("verdes", "Plural de verde.")
    with db.transaccion(conn):
        conn.execute(
            "INSERT INTO depuracion (entidad, entidad_id, criterio, efecto, etapa, version_etapa)"
            " VALUES ('acepcion', ?, 'forma_flexionada', 'excluir', 'depuracion', '1')", (mala,))
    completo = tmp_path / "c.jsonl"
    curado = tmp_path / "k.jsonl"
    assert jsonl.exportar(conn, completo, "completo") == 2
    assert jsonl.exportar(conn, curado, "curado") == 1
    filas = [json.loads(l) for l in curado.read_text(encoding="utf-8").splitlines()]
    assert filas[0]["id"] == buena
    todas = [json.loads(l) for l in completo.read_text(encoding="utf-8").splitlines()]
    marcada = next(f for f in todas if f["id"] == mala)
    assert marcada["depuracion"][0]["criterio"] == "forma_flexionada"


def test_cli_init_status_run(tmp_path, capsys):
    base = str(tmp_path / "g.db")
    assert cli.main(["--db", base, "init"]) == 0
    assert cli.main(["--db", base, "status"]) == 0
    salida = capsys.readouterr().out
    assert "circulares" in salida and "sin implementar" in salida
    assert cli.main(["--db", base, "run", "--etapa", "circulares", "--sin-respaldo"]) == 0
    assert cli.main(["--db", base, "run", "--etapa", "relaciones"]) == 2
    assert cli.main(["--db", base, "run", "--etapa", "no_existe"]) == 2


def test_cli_ingest_sin_implementar_o_sin_archivo(tmp_path):
    base = str(tmp_path / "g.db")
    for fuente in ("frecuencia", "wordnet", "kaikki"):
        r = cli.main(["--db", base, "ingest", "--fuente", fuente, "--idioma", "es",
                      "--archivo", str(tmp_path / "x.jsonl")])
        assert r == 2


def test_pos_mapeo():
    assert a_upos("noun") == ("NOUN", "palabra")
    assert a_upos("Name") == ("PROPN", "palabra")
    assert a_upos("suffix") == ("X", "afijo")
    assert a_upos("algo_raro") == ("X", "otro")
