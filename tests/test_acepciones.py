import json

import pytest

from glosa import config, db, stages
from glosa.ingest import kaikki

CFG = config.cargar()


def _ingerir(conn, tmp_path, idioma, entradas, nombre="volcado"):
    ruta = tmp_path / f"{nombre}-{idioma}.jsonl"
    ruta.write_text("".join(json.dumps({"lang_code": idioma, **e}) + "\n" for e in entradas),
                    encoding="utf-8")
    kaikki.ingerir(conn, ruta, idioma, cfg=CFG)


def _correr(conn, *nombres, modelo=None, version=None):
    for nombre in nombres:
        etapa = stages.obtener(nombre)
        etapa.cfg, etapa.modelo = CFG, modelo
        if version:
            etapa.version = version
        assert stages.ejecutar(conn, etapa).errores == 0, [
            tuple(f) for f in conn.execute("SELECT * FROM etapa_estado WHERE estado = 'error'")]


BANCO = [{"glosses": ["Empresa que guarda y presta dinero."], "sense_index": "1", "tags": ["colloquial"],
          "examples": [{"text": "Fui al banco."}]},
         {"glosses": ["Asiento largo para varias personas."], "sense_index": "2"}]


def _acepciones(conn):
    return {f[1]: f[0] for f in conn.execute("SELECT id, definicion FROM acepcion")}


def test_ids_fijos_marcas_y_ejemplos(conn, tmp_path):
    _ingerir(conn, tmp_path, "es", [{"word": "banco", "pos": "noun", "senses": BANCO},
                                    {"word": "vacía", "pos": "noun", "senses": [{"tags": ["no-gloss"]}]}])
    _correr(conn, "normalizacion", "registro", "acepciones")
    antes = _acepciones(conn)
    assert len(antes) == 3
    dinero = antes["Empresa que guarda y presta dinero."]
    assert [tuple(f) for f in conn.execute("SELECT acepcion_id, valor FROM marca")] == [(dinero, "coloquial")]
    assert [f[0] for f in conn.execute("SELECT entidad_id FROM depuracion WHERE criterio = 'sin_definicion'")
            ] == [antes[None]]
    _correr(conn, "acepciones", version="otra")
    assert _acepciones(conn) == antes
    assert conn.execute("SELECT COUNT(*) FROM ejemplo").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM id_emitido").fetchone()[0] == 3


def test_volcado_nuevo_no_renumera(conn, tmp_path):
    _ingerir(conn, tmp_path, "es", [{"word": "banco", "pos": "noun", "senses": BANCO}])
    _correr(conn, "normalizacion", "acepciones")
    antes = _acepciones(conn)
    nuevas = [{"glosses": ["Conjunto de peces."]},                                      # nueva y primera
              {"glosses": ["Asiento largo, para varias personas."]},                    # retocada
              {"glosses": ["Empresa que guarda dinero y da créditos a la gente."]}]     # muy cambiada
    _ingerir(conn, tmp_path, "es", [{"word": "banco", "pos": "noun", "senses": nuevas}], "nuevo")
    _correr(conn, "normalizacion", "acepciones", version="otra")
    ahora = _acepciones(conn)
    assert ahora["Asiento largo, para varias personas."] == antes["Asiento largo para varias personas."]
    # Dudosa: ID nuevo, marcada; la vieja no se toca.
    assert ahora["Empresa que guarda y presta dinero."] == antes["Empresa que guarda y presta dinero."]
    assert [f[0] for f in conn.execute("SELECT entidad_id FROM depuracion WHERE criterio ="
            " 'posible_misma_acepcion'")] == [ahora["Empresa que guarda dinero y da créditos a la gente."]]
    assert len(set(ahora.values())) == 4


def test_pronominal_se_enlaza_a_su_verbo_sin_definicion(conn, tmp_path):
    _ingerir(conn, tmp_path, "es", [
        {"word": "equipar", "pos": "verb", "senses": [{"tags": ["no-gloss"]}]},
        {"word": "equiparse", "pos": "verb", "senses": [{"glosses": ["Equipar (uso pronominal de ...)"]}]}])
    _correr(conn, "normalizacion", "acepciones", "circulares")
    assert [tuple(f) for f in conn.execute(
        "SELECT a.definicion, l.forma FROM definicion_enlace d JOIN acepcion a ON a.id = d.acepcion_id"
        " JOIN lema l ON l.id = d.lema_id")] == [("Equipar (uso pronominal de ...)", "equipar")]
    assert conn.execute("SELECT COUNT(*) FROM depuracion WHERE criterio = 'definicion_circular'"
                        " AND efecto = 'revisar'").fetchone()[0] == 1


