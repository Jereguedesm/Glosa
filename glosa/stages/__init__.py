"""Registro de etapas, en el orden en que se corren."""

from __future__ import annotations

from .base import Detener, Etapa, EtapaNoImplementada, Resultado, ejecutar
from .circulares import Circulares
from .modelo_ejemplos import ModeloEjemplos
from .normalizacion import Normalizacion
from .pendientes import (
    Acepciones,
    Depuracion,
    Frecuencia,
    ModeloCirculares,
    ModeloEquivalencias,
    Relaciones,
    Traducciones,
)

ORDEN: list[type[Etapa]] = [
    Normalizacion,
    Acepciones,
    Relaciones,
    Traducciones,
    Frecuencia,
    Circulares,
    Depuracion,
    ModeloCirculares,
    ModeloEjemplos,
    ModeloEquivalencias,
]

REGISTRO: dict[str, type[Etapa]] = {e.nombre: e for e in ORDEN}


def obtener(nombre: str) -> Etapa:
    try:
        return REGISTRO[nombre]()
    except KeyError:
        disponibles = ", ".join(REGISTRO)
        raise KeyError(f"etapa desconocida '{nombre}'. Disponibles: {disponibles}") from None


__all__ = ["Detener", "Etapa", "EtapaNoImplementada", "Resultado", "ejecutar", "obtener",
           "ORDEN", "REGISTRO"]
