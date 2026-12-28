"""Junta las señales de un par en una probabilidad por combinación de acepciones."""

from __future__ import annotations

import math
from functools import lru_cache

import yaml

from .db import RAIZ

# Orden en que se guardan las señales de cada combinación en senal_par.
SENALES = ("b", "r", "q", "k", "pivote", "reciproca", "sinonimos", "cotraduccion", "categoria")
NINGUNA = None


@lru_cache
def cargar() -> dict:
    with open(RAIZ / "config" / "equivalencias.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _log(p: float) -> float:
    return math.log(p + 1e-3)


def _normal(p: dict) -> dict:
    total = sum(p.values()) or 1.0
    return {k: v / total for k, v in p.items()}


def rasgos(senales: list[list[float]], n_destino: int, letra: dict | None = None,
           inversa: dict | None = None, origen: dict | None = None,
           idea: tuple[int, int, float] | None = None) -> tuple[list, list[dict[str, float]]]:
    """Opciones, (acepción de origen, de destino) o NINGUNA, y los rasgos de cada una.

    `letra` e `inversa` van por acepción de destino, `origen` por la de origen; en las
    tres, la clave NINGUNA es la respuesta «ninguna». `idea`: (origen, destino, p de sí)."""
    letra, inversa, origen = (_normal(x) if x else {} for x in (letra, inversa, origen))
    filas = [dict(zip(SENALES, s)) for s in senales]
    pivote_total = sum(f["pivote"] for f in filas[:n_destino]) or 1
    opciones, salida = [], []
    for i, f in enumerate(filas):
        o, d = divmod(i, n_destino)
        r = {"parecido_def": f["b"] * 5, "parecido_contexto": f["r"] * 5, "parecido_def_2": f["q"] * 5,
             "reordenador": f["k"] / 4, "pivote": math.log1p(f["pivote"]),
             "pivote_parte": f["pivote"] / pivote_total, "reciproca": f["reciproca"],
             "sinonimo_compartido": float(f["sinonimos"] > 0),
             "cotraduccion": float(f["cotraduccion"] > 0), "misma_categoria": f["categoria"],
             "orden_destino": math.log1p(d), "orden_origen": math.log1p(o)}
        if letra:
            r["letra"] = _log(letra.get(d, 0))
        if inversa:
            r["letra_inversa"] = _log(inversa.get(d, 0))
        if origen:
            r["letra_origen"] = _log(origen.get(o, 0))
        if idea and idea[:2] == (o, d):
            r["idea"] = _log(idea[2])
        opciones.append((o, d))
        salida.append(r)
    r = {"ninguna": 1.0, "ninguna_destino_unico": float(n_destino == 1),
         "ninguna_misma_categoria": filas[0]["categoria"]}
    if letra:
        r["ninguna_letra"] = _log(letra.get(NINGUNA, 0))
    if inversa:
        r["letra_inversa"] = _log(inversa.get(NINGUNA, 0))
    if origen:
        r["letra_origen"] = _log(origen.get(NINGUNA, 0))
    if idea:
        r["ninguna_idea"] = _log(1 - idea[2])
    return opciones + [NINGUNA], salida + [r]


def elegir(paso: str, *args, **kwargs) -> tuple[tuple[int, int] | None, float]:
    """La opción más probable con los pesos de ese paso, y su probabilidad."""
    pesos = cargar()["pesos"][paso]
    opciones, filas = rasgos(*args, **kwargs)
    puntos = [sum(pesos.get(k, 0.0) * v for k, v in f.items()) for f in filas]
    tope = max(puntos)
    exp = [math.exp(p - tope) for p in puntos]
    mejor = max(range(len(exp)), key=exp.__getitem__)
    return opciones[mejor], exp[mejor] / sum(exp)
