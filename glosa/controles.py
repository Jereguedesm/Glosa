"""Controles automáticos de lo que escribe el modelo local, antes de aceptarlo.

Cada función devuelve None si el texto sirve, o el motivo del rechazo (va a
generacion.motivo_rechazo). Lo propio de cada idioma llega desde la configuración.
"""

from __future__ import annotations

import re
from typing import Mapping, Sequence

from .stages.circulares import _normalizar, coincidencias

MAX_DEFINICION = 40   # palabras; el prompt pide 25 y esto tolera algún caso largo legítimo
MIN_EJEMPLO, MAX_EJEMPLO = 4, 20
CATEGORIAS = ("directa", "lexica", "cultural", "no_corresponde")
DIRECCIONES = ("mas_amplia", "mas_estrecha")
_NOMBRE_PROPIO = re.compile(r"(?<=\s)[^\W\d_a-zß-öø-ÿ][\w'’-]+")


def otro_idioma(texto: str, idioma: str, distintivas: Mapping[str, Sequence[str]]) -> str | None:
    """Idioma al que se parece más el texto, si no es el esperado."""
    palabras = re.findall(r"[^\W\d_]+", texto.casefold())
    puntos = {i: sum(p in set(lista) for p in palabras) for i, lista in distintivas.items()}
    esperado = puntos.pop(idioma, 0)
    peor = max(puntos, key=puntos.get, default=None)
    return peor if peor is not None and puntos[peor] > esperado else None


def definicion(lema: str, original: str, texto: str, idioma: str,
               distintivas: Mapping[str, Sequence[str]]) -> str | None:
    texto = texto.strip()
    if not texto:
        return "sin_respuesta"
    if otro_idioma(texto, idioma, distintivas):
        return "otro_idioma"
    if len(texto.split()) > MAX_DEFINICION:
        return "muy_larga"
    # Un nombre propio de la definición original se puede repetir: a veces no hay
    # otra forma de decirlo ("partidario de Venustiano Carranza").
    propios = {_normalizar(p) for p in _NOMBRE_PROPIO.findall(original)}
    if any(p not in propios for p in coincidencias(lema, texto)):
        return "repite_raiz"
    return None


def ejemplo(lema: str, texto: str, idioma: str,
            distintivas: Mapping[str, Sequence[str]]) -> str | None:
    texto = texto.strip()
    if not texto:
        return "sin_respuesta"
    if otro_idioma(texto, idioma, distintivas):
        return "otro_idioma"
    largo = len(texto.split())
    if largo > MAX_EJEMPLO:
        return "muy_larga"
    if largo < MIN_EJEMPLO:
        return "muy_corta"
    if not coincidencias(lema.split()[0], texto):
        return "sin_lema"
    return None


def equivalencia(categoria: str, direccion: str) -> str | None:
    if categoria not in CATEGORIAS:
        return "categoria_invalida"
    if (categoria == "lexica") != (direccion in DIRECCIONES):
        return "direccion_incoherente"
    return None
