"""Registro de etapas, en el orden en que se corren."""

from __future__ import annotations

from .acepciones import Acepciones
from .base import Detener, Etapa, EtapaNoImplementada, Resultado, ejecutar
from .circulares import Circulares
from .modelo_ejemplos import ModeloEjemplos
from .modelo_equivalencias import ModeloEquivalencias
from .normalizacion import Normalizacion
from .pares import Pares
from .pendientes import (
    Depuracion,
    ModeloCirculares,
    Relaciones,
)
from .registro import Registro
from .senales import Senales
from .traducciones import Traducciones

ORDEN: list[type[Etapa]] = [
    Normalizacion,
    Registro,
    Pares,
    Acepciones,
    Relaciones,
    Traducciones,
    Circulares,
    Depuracion,
    ModeloCirculares,
    ModeloEjemplos,
    Senales,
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
