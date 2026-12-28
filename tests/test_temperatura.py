import subprocess
import threading
import time

import pytest

from glosa import cli, control, temperatura
from test_pausa import _correr, _hechas, ollama, verbos  # noqa: F401 - fixtures

LIMITES = {"pausa": 80, "reanuda": 60, "reposo": 0, "cada": 0.01,
           "demora_maxima": 0.10, "reanuda_si_demora": 70}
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
    placa["grados"] = 80.0
    _esperar(lambda: _en_espera(verbos))
    pedidos = ollama.pedidos
    placa["grados"] = 61.0              # más fría, pero todavía no llegó a 60
    time.sleep(0.3)
    assert ollama.pedidos == pedidos < 12
    assert _correr(verbos, "avance") == 0
    assert "se está enfriando" in capsys.readouterr().out
    placa["grados"] = 60.0
    hilo.join(10)
    assert _hechas(verbos) == 12 == ollama.pedidos       # nada perdido ni rehecho
    reg = temperatura.registro(verbos)
    assert reg["maxima"] == 80.0 and len(reg["pausas"]) == 1 and reg["pausas"][0]["hasta"]
    _correr(verbos, "avance")
    assert "máxima 80 °C" in (salida := capsys.readouterr().out) and "1 pausas" in salida


def test_79_grados_no_frena(verbos, placa):  # noqa: F811
    placa["grados"] = 79.9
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
        temperatura.Vigilante(tmp_path / "x.db", LIMITES | {"reanuda": 85})


def test_descansa_un_minimo_aunque_el_sensor_baje_enseguida(tmp_path):
    lecturas = iter([86.0])
    v = temperatura.Vigilante(tmp_path / "x.db", LIMITES | {"reposo": 0.5}, leer=lambda: (next(lecturas, 60.0), "NVML"))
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
    v = temperatura.Vigilante(base, LIMITES,
                              leer=lambda: (60.0, "NVML"))
    v._guardar()
    lector = open(temperatura._archivo(base), encoding="utf-8")
    threading.Timer(0.3, lector.close).start()
    v.registro["maxima"] = 77.0
    v._guardar()
    assert temperatura.registro(base)["maxima"] == 77.0


def _vigilante(base, lecturas, **cambios):
    it = iter(lecturas)
    avisos = []
    v = temperatura.Vigilante(base, LIMITES | cambios, leer=lambda: (next(it), "NVML"),
                              avisar=avisos.append)
    return v, avisos


def test_si_las_esperas_pasan_el_10_por_ciento_sigue_a_70(tmp_path, monkeypatch, capsys):
    base = tmp_path / "x.db"
    # 361 s de espera acumulada con menos de una hora de trabajo: pasa el 10 %.
    v, avisos = _vigilante(base, [82.0, 69.0])
    v.cuenta.update(trabajo=1000.0, espera=361.0)
    v.esperar_si_hace_falta()               # con el límite de 60 pediría otra lectura
    assert v.reanuda == 70 and any("70 °C" in a for a in avisos)
    cambio = temperatura.registro(base)["limites"]["cambio_en"]
    assert cambio

    # Queda para las corridas siguientes, y no vuelve atrás aunque la demora baje.
    v, avisos = _vigilante(base, [82.0, 69.0])
    v.cuenta.update(trabajo=1e6)
    v.esperar_si_hace_falta()
    assert v.reanuda == 70 and not any("10%" in a for a in avisos)
    assert temperatura.registro(base)["limites"]["cambio_en"] == cambio

    # Con otros límites en la configuración, la cuenta empieza de nuevo.
    v, _ = _vigilante(base, [], pausa=82)
    assert v.reanuda == 60 and v.cuenta["espera"] == 0


def test_por_debajo_del_10_por_ciento_sigue_a_60(tmp_path):
    v, _ = _vigilante(tmp_path / "x.db", [82.0, 69.0, 60.0])
    v.cuenta.update(trabajo=36000.0, espera=3500.0)     # 9,7 % en 10 h
    v.esperar_si_hace_falta()
    assert v.reanuda == 60 and v.cuenta["cambio_en"] is None


def test_cuenta_trabajo_y_espera(tmp_path, monkeypatch):
    reloj = [1000.0]
    monkeypatch.setattr(temperatura.time, "monotonic", lambda: reloj[0])
    monkeypatch.setattr(temperatura.time, "sleep", lambda s: reloj.__setitem__(0, reloj[0] + s))
    v, _ = _vigilante(tmp_path / "x.db", [50.0, 81.0, 65.0, 60.0], cada=30, reposo=60)
    v.esperar_si_hace_falta()
    reloj[0] += 40
    v.esperar_si_hace_falta()
    assert v.cuenta["trabajo"] == 40 and 60 <= v.cuenta["espera"] <= 62


def test_descansa_entre_etapas_del_modelo(verbos, ollama, placa, monkeypatch, capsys):  # noqa: F811
    from glosa import stages
    primera = stages.REGISTRO["modelo_ejemplos"]
    segunda = type("Otra", (primera,), {"nombre": "modelo_otra"})
    monkeypatch.setattr(stages, "ORDEN", [primera, segunda])
    monkeypatch.setattr(cli, "CARPETA_RESPALDO", verbos.parent / "respaldos")
    ollama.demora, placa["grados"] = 0, 72.0
    hilo = threading.Thread(target=_correr, args=(verbos, "reanudar"), daemon=True)
    hilo.start()
    _esperar(lambda: _en_espera(verbos))
    assert ollama.pedidos == 12                 # terminó la primera y no empezó la otra
    placa["grados"] = 60.0
    hilo.join(10)
    assert not hilo.is_alive() and ollama.pedidos == 24
    reg = temperatura.registro(verbos)
    assert [p["entre_etapas"] for p in reg["pausas"]] == [True] and reg["pausas"][0]["hasta"]
    assert reg["limites"]["espera"] == 0
    capsys.readouterr()
    _correr(verbos, "avance")
    salida = capsys.readouterr().out
    assert "descanso entre etapas" in salida and "0 pausas por temperatura" in salida
    _correr(verbos, "reanudar")                 # sin nada pendiente no descansa de nuevo
    assert len(temperatura.registro(verbos)["pausas"]) == 1


def test_el_descanso_entre_etapas_tiene_tope(tmp_path, monkeypatch):
    monkeypatch.setattr(temperatura, "TOPE_ENTRE_ETAPAS", 0.1)
    v = temperatura.Vigilante(tmp_path / "x.db", LIMITES, leer=lambda: (72.0, "NVML"))
    v.descansar_entre_etapas()
    assert v.registro["pausas"][0]["hasta"]
