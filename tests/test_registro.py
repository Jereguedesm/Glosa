import json

from glosa import config, stages
from glosa.ingest import kaikki
from glosa.stages.registro import cargar_marcas


def test_registro_por_acepcion(conn, tmp_path):
    ruta = tmp_path / "es.jsonl"
    ruta.write_text(json.dumps({"word": "bancar", "pos": "verb", "lang_code": "es", "senses": [
        {"glosses": ["Pagar los gastos de alguien."]},
        {"glosses": ["Apoyar a alguien."], "tags": ["colloquial", "Argentina", "informal"],
         "raw_tags": ["culto", "etiqueta desconocida"]}]}) + "\n", encoding="utf-8")
    kaikki.ingerir(conn, ruta, "es", cfg=config.cargar())
    for version in ("1", "otra"):       # reprocesar no duplica
        etapa = stages.obtener("registro")
        etapa.version = version
        assert stages.ejecutar(conn, etapa).errores == 0
        assert [tuple(f) for f in conn.execute(
            "SELECT a.definicion, m.tipo, m.valor FROM marca_candidata m"
            " JOIN acepcion_candidata a ON a.id = m.candidata_id ORDER BY m.tipo, m.valor")] == [
            ("Apoyar a alguien.", "region", "AR"),
            ("Apoyar a alguien.", "registro", "coloquial"),
            ("Apoyar a alguien.", "registro", "culto")]


def test_marcas_bien_formadas():
    marcas = cargar_marcas()
    assert {t for t, _ in marcas.values()} == {"registro", "uso", "region"}
    assert all(isinstance(e, str) for e in marcas)      # YAML no convirtió NO en False
