"""Corte por temperatura de la placa de video.

La propia corrida mira la temperatura entre entradas: si llega a `maxima`, espera
sin llamar al modelo hasta que baje a `reanuda`, y sigue sola. Descansa al menos
`reposo` segundos, porque el sensor cae 10 °C apenas se frena aunque el disipador
siga caliente. No usa el archivo de
pausa, así que nunca deshace una pausa manual; y durante la espera, `glosa pausar`
funciona igual que siempre.

<base>.temperatura.json guarda la máxima vista y las pausas, para `glosa avance`.
"""

from __future__ import annotations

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


def leer() -> float | None:
    """Grados de la placa más caliente, o None si no se puede saber."""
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
    vacio = {"maxima": None, "maxima_en": None, "pausas": []}
    try:
        return vacio | json.loads(_archivo(base).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return vacio


def _ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Vigilante:
    def __init__(self, base: Path, cfg: dict[str, Any], *,
                 leer: Callable[[], float | None] | None = None,
                 avisar: Callable[[str], None] = lambda texto: None):
        self.base, self.avisar = base, avisar
        self.leer = leer or globals()["leer"]
        self.maxima, self.reanuda = float(cfg["pausa"]), float(cfg["reanuda"])
        if self.reanuda >= self.maxima:
            raise ValueError("gpu: 'reanuda' tiene que ser menor que 'pausa'")
        self.cada = float(cfg["cada"])
        self.reposo = float(cfg["reposo"])
        self.registro = registro(base)
        self._proxima = 0.0
        self._sin_lectura = False

    def _guardar(self) -> None:
        self.registro["pausas"] = self.registro["pausas"][-PAUSAS_GUARDADAS:]
        destino = _archivo(self.base)
        temporal = destino.with_name(destino.name + ".tmp")
        try:        # el registro es informativo: si no se puede escribir, se sigue
            temporal.write_text(json.dumps(self.registro, ensure_ascii=False, indent=1),
                                encoding="utf-8")
            os.replace(temporal, destino)
        except OSError:
            pass

    def _medir(self) -> float | None:
        t = self.leer()
        self._proxima = time.monotonic() + self.cada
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
        if time.monotonic() < self._proxima:
            return
        t = self._medir()
        if t is None or t < self.maxima:
            return
        pausa = {"desde": _ahora(), "temperatura": t, "hasta": None}
        self.registro["pausas"].append(pausa)
        self._guardar()
        self.avisar(f"Placa a {t:.0f} °C: en espera hasta que baje a {self.reanuda:.0f} °C.")
        inicio = ultima = time.monotonic()
        while not control.pausa_pedida(self.base):
            time.sleep(min(1.0, self.cada))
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
