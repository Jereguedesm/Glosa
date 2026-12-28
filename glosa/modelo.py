"""Cliente mínimo de Ollama y lectura de las plantillas de prompts/."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .db import RAIZ
from .stages.base import Detener

CONFIG_POR_DEFECTO = RAIZ / "config" / "modelo.yaml"


class ModeloNoDisponible(Detener):
    """Ollama no responde o no tiene el modelo: no es culpa de la entrada."""


@dataclass(frozen=True)
class Prompt:
    nombre: str          # 'ejemplo@1.es', lo que se anota en generacion.prompt
    esquema: dict[str, Any]
    texto: str


def cargar_prompt(nombre: str) -> Prompt:
    bruto = (RAIZ / "prompts" / f"{nombre}.md").read_text(encoding="utf-8")
    cabecera, texto = bruto.removeprefix("---\n").split("\n---\n", 1)
    return Prompt(nombre, json.loads(cabecera.removeprefix("esquema: ")), texto.strip())


class Modelo:
    def __init__(self, ruta: str | Path | None = None, espera: float = 60):
        with open(ruta or CONFIG_POR_DEFECTO, encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)
        self.nombre: str = self.cfg["nombre"]
        self.espera = espera     # segundos que se tolera a Ollama sin responder

    def _pedir(self, camino: str, cuerpo: dict[str, Any], limite: float) -> dict[str, Any]:
        pedido = urllib.request.Request(
            self.cfg["url"] + camino, json.dumps(cuerpo).encode(),
            {"Content-Type": "application/json"})
        with urllib.request.urlopen(pedido, timeout=limite) as r:
            return json.load(r)

    def generar(self, texto: str, esquema: dict[str, Any], semilla: int = 7) -> dict[str, Any]:
        cuerpo = {
            "model": self.nombre, "messages": [{"role": "user", "content": texto}],
            "format": esquema, "stream": False, "think": False,
            "keep_alive": self.cfg["mantener_cargado"],
            "options": {"temperature": self.cfg["temperatura"], "seed": semilla,
                        "num_ctx": self.cfg["contexto"], "num_predict": self.cfg["max_tokens"]},
        }
        hasta = time.monotonic() + self.espera
        while True:
            try:
                r = self._pedir("/api/chat", cuerpo, 300)
                break
            except urllib.error.HTTPError as exc:
                raise ModeloNoDisponible(
                    f"Ollama rechazó el pedido ({exc.code}): {exc.read().decode(errors='replace')[:200]}"
                ) from exc
            except OSError as exc:      # apagado, o arrancando después de un corte
                if time.monotonic() >= hasta:
                    raise ModeloNoDisponible(f"Ollama no responde en {self.cfg['url']}: {exc}") from exc
                time.sleep(2)
        return json.loads(r["message"]["content"])

    def descargar(self) -> bool:
        """Saca el modelo de la placa de video. False si Ollama no está corriendo."""
        try:
            self._pedir("/api/generate", {"model": self.nombre, "keep_alive": 0}, 30)
            return True
        except OSError:
            return False
