"""llama-server, el motor que viene con Ollama, usado directo.

Ollama agrega una espera por pedido que pesa cuando la respuesta es una sola letra
o un vector, y no devuelve las probabilidades con lotes en paralelo. Se usan los
mismos archivos de pesos que ya bajó Ollama: no se instala ni se descarga nada.
"""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .modelo import ModeloNoDisponible

LOTE_VECTORES = 64
ESPERA_ARRANQUE = 240


def carpeta_motor(configurada: str | None = None) -> Path:
    candidatas = [Path(configurada)] if configurada else [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/lib/ollama",
        Path("/usr/local/lib/ollama"), Path("/usr/lib/ollama")]
    for c in candidatas:
        if c.is_absolute() and _programa(c).is_file():
            return c
    raise ModeloNoDisponible("no se encuentra llama-server; indicá su carpeta en"
                             " config/modelo.yaml (servidor: carpeta)")


def _programa(carpeta: Path) -> Path:
    return carpeta / ("llama-server.exe" if os.name == "nt" else "llama-server")


def pesos(nombre: str, raiz: Path | None = None) -> Path:
    """Archivo de pesos de un modelo ya bajado con `ollama pull`."""
    raiz = raiz or Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models")
    base, _, etiqueta = nombre.partition(":")
    if "/" not in base:
        base = f"registry.ollama.ai/library/{base}"
    try:
        manifiesto = json.loads((raiz / "manifests" / base / (etiqueta or "latest"))
                                .read_text(encoding="utf-8"))
        digesto = next(c["digest"] for c in manifiesto["layers"]
                       if c["mediaType"] == "application/vnd.ollama.image.model")
    except (OSError, StopIteration) as exc:
        raise ModeloNoDisponible(f"falta el modelo {nombre}: ollama pull {nombre}") from exc
    return raiz / "blobs" / digesto.replace(":", "-")


def _atar_a_este_proceso(proceso: subprocess.Popen) -> Any:
    """En Windows, si esta corrida muere de golpe el servidor muere con ella; si no,
    quedaría ocupando la placa. Devuelve el objeto que hay que mantener vivo."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    trabajo = k.CreateJobObjectW(None, None)
    limites = ctypes.create_string_buffer(144)      # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    limites[16:20] = (0x2000).to_bytes(4, "little")     # KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(trabajo, 9, limites, len(limites))
    k.AssignProcessToJobObject(trabajo, int(proceso._handle))
    return trabajo


class Servidor:
    """Un modelo cargado. Se usa con `abrir` y `cerrar`."""

    def __init__(self, modelo: str, argumentos: str, carpeta: str | None = None, hilos: int = 4):
        self.modelo, self.argumentos, self.hilos = modelo, argumentos.split(), hilos
        self.carpeta = carpeta
        self.proceso: subprocess.Popen | None = None

    def abrir(self) -> "Servidor":
        motor = carpeta_motor(self.carpeta)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.puerto = s.getsockname()[1]
        entorno = dict(os.environ)
        placas = sorted(motor.glob("cuda_v*"))
        entorno["PATH"] = os.pathsep.join([str(motor), *map(str, placas[-1:]), entorno.get("PATH", "")])
        if placas and (lib := next(placas[-1].glob("*ggml-cuda.*"), None)):
            entorno["GGML_BACKEND_PATH"] = str(lib)
        self._registro = tempfile.TemporaryFile()
        self.proceso = subprocess.Popen(
            [str(_programa(motor)), "-m", str(pesos(self.modelo)), "--host", "127.0.0.1",
             "--port", str(self.puerto), "-lv", "1", *self.argumentos],
            cwd=motor, env=entorno, stdin=subprocess.DEVNULL,
            stdout=self._registro, stderr=self._registro,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._atadura = _atar_a_este_proceso(self.proceso)
        self._grupo = ThreadPoolExecutor(self.hilos)
        hasta = time.monotonic() + ESPERA_ARRANQUE
        while True:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.puerto}/health", timeout=2).close()
                return self
            except OSError:
                if self.proceso.poll() is not None or time.monotonic() > hasta:
                    motivo = self._final()
                    self.cerrar()
                    raise ModeloNoDisponible(f"llama-server no arrancó con {self.modelo}: {motivo}")
                time.sleep(0.3)

    def _final(self) -> str:
        self._registro.seek(0)
        return self._registro.read()[-400:].decode(errors="replace").strip()

    def cerrar(self) -> None:
        if self.proceso:
            self._grupo.shutdown(cancel_futures=True)
            self.proceso.terminate()
            self.proceso.wait()
            self._registro.close()
            self.proceso = None

    def pedir(self, camino: str, cuerpo: dict[str, Any]) -> dict[str, Any]:
        """HTTPError si el pedido está mal (es de esa entrada); ModeloNoDisponible si
        el servidor se cayó (no es culpa de ninguna)."""
        pedido = urllib.request.Request(f"http://127.0.0.1:{self.puerto}{camino}",
                                        json.dumps(cuerpo).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=300) as r:
                return json.load(r)
        except urllib.error.HTTPError:
            raise
        except OSError as exc:
            raise ModeloNoDisponible(f"llama-server dejó de responder ({self.modelo}): {exc}") from exc

    def repartir(self, f: Callable, cosas: list) -> list:
        return list(self._grupo.map(f, cosas))

    # --- lo que se le pide -------------------------------------------------

    def vectores(self, textos: list[str]) -> list[list[float]]:
        def lote(parte: list[str]) -> list[list[float]]:
            try:
                datos = self.pedir("/v1/embeddings", {"input": parte})["data"]
            except urllib.error.HTTPError:      # alguno no entra en el contexto
                if len(parte) > 1:
                    return [v for t in parte for v in lote([t])]
                if len(parte[0]) < 40:
                    raise
                return lote([parte[0][:len(parte[0]) // 2]])
            return [d["embedding"] for d in sorted(datos, key=lambda d: d["index"])]
        partes = [textos[i:i + LOTE_VECTORES] for i in range(0, len(textos), LOTE_VECTORES)]
        return [v for r in self.repartir(lote, partes) for v in r]

    def puntajes(self, consultas: list[tuple[str, list[str]]]) -> list[list[float]]:
        """Para cada (texto, opciones), qué tan bien responde cada opción al texto."""
        def una(c: tuple[str, list[str]]) -> list[float]:
            texto, opciones = c
            try:
                filas = self.pedir("/v1/rerank", {"query": texto, "documents": opciones})["results"]
            except urllib.error.HTTPError:
                if len(texto) < 40:
                    raise
                return una((texto[:len(texto) // 2], [o[:max(len(o) // 2, 20)] for o in opciones]))
            r = [0.0] * len(opciones)
            for f in filas:
                r[f["index"]] = f["relevance_score"]
            return r
        return self.repartir(una, consultas)

    def letra(self, texto: str, letras: str) -> dict[str, float]:
        """Probabilidad de cada letra posible como respuesta, sin normalizar."""
        r = self.pedir("/completion", {
            "prompt": texto, "n_predict": 1, "temperature": 0, "n_probs": 30,
            "cache_prompt": True, "grammar": f"root ::= [{letras}]"})
        salida: dict[str, float] = {}
        for t in r["completion_probabilities"][0]["top_logprobs"]:
            k = t["token"].strip()
            if len(k) == 1 and k in letras:
                salida[k] = max(salida.get(k, 0.0), math.exp(t["logprob"]))
        return salida
