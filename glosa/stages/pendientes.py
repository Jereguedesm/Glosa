"""Etapas planificadas que todavía no tienen implementación.

Están registradas para que `glosa status` muestre el plan completo y para
fijar sus nombres. Cada una dice qué hará; ver docs/etapas.md.
"""

from __future__ import annotations

from .base import Etapa


class _Pendiente(Etapa):
    implementada = False
    entidades_sql = "SELECT id FROM acepcion ORDER BY id"


class Relaciones(_Pendiente):
    nombre = "relaciones"
    descripcion = ("Asigna sinónimos, antónimos e hiperónimos a acepciones; lo ambiguo "
                   "queda pendiente, sin adivinar.")


class Depuracion(_Pendiente):
    nombre = "depuracion"
    descripcion = ("Aplica los criterios medibles de docs/depuracion.md y marca con motivo; "
                   "no borra nada.")


class ModeloCirculares(_Pendiente):
    nombre = "modelo_circulares"
    descripcion = "Modelo local: reescribe las definiciones marcadas como circulares."
