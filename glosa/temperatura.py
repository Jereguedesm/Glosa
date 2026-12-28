"""Corte por temperatura de la placa de video.

La propia corrida mira la temperatura entre entradas: si llega a `maxima`, espera
sin llamar al modelo hasta que baje a `reanuda`, y sigue sola. Descansa al menos
`reposo` segundos, porque el sensor cae 10 °C apenas se frena aunque el disipador
siga caliente. No usa el archivo de
pausa, así que nunca deshace una pausa manual; y durante la espera, `glosa pausar`
funciona igual que siempre.

Si las esperas suman más de `demora_maxima` del tiempo de trabajo, desde ahí alcanza
con bajar a `reanuda_si_demora`. Es un solo cambio y queda anotado; la cuenta empieza
de nuevo si se cambian los límites en la configuración.

<base>.temperatura.json guarda la máxima vista y las pausas, para `glosa avance`.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import control

# Sin lectura con la placa caliente se sigue igual pasado este tiempo: ya estuvo
# en reposo de sobra, y un sensor caído no puede dejar la corrida colgada.
SIN_LECTURA = 600
PAUSAS_GUARDADAS = 200
# Tope del descanso entre etapas: si la habitación está calurosa y la placa no llega a
# `reanuda`, se sigue igual; el corte por temperatura la cuida.
TOPE_ENTRE_ETAPAS = 900
# La demora se juzga contra una hora de trabajo como mínimo: un descanso al rato de
# arrancar no dice nada del total.
TRABAJO_MINIMO = 3600


class _Nvml:
    """NVML, la biblioteca que viene con el driver de NVIDIA: lee sin lanzar un programa."""

    def __init__(self) -> None:
        if os.name == "nt":
            sistema = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32"
            self.lib = ctypes.CDLL(str(sistema / "nvml.dll"))
        else:
            self.lib = ctypes.CDLL("libnvidia-ml.so.1")
        self._llamar("nvmlInit_v2")

    def _llamar(self, funcion: str, *args: Any) -> None:
        codigo = getattr(self.lib, funcion)(*args)
        if codigo:
            raise OSError(f"{funcion}: error {codigo} de NVML")

    def leer(self) -> float:
        n = ctypes.c_uint()
        self._llamar("nvmlDeviceGetCount_v2", ctypes.byref(n))
        grados = []
        for i in range(n.value):
            placa, t = ctypes.c_void_p(), ctypes.c_uint()
            self._llamar("nvmlDeviceGetHandleByIndex_v2", ctypes.c_uint(i), ctypes.byref(placa))
            self._llamar("nvmlDeviceGetTemperature", placa, ctypes.c_uint(0), ctypes.byref(t))
            grados.append(float(t.value))
        return max(grados)      # sin placas: ValueError


_nvml: _Nvml | None = None


def leer_nvml() -> float | None:
    global _nvml
    try:
        _nvml = _nvml or _Nvml()
        return _nvml.leer()
    except (OSError, AttributeError, ValueError):
        _nvml = None            # la próxima lectura vuelve a iniciar la biblioteca
        return None


def leer() -> tuple[float | None, str]:
    """Grados de la placa más caliente (None si no se puede saber) y con qué se leyó."""
    t = leer_nvml()
    return (t, "NVML") if t is not None else (leer_smi(), "nvidia-smi")


def leer_smi() -> float | None:
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return max(float(x) for x in r.stdout.split()) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _archivo(base: Path) -> Path:
    return base.with_name(base.name + ".temperatura.json")


def registro(base: Path) -> dict[str, Any]:
    vacio = {"maxima": None, "maxima_en": None, "nvml_fallo_en": None, "pausas": [],
             "limites": None}
    try:
        return vacio | json.loads(_archivo(base).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return vacio


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Vigilante:
    def __init__(self, base: Path, cfg: dict[str, Any], *,
                 leer: Callable[[], tuple[float | None, str]] | None = None,
                 avisar: Callable[[str], None] = lambda texto: None):
        self.base, self.avisar = base, avisar
        self.leer = leer or globals()["leer"]
        self.maxima, self.reanuda = float(cfg["pausa"]), float(cfg["reanuda"])
        if self.reanuda >= self.maxima:
            raise ValueError("gpu: 'reanuda' tiene que ser menor que 'pausa'")
        self.cada = float(cfg["cada"])
        self.reposo = float(cfg["reposo"])
        self.demora_maxima = float(cfg["demora_maxima"])
        self.relajada = float(cfg["reanuda_si_demora"])
        if not self.reanuda <= self.relajada < self.maxima:
            raise ValueError("gpu: 'reanuda_si_demora' va entre 'reanuda' y 'pausa'")
        self.registro = registro(base)
        config = {k: float(cfg[k]) for k in ("pausa", "reanuda", "reanuda_si_demora",
                                             "demora_maxima")}
        cuenta = self.registro["limites"]
        if not cuenta or cuenta["config"] != config:
            cuenta = {"config": config, "trabajo": 0.0, "espera": 0.0, "cambio_en": None}
            self.registro["limites"] = cuenta
        self.cuenta = cuenta
        if cuenta["cambio_en"]:
            self.reanuda = self.relajada
        self._marca: float | None = None    # hasta dónde se contó el tiempo
        self._proxima = 0.0
        self._sin_lectura = self._sin_nvml = False

    def _guardar(self) -> None:
        self.registro["pausas"] = self.registro["pausas"][-PAUSAS_GUARDADAS:]
        destino = _archivo(self.base)
        temporal = destino.with_name(destino.name + ".tmp")
        for _ in range(20):
            try:
                temporal.write_text(json.dumps(self.registro, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
                os.replace(temporal, destino)
                return
            except OSError:     # en Windows falla si justo lo están leyendo
                time.sleep(0.05)
        # El registro es informativo: si no se puede escribir, la corrida sigue.

    def _contar(self, que: str) -> None:
        ahora = time.monotonic()
        if self._marca is not None:     # el tope descarta, p. ej., una suspensión de la PC
            self.cuenta[que] += min(ahora - self._marca, 300)
        self._marca = ahora

    def _revisar_demora(self) -> None:
        c = self.cuenta
        if c["cambio_en"] or c["espera"] <= self.demora_maxima * max(c["trabajo"], TRABAJO_MINIMO):
            return
        c["cambio_en"], self.reanuda = _ahora(), self.relajada
        self._guardar()
        self.avisar(f"Las esperas pasaron el {self.demora_maxima:.0%} del tiempo de trabajo: "
                    f"desde ahora sigue al bajar a {self.reanuda:.0f} °C.")

    def _medir(self) -> float | None:
        t, medio = self.leer()
        self._proxima = time.monotonic() + self.cada
        if medio != "NVML" and not self._sin_nvml:
            self.registro["nvml_fallo_en"] = _ahora()
            self._guardar()
            self.avisar("Aviso: NVML no responde; la temperatura se lee con nvidia-smi.")
        self._sin_nvml = medio != "NVML"
        if t is None:
            if not self._sin_lectura:
                self.avisar("Aviso: no se puede leer la temperatura de la placa; "
                            "el corte por temperatura no está actuando.")
            self._sin_lectura = True
            return None
        self._sin_lectura = False
        if self.registro["maxima"] is None or t > self.registro["maxima"]:
            self.registro["maxima"], self.registro["maxima_en"] = t, _ahora()
            self._guardar()
        return t

    def esperar_si_hace_falta(self) -> None:
        """Vuelve enseguida, salvo con la placa caliente: ahí espera a que se enfríe
        o a que pidan una pausa."""
        if self._marca is None:
            self._marca = time.monotonic()
        if time.monotonic() < self._proxima:
            return
        self._contar("trabajo")
        t = self._medir()
        self._guardar()
        if t is None or t < self.maxima:
            return
        self._descansar(t)

    def descansar_entre_etapas(self) -> None:
        """Descanso previsto: no cuenta como demora por calor."""
        self._descansar(self._medir(), entre_etapas=True)
        self._marca = None

    def _descansar(self, t: float | None, entre_etapas: bool = False) -> None:
        pausa = {"desde": _ahora(), "temperatura": t, "hasta": None,
                 "entre_etapas": entre_etapas}
        self.registro["pausas"].append(pausa)
        self._guardar()
        self.avisar(("Descanso entre etapas. " if entre_etapas else "")
                    + (f"Placa a {t:.0f} °C: " if t is not None else "")
                    + f"en espera hasta que baje a {self.reanuda:.0f} °C.")
        inicio = ultima = time.monotonic()
        while not control.pausa_pedida(self.base):
            time.sleep(min(1.0, self.cada))
            if not entre_etapas:
                self._contar("espera")
                self._revisar_demora()
            elif time.monotonic() - inicio >= TOPE_ENTRE_ETAPAS:
                self.avisar("La placa no bajó más: la corrida sigue.")
                break
            if time.monotonic() < self._proxima:
                continue
            t = self._medir()
            if t is not None:
                ultima = time.monotonic()
            if time.monotonic() - inicio < self.reposo:
                continue
            if (t is not None and t <= self.reanuda) or time.monotonic() - ultima >= SIN_LECTURA:
                self.avisar("Placa fría: la corrida sigue." if t is not None else
                            "Sin lectura de temperatura: la corrida sigue después de la espera.")
                break
        pausa["hasta"] = _ahora()
        self._guardar()
