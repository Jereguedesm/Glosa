import json
import re

import pytest

from glosa import combinador, config, db, stages
from glosa.ingest import kaikki
from glosa.modelo import Modelo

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


class _Modelo:
    nombre = "falso"
    cfg = Modelo().cfg


class _Servidor:
    """Contesta con la opción que contenga alguna de las palabras; si no hay, Z (o N)."""

    def __init__(self, *palabras):
        self.palabras, self.textos = palabras, []

    def letra(self, texto, letras):
        self.textos.append(texto)
        if letras == "SN":
            return {"S": 1.0} if any(p in texto for p in self.palabras) else {"N": 1.0}
        opciones = re.findall(r"^([A-Y])\. (.*)$", texto, re.M)
        return {next((n for n, o in opciones if any(p in o for p in self.palabras)), "Z"): 1.0}

    def repartir(self, f, cosas):
        return [f(c) for c in cosas]

    def vectores(self, textos):
        return [[1.0, 0.0] for _ in textos]

    def puntajes(self, consultas):
        return [[0.0] * len(opciones) for _, opciones in consultas]

    def cerrar(self):
        pass


def _senales(conn, version=None):
    etapa = stages.obtener("senales")
    etapa.modelo, etapa.version = _Modelo, version or etapa.version
    etapa.servidores = dict.fromkeys(("vectores", "vectores_2", "reordenador"), _Servidor())
    assert stages.ejecutar(conn, etapa).errores == 0


def _equivalencias(conn, servidor, version=None):
    etapa = stages.obtener("modelo_equivalencias")
    etapa.modelo, etapa.servidor, etapa.version = _Modelo, servidor, version or etapa.version
    return stages.ejecutar(conn, etapa)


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


def test_equivalencias(bilingue, tmp_path, monkeypatch):
    directa = ("Planta de bulbo comestible.", "A plant with an edible bulb.", "directa", None,
               "heuristica", "confirmada")
    assert _traducciones(bilingue) == [directa]
    # Sin señales no hay nada para el modelo.
    assert _equivalencias(bilingue, _Servidor()).procesadas == 0
    _senales(bilingue)
    monkeypatch.setitem(combinador.cargar()["umbrales"], "sin_modelo", 1.0)
    servidor = _Servidor("Borde", "Empresa", "edge", "institution")
    assert _equivalencias(bilingue, servidor).errores == 0
    # Primero el par más frecuente (orilla).
    assert "«orilla»" in servidor.textos[0]
    assert "The edge of a river." in servidor.textos[0] and "institution" not in servidor.textos[0]
    assert any("B. Asiento largo" in t for t in servidor.textos)
    assert _traducciones(bilingue)[1:] == [
        ("The edge of a river.", "Borde de un río.", "directa", None, "modelo", "confirmada"),
        ("An institution that holds money.", "Empresa que guarda y presta dinero.", "directa",
         None, "modelo", "confirmada")]
    assert all(0.45 < f[0] <= 1 for f in bilingue.execute(
        "SELECT seguridad FROM traduccion WHERE origen = 'modelo'"))
    # Repetir da lo mismo; lo poco seguro se retiene, sin borrar lo anterior.
    _equivalencias(bilingue, servidor, "otra")
    assert [f[-1] for f in _traducciones(bilingue)] == ["confirmada"] * 3
    with monkeypatch.context() as m:
        m.setitem(combinador.cargar()["umbrales"], "publicar", 1.1)
        _equivalencias(bilingue, servidor, "retener")
    assert [f[-1] for f in _traducciones(bilingue)] == ["confirmada", "rechazada", "rechazada"]
    assert bilingue.execute("SELECT COUNT(*) FROM generacion WHERE motivo_rechazo = 'seguridad_baja'"
                            ).fetchone()[0] == 2
    # Reprocesar corrige: lo que ya no corresponde queda rechazado.
    _equivalencias(bilingue, _Servidor("Borde", "edge"), "corregida")
    assert [f[-1] for f in _traducciones(bilingue)] == ["confirmada", "confirmada", "rechazada"]
    assert not bilingue.execute("PRAGMA foreign_key_check").fetchall()

    from glosa.export import jsonl
    jsonl.exportar(bilingue, tmp_path / "s.jsonl")
    salida = {e["lema"]: e for e in map(json.loads, open(tmp_path / "s.jsonl", encoding="utf-8"))}
    assert [e["destino_lema"] for e in salida["orilla"]["equivalencias"]] == ["bank"]   # al revés


