import subprocess
import threading
import time

import pytest

from glosa import control, temperatura
from test_pausa import _correr, _hechas, ollama, verbos  # noqa: F401 - fixtures

ARGS = ("run", "--etapa", "modelo_ejemplos", "--sin-respaldo")


@pytest.fixture
def placa(ollama, monkeypatch):  # noqa: F811
    """Placa simulada: `grados` se cambia desde el test."""
    ollama.config.write_text(ollama.config.read_text(encoding="utf-8").replace(
        "cada: 30", "cada: 0.02").replace("reposo: 60", "reposo: 0"), encoding="utf-8")
    estado = {"grados": 60.0, "medio": "NVML"}
    monkeypatch.setattr(temperatura, "leer", lambda: (estado["grados"], estado["medio"]))
    ollama.demora = 0.05
    return estado


def _esperar(condicion, limite=10):
    hasta = time.monotonic() + limite
    while not condicion():
        assert time.monotonic() < hasta
        time.sleep(0.01)


def _en_espera(base):
    pausas = temperatura.registro(base)["pausas"]
    return bool(pausas) and pausas[-1]["hasta"] is None


def test_espera_al_calentarse_y_sigue_sola(verbos, ollama, placa, capsys):  # noqa: F811
    hilo = threading.Thread(target=_correr, args=(verbos, *ARGS), daemon=True)
    hilo.start()
    _esperar(lambda: ollama.pedidos >= 3)
    placa["grados"] = 85.0
    _esperar(lambda: _en_espera(verbos))
    pedidos = ollama.pedidos
    placa["grados"] = 71.0              # más fría, pero todavía no llegó a 70
    time.sleep(0.3)
    assert ollama.pedidos == pedidos < 12
    assert _correr(verbos, "avance") == 0
    assert "se está enfriando" in capsys.readouterr().out
    placa["grados"] = 70.0
    hilo.join(10)
    assert _hechas(verbos) == 12 == ollama.pedidos       # nada perdido ni rehecho
    reg = temperatura.registro(verbos)
    assert reg["maxima"] == 85.0 and len(reg["pausas"]) == 1 and reg["pausas"][0]["hasta"]
    _correr(verbos, "avance")
    assert "máxima 85 °C" in (salida := capsys.readouterr().out) and "1 pausas" in salida


def test_84_grados_no_frena(verbos, placa):  # noqa: F811
    placa["grados"] = 84.9
    assert _correr(verbos, *ARGS) == 0
    assert _hechas(verbos) == 12 and not temperatura.registro(verbos)["pausas"]


def test_la_pausa_manual_manda(verbos, ollama, placa):  # noqa: F811
    placa["grados"] = 90.0
    hilo = threading.Thread(target=_correr, args=(verbos, *ARGS), daemon=True)
    hilo.start()
    _esperar(lambda: _en_espera(verbos))
    assert _correr(verbos, "pausar") == 0
    hilo.join(10)
    placa["grados"] = 40.0
    time.sleep(0.2)
    assert not control.corriendo(verbos) and control.pausa_pedida(verbos)
    assert ollama.pedidos == 0


def test_sin_sensor_no_se_cuelga(verbos, ollama, placa, capsys, monkeypatch):  # noqa: F811
    placa["grados"] = None
    assert _correr(verbos, *ARGS, "--limite", "6") == 0
    assert capsys.readouterr().out.count("no se puede leer") == 1
    # Se cae con la placa caliente: espera un rato y sigue.
    monkeypatch.setattr(temperatura, "SIN_LECTURA", 0.2)
    lecturas = iter([90.0])
    monkeypatch.setattr(temperatura, "leer", lambda: (next(lecturas, None), "nvidia-smi"))
    assert _correr(verbos, *ARGS) == 0
    assert _hechas(verbos) == 12


def test_lectura_de_nvidia_smi(monkeypatch):
    def con(salida="", codigo=0, error=None):
        def run(*a, **k):
            if error:
                raise error
            return subprocess.CompletedProcess(a, codigo, salida, "")
        monkeypatch.setattr(subprocess, "run", run)
        return temperatura.leer_smi()
    assert con("69.94\n") == 69.94
    assert con("61\n84\n") == 84
    assert con("[N/A]\n") is None
    assert con("") is None
    assert con("50", codigo=9) is None
    assert con(error=FileNotFoundError()) is None
    assert con(error=subprocess.TimeoutExpired("nvidia-smi", 10)) is None


def test_registro_roto_no_frena_nada(verbos, placa):  # noqa: F811
    temperatura._archivo(verbos).write_text("{a medio escr", encoding="utf-8")
    assert _correr(verbos, *ARGS) == 0
    assert temperatura.registro(verbos)["maxima"] == 60.0


def test_limites_al_reves(tmp_path):
    with pytest.raises(ValueError):
        temperatura.Vigilante(tmp_path / "x.db", {"pausa": 70, "reanuda": 85, "cada": 1, "reposo": 0})


def test_descansa_un_minimo_aunque_el_sensor_baje_enseguida(tmp_path):
    lecturas = iter([86.0])
    v = temperatura.Vigilante(tmp_path / "x.db", {"pausa": 85, "reanuda": 70, "cada": 0.01,
                                                  "reposo": 0.5}, leer=lambda: (next(lecturas, 60.0), "NVML"))
    inicio = time.monotonic()
    v.esperar_si_hace_falta()
    assert 0.5 <= time.monotonic() - inicio < 3


def test_si_falla_nvml_usa_nvidia_smi(monkeypatch):
    class Rota:
        def leer(self):
            raise OSError("se reinició el driver")
    monkeypatch.setattr(temperatura, "leer_smi", lambda: 71.5)
    monkeypatch.setattr(temperatura, "_nvml", Rota())            # falla en una lectura
    assert temperatura.leer() == (71.5, "nvidia-smi")

    def no_inicia():
        raise OSError("no está la biblioteca")
    monkeypatch.setattr(temperatura, "_Nvml", no_inicia)         # falla al iniciar
    assert temperatura.leer() == (71.5, "nvidia-smi")

    class Sana:
        def leer(self):
            return 70.0
    monkeypatch.setattr(temperatura, "_Nvml", Sana)              # y se recupera sola
    assert temperatura.leer() == (70.0, "NVML")


def test_la_falla_de_nvml_queda_registrada(verbos, placa, capsys):  # noqa: F811
    placa["medio"] = "nvidia-smi"
    assert _correr(verbos, *ARGS) == 0
    assert capsys.readouterr().out.count("NVML no responde") == 1
    assert temperatura.registro(verbos)["nvml_fallo_en"]


def test_guarda_aunque_lo_esten_leyendo(tmp_path):
    base = tmp_path / "x.db"
    v = temperatura.Vigilante(base, {"pausa": 85, "reanuda": 70, "cada": 1, "reposo": 0},
                              leer=lambda: (60.0, "NVML"))
    v._guardar()
    lector = open(temperatura._archivo(base), encoding="utf-8")
    threading.Timer(0.3, lector.close).start()
    v.registro["maxima"] = 77.0
    v._guardar()
    assert temperatura.registro(base)["maxima"] == 77.0
