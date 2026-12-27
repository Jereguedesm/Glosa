"""Etapas planificadas que todavía no tienen implementación.

Están registradas para que `glosa status` muestre el plan completo y para
fijar sus nombres. Cada una dice qué hará; ver docs/etapas.md.
"""

from __future__ import annotations

from .base import Etapa


class _Pendiente(Etapa):
    implementada = False
    entidades_sql = "SELECT id FROM acepcion ORDER BY id"


class Normalizacion(_Pendiente):
    nombre = "normalizacion"
    descripcion = ("Limpia marcado wiki, unifica categorías (UPOS) y separa formas "
                   "flexionadas de lemas.")
    entidades_sql = "SELECT CAST(id AS TEXT) AS id FROM lema ORDER BY lema.id"


class Acepciones(_Pendiente):
    nombre = "acepciones"
    descripcion = ("Crea las acepciones de cada volcado y les asigna ID, reusando el de "
                   "acepcion_origen si la acepción ya existía.")
    entidades_sql = "SELECT CAST(id AS TEXT) AS id FROM lema ORDER BY lema.id"


class Relaciones(_Pendiente):
    nombre = "relaciones"
    descripcion = ("Asigna sinónimos, antónimos e hiperónimos a acepciones; lo ambiguo "
                   "queda pendiente, sin adivinar.")


class Traducciones(_Pendiente):
    nombre = "traducciones"
    descripcion = ("Engancha cada fila de las tablas de traducción a la acepción correcta "
                   "con categoría provisoria (directa, léxica o cultural).")


class Frecuencia(_Pendiente):
    nombre = "frecuencia"
    descripcion = "Asigna rango de frecuencia por lema a partir de las listas ingeridas."
    entidades_sql = "SELECT CAST(id AS TEXT) AS id FROM lema ORDER BY lema.id"


class Depuracion(_Pendiente):
    nombre = "depuracion"
    descripcion = ("Aplica los criterios medibles de docs/depuracion.md y marca con motivo; "
                   "no borra nada.")


class ModeloCirculares(_Pendiente):
    nombre = "modelo_circulares"
    descripcion = "Modelo local: reescribe las definiciones marcadas como circulares."


class ModeloEjemplos(_Pendiente):
    nombre = "modelo_ejemplos"
    descripcion = "Modelo local: escribe ejemplos para verbos y palabras poco frecuentes."


class ModeloEquivalencias(_Pendiente):
    nombre = "modelo_equivalencias"
    descripcion = "Modelo local: confirma o corrige la categoría de cada equivalencia."
