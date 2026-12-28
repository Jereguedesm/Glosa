"""Lectura y validación de config/idiomas.yaml."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .db import RAIZ

CONFIG_POR_DEFECTO = RAIZ / "config" / "idiomas.yaml"
_ISO1 = re.compile(r"^[a-z]{2}$")
_ISO3 = re.compile(r"^[a-z]{3}$")


class ConfigError(ValueError):
    pass


TIPOS_PATRON = ("flexion", "variante")


def _patrones(codigo: str, bruto: Any) -> dict[str, list[str]]:
    """Patrones de texto por tipo; cada uno captura la palabra de destino en 'lema'."""
    patrones = dict(bruto or {})
    for tipo, lista in patrones.items():
        if tipo not in TIPOS_PATRON or not isinstance(lista, list):
            raise ConfigError(f"{codigo}: patrones de '{tipo}' inválidos")
        for p in lista:
            try:
                grupos = re.compile(p).groupindex
            except (re.error, TypeError) as exc:
                raise ConfigError(f"{codigo}: patrón inválido {p!r}: {exc}") from exc
            if "lema" not in grupos:
                raise ConfigError(f"{codigo}: el patrón {p!r} no captura 'lema'")
    return patrones


@dataclass(frozen=True)
class Idioma:
    codigo: str
    nombre: str
    iso639_3: str
    activo: bool
    fuentes: dict[str, dict[str, Any]] = field(default_factory=dict)
    umbrales: dict[str, Any] = field(default_factory=dict)
    patrones: dict[str, list[str]] = field(default_factory=dict)
    flexiones_etiquetadas: bool = False
    palabras_distintivas: list[str] = field(default_factory=list)
    palabras_vacias: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Config:
    idiomas: dict[str, Idioma]
    pares: list[tuple[str, str]]

    @property
    def activos(self) -> list[Idioma]:
        return [i for i in self.idiomas.values() if i.activo]


def cargar(ruta: str | Path | None = None) -> Config:
    ruta = Path(ruta) if ruta else CONFIG_POR_DEFECTO
    with open(ruta, encoding="utf-8") as f:
        datos = yaml.safe_load(f) or {}
    return validar(datos)


def validar(datos: dict[str, Any]) -> Config:
    bruto = datos.get("idiomas")
    if not isinstance(bruto, dict) or not bruto:
        raise ConfigError("falta la sección 'idiomas'")
    idiomas: dict[str, Idioma] = {}
    for codigo, d in bruto.items():
        if not isinstance(d, dict):
            raise ConfigError(f"{codigo}: bloque inválido")
        if not (_ISO1.match(codigo) or _ISO3.match(codigo)):
            raise ConfigError(f"{codigo}: el código debe ser ISO 639-1 o 639-3")
        iso3 = d.get("iso639_3", "")
        if not _ISO3.match(str(iso3)):
            raise ConfigError(f"{codigo}: iso639_3 inválido ({iso3!r})")
        if not d.get("nombre"):
            raise ConfigError(f"{codigo}: falta 'nombre'")
        idiomas[codigo] = Idioma(
            codigo=codigo,
            nombre=str(d["nombre"]),
            iso639_3=str(iso3),
            activo=bool(d.get("activo", True)),
            fuentes=dict(d.get("fuentes") or {}),
            umbrales=dict(d.get("umbrales") or {}),
            patrones=_patrones(codigo, d.get("patrones")),
            flexiones_etiquetadas=bool(d.get("flexiones_etiquetadas", False)),
            palabras_distintivas=[str(p) for p in d.get("palabras_distintivas") or []],
            palabras_vacias=[str(p) for p in d.get("palabras_vacias") or []],
        )
    pares = []
    for par in datos.get("pares") or []:
        if not (isinstance(par, list) and len(par) == 2):
            raise ConfigError(f"par inválido: {par!r}")
        a, b = par
        for c in (a, b):
            if c not in idiomas:
                raise ConfigError(f"el par {par} usa un idioma no declarado: {c}")
        if a == b:
            raise ConfigError(f"par con el mismo idioma: {par}")
        pares.append((a, b))
    return Config(idiomas=idiomas, pares=pares)


def sincronizar_idiomas(conn: sqlite3.Connection, config: Config) -> int:
    """Inserta o actualiza en la tabla idioma los idiomas activos. Devuelve cuántos."""
    for i in config.activos:
        conn.execute(
            "INSERT INTO idioma (codigo, iso639_3, nombre) VALUES (?, ?, ?)"
            " ON CONFLICT (codigo) DO UPDATE SET iso639_3 = excluded.iso639_3,"
            " nombre = excluded.nombre",
            (i.codigo, i.iso639_3, i.nombre),
        )
    return len(config.activos)
