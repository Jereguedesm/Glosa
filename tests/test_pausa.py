import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from glosa import cli, control, db, modelo, stages, temperatura


@pytest.fixture
def ollama(monkeypatch, tmp_path):
    """Servidor falso con la forma de Ollama; `demora` simula al modelo pensando."""
    class Falso(BaseHTTPRequestHandler):
        demora, pedidos, descargas, falla = 0.0, 0, 0, None

        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/generate":
                Falso.descargas += cuerpo["keep_alive"] == 0
                r = {}
            else:
                Falso.pedidos += 1
                time.sleep(Falso.demora)
                r = {"message": {"content": json.dumps(
                    {"ejemplo": "Todos los días hay que correr un poco más."})}}
            datos = json.dumps(r).encode()
            self.send_response(Falso.falla or 200)
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def log_message(self, *a):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    ruta = tmp_path / "modelo.yaml"
    ruta.write_text(modelo.CONFIG_POR_DEFECTO.read_text(encoding="utf-8").replace(
        ":11434", f":{servidor.server_port}"), encoding="utf-8")
    monkeypatch.setattr(modelo, "CONFIG_POR_DEFECTO", ruta)
    monkeypatch.setattr(temperatura, "leer", lambda: (50.0, "NVML"))      # sin tocar la placa real
    Falso.config = ruta
    yield Falso
    servidor.shutdown()


@pytest.fixture
def verbos(con_datos, tmp_path):
    for _ in range(12):
        con_datos.agregar("correr", "Ir deprisa.", pos="VERB")
    con_datos.agregar("casa", "Edificio.", pos="NOUN")
    return tmp_path / "glosa.db"


def _hechas(base):
    c = db.conectar(base)
    try:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        n = [c.execute(q).fetchone()[0] for q in (
            "SELECT COUNT(*) FROM etapa_estado", "SELECT COUNT(*) FROM ejemplo",
            "SELECT COUNT(DISTINCT entidad_id) FROM generacion", "SELECT COUNT(*) FROM generacion")]
        assert len(set(n)) == 1, n      # nada a medias ni repetido
        return n[0]
    finally:
        c.close()


def _correr(base, *args):
    return cli.main(["--db", str(base), *args])


def test_solo_verbos_y_descarga_el_modelo_al_terminar(verbos, ollama):
    assert _correr(verbos, "run", "--etapa", "modelo_ejemplos", "--sin-respaldo") == 0
    assert _hechas(verbos) == 12
    assert ollama.descargas == 1


def test_pausar_y_reanudar(verbos, ollama, capsys, monkeypatch):
    monkeypatch.setattr(cli, "CARPETA_RESPALDO", verbos.parent / "respaldos")
    ollama.demora = 0.1
    hilo = threading.Thread(target=_correr, args=(verbos, "reanudar"))
    hilo.start()
    while ollama.pedidos < 4:
        time.sleep(0.01)
    assert _correr(verbos, "run", "--etapa", "modelo_ejemplos") == 2     # una sola a la vez
    assert _correr(verbos, "pausar") == 0
    hilo.join(10)
    parcial = _hechas(verbos)
    assert 3 <= parcial < 12
    assert not (verbos.parent / "respaldos").exists()       # la pausa no espera un respaldo
    assert _correr(verbos, "avance") == 0
    assert f"{parcial}/12" in capsys.readouterr().out

    antes = ollama.pedidos
    assert _correr(verbos, "reanudar") == 0
    assert _hechas(verbos) == 12
    assert ollama.pedidos - antes == 12 - parcial           # no rehace nada


def test_matar_el_proceso_no_pierde_ni_rompe_nada(verbos, ollama):
    ollama.demora = 0.05
    codigo = ("import sys; from pathlib import Path; from glosa import cli, modelo;"
              "modelo.CONFIG_POR_DEFECTO = Path(sys.argv[1]);"
              "cli.main(['--db', sys.argv[2], 'run', '--etapa', 'modelo_ejemplos', '--sin-respaldo'])")
    p = subprocess.Popen([sys.executable, "-c", codigo, str(ollama.config), str(verbos)],
                         env={**os.environ, "GLOSA_RAIZ": str(db.RAIZ)})
    while ollama.pedidos < 5:
        time.sleep(0.01)
    p.kill()
    p.wait()
    parcial = _hechas(verbos)
    assert 4 <= parcial < 12
    assert not control.corriendo(verbos)
    antes = ollama.pedidos
    assert _correr(verbos, "run", "--etapa", "modelo_ejemplos", "--sin-respaldo") == 0
    assert _hechas(verbos) == 12
    assert ollama.pedidos - antes == 12 - parcial


def test_ctrl_c(verbos, ollama, monkeypatch, capsys):
    original = modelo.Modelo.generar

    def generar(self, *a, **k):
        if ollama.pedidos == 3:
            raise KeyboardInterrupt
        return original(self, *a, **k)
    monkeypatch.setattr(modelo.Modelo, "generar", generar)
    assert _correr(verbos, "run", "--etapa", "modelo_ejemplos") == 0
    assert "Pausado" in capsys.readouterr().out
    assert _hechas(verbos) == 3
    assert ollama.descargas == 1


def test_ollama_caido_no_marca_errores(verbos, ollama):
    ollama.falla = 500
    assert _correr(verbos, "run", "--etapa", "modelo_ejemplos") == 3
    assert _hechas(verbos) == 0


def test_la_base_no_queda_bloqueada_mientras_el_modelo_piensa(verbos, ollama):
    ollama.demora = 1
    hilo = threading.Thread(target=_correr, args=(verbos, "run", "--etapa", "modelo_ejemplos",
                                                  "--limite", "1", "--sin-respaldo"))
    hilo.start()
    while ollama.pedidos < 1:
        time.sleep(0.01)
    otra = db.conectar(verbos)
    otra.execute("PRAGMA busy_timeout = 0")
    with db.transaccion(otra):
        pass
    otra.close()
    hilo.join(10)


def test_reprocesar_no_duplica_ejemplos(verbos, ollama, monkeypatch):
    args = ("run", "--etapa", "modelo_ejemplos", "--sin-respaldo")
    _correr(verbos, *args)
    monkeypatch.setattr(stages.REGISTRO["modelo_ejemplos"], "version", "x")
    _correr(verbos, *args)
    c = db.conectar(verbos)
    assert c.execute("SELECT COUNT(*) FROM ejemplo").fetchone()[0] == 12
    c.close()