def test_acepcion_de_origen_por_numero_en_otra_etimologia(conn, tmp_path):
    from glosa.stages.traducciones import _numeros, acepciones_de_origen
    def ladron(n, glosas):
        return {"word": "ladrón", "pos": "noun", "etymology_number": n, "senses": [
            {"glosses": [g], "sense_index": str(i)} for i, g in enumerate(glosas, 1)]}
    _ingerir(conn, tmp_path, "es", [ladron(1, ["Que roba.", "Portillo de un río."]),
                                    ladron(2, ["Regleta, zapatilla."])])
    _correr(conn, "normalizacion", "acepciones")
    segunda = conn.execute("SELECT MAX(id) FROM entrada_origen").fetchone()[0]
    def de(sentido):
        return [d for _, d in acepciones_de_origen(conn, segunda, sentido)]
    assert de("1") == ["Regleta, zapatilla.", "Que roba."]
    assert len(de(None)) == 3
    assert _numeros("1,3") == {"1", "3"} and _numeros("2-4") == {"2", "3", "4"}


class _Falso:
    nombre = "falso"

    def __init__(self, *salidas):
        self.salidas, self.textos = list(salidas), []

    def generar(self, texto, esquema, semilla=7):
        self.textos.append(texto)
        o, d, c, r = self.salidas.pop(0)
        return {"o": o, "d": d, "r": r if c == "lexica" else c}


@pytest.fixture
def bilingue(conn, tmp_path):
    def t(*pares):
        return [{"word": w, "lang_code": "es", "sense": s} for w, s in pares]
    _ingerir(conn, tmp_path, "es", [
        {"word": "ajo", "pos": "noun", "senses": [{"glosses": ["Planta de bulbo comestible."]}],
         "translations": [{"word": "garlic", "lang_code": "en"}]},
        {"word": "banco", "pos": "noun", "senses": BANCO},
        {"word": "orilla", "pos": "noun", "senses": [{"glosses": ["Borde de un río."]}]}])
    _ingerir(conn, tmp_path, "en", [
        {"word": "garlic", "pos": "noun", "senses": [{"glosses": ["A plant with an edible bulb."]}],
         "translations": t(("ajo", "plant"))},
        {"word": "bank", "pos": "noun", "senses": [{"glosses": ["An institution that holds money."]},
                                                   {"glosses": ["The edge of a river."]}],
         "translations": t(("banco", "institution"), ("orilla", "edge of river"))}])
    _correr(conn, "normalizacion", "pares", "acepciones", "traducciones")
    with db.transaccion(conn):
        conn.execute("INSERT INTO frecuencia_combinada (lema_id, zipf, zipf_max, listas)"
                     " SELECT id, 5, 5, 1 FROM lema WHERE forma = 'orilla'")
    return conn


def _traducciones(conn):
    return [tuple(f) for f in conn.execute(
        "SELECT o.definicion, d.definicion, t.categoria, t.direccion, t.origen, t.estado FROM traduccion t"
        " JOIN acepcion o ON o.id = t.origen_id JOIN acepcion d ON d.id = t.destino_id ORDER BY t.id")]


def test_equivalencias(bilingue, tmp_path):
    directa = ("Planta de bulbo comestible.", "A plant with an edible bulb.", "directa", None,
               "heuristica", "confirmada")
    assert _traducciones(bilingue) == [directa]
    # Primero el par más frecuente (orilla). Una acepción que no existe se reintenta.
    falso = _Falso((1, 1, "directa", "ninguna"), (1, 9, "directa", "ninguna"),
                   (1, 1, "lexica", "mas_amplia"))
    _correr(bilingue, "modelo_equivalencias", modelo=falso)
    assert "«orilla»" in falso.textos[0]
    assert "The edge of a river." in falso.textos[0] and "institution" not in falso.textos[0]
    assert "2. Asiento largo" in falso.textos[1]
    assert _traducciones(bilingue)[1:] == [
        ("The edge of a river.", "Borde de un río.", "directa", None, "modelo", "confirmada"),
        ("An institution that holds money.", "Empresa que guarda y presta dinero.", "lexica",
         "mas_amplia", "modelo", "confirmada")]
    # Reprocesar corrige: lo que ya no corresponde queda rechazado, no se borra.
    _correr(bilingue, "modelo_equivalencias", version="otra", modelo=_Falso(
        (1, 1, "directa", "ninguna"), (1, 0, "no_corresponde", "ninguna")))
    assert [f[-1] for f in _traducciones(bilingue)] == ["confirmada", "confirmada", "rechazada"]
    assert not bilingue.execute("PRAGMA foreign_key_check").fetchall()

    from glosa.export import jsonl
    jsonl.exportar(bilingue, tmp_path / "s.jsonl")
    salida = {e["lema"]: e for e in map(json.loads, open(tmp_path / "s.jsonl", encoding="utf-8"))}
    assert [e["destino_lema"] for e in salida["orilla"]["equivalencias"]] == ["bank"]   # al revés