def test_servidor_caido_no_marca_los_pares(bilingue, monkeypatch):
    _senales(bilingue)
    monkeypatch.setitem(combinador.cargar()["umbrales"], "sin_modelo", 1.0)
    servidor, cerrado = _Servidor(), []

    def caido(texto, letras):
        raise stages.Detener("se cayó")
    servidor.letra, servidor.cerrar = caido, lambda: cerrado.append(1)
    with pytest.raises(stages.Detener):
        _equivalencias(bilingue, servidor)
    assert cerrado
    assert not bilingue.execute("SELECT 1 FROM etapa_estado WHERE etapa = 'modelo_equivalencias'").fetchall()
    servidor.letra = lambda texto, letras: 1 / 0        # falla de la entrada: se anota y sigue
    assert _equivalencias(bilingue, servidor).errores == 2


def test_traducciones_a_otros_idiomas(conn, tmp_path):
    from glosa.ingest import otras

    def t(*pares):
        return [{"word": w, "lang_code": i, "sense": "river edge"} for i, w in pares]
    _ingerir(conn, tmp_path, "es", [
        {"word": "banco", "pos": "noun", "senses": BANCO},
        {"word": "orilla", "pos": "noun", "senses": [{"glosses": ["Borde de un río."]}],
         "translations": [{"word": "rive", "lang_code": "fr"}, {"word": "bank", "lang_code": "en"}]}])
    _ingerir(conn, tmp_path, "en", [
        {"word": "bank", "pos": "noun", "senses": [{"glosses": ["An institution."]},
                                                   {"glosses": ["The edge of a river."]}],
         "translations": t(("es", "orilla"), ("fr", "rive"))},
        {"word": "suelta", "pos": "noun", "senses": [{"glosses": ["Nothing."]}],
         "translations": t(("fr", "rien"))}])
    _correr(conn, "normalizacion", "pares", "acepciones")
    for _ in range(2):
        for idioma in ("es", "en"):
            assert otras.ingerir(conn, tmp_path / f"volcado-{idioma}.jsonl") == 1
    assert [json.loads(f[0]) for f in conn.execute("SELECT datos FROM entrada_traducciones ORDER BY entrada_id")
            ] == [{"": {"fr": ["rive"], "en": ["bank"]}}, {"river edge": {"es": ["orilla"], "fr": ["rive"]}}]
    _senales(conn)
    datos = json.loads(conn.execute("SELECT datos FROM senal_par").fetchone()[0])
    assert len(datos["s"]) == len(datos["o"]) * len(datos["d"])
    # Comparten la palabra francesa y la vuelta nombra al origen.
    assert any(s["pivote"] == s["reciproca"] == s["categoria"] == 1
               for s in (dict(zip(combinador.SENALES, f)) for f in datos["s"]))
    ajeno = tmp_path / "ajeno.jsonl"
    ajeno.write_text("{}", encoding="utf-8")
    with pytest.raises(kaikki.IngestaError):
        otras.ingerir(conn, ajeno)


def test_pesos_de_un_modelo_de_ollama(tmp_path):
    from glosa.servidor import pesos

    m = tmp_path / "manifests/registry.ollama.ai/library/chico/latest"
    m.parent.mkdir(parents=True)
    m.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model",
                                         "digest": "sha256:ab"}]}), encoding="utf-8")
    assert pesos("chico", tmp_path) == tmp_path / "blobs/sha256-ab"
    with pytest.raises(stages.Detener):
        pesos("hf.co/x/otro:Q8", tmp_path)
