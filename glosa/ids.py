"""IDs de acepción: opacos, aleatorios, fijos y nunca reutilizados.

Formato: 8 caracteres del alfabeto base32 de Crockford en minúscula
(0-9 y a-z sin i, l, o, u). Son 32^8 ≈ 1,1 billones de valores, así que los
choques son rarísimos, pero igual se comprueban: cada ID nuevo se inserta en
la tabla id_emitido, cuya clave primaria impide repetirlo, y si choca se
genera otro.

Un ID emitido no se borra de id_emitido nunca, aunque su acepción se
descarte. Por eso no puede volver a salir.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from typing import Callable

ALFABETO = "0123456789abcdefghjkmnpqrstvwxyz"
LONGITUD = 8
MAX_INTENTOS = 32

_PATRON = re.compile(rf"^[{ALFABETO}]{{{LONGITUD}}}$")


class IdAgotadoError(RuntimeError):
    """No se encontró un ID libre tras MAX_INTENTOS (no debería pasar nunca)."""


def generar() -> str:
    """Devuelve un ID aleatorio con el formato correcto, sin reservarlo."""
    return "".join(secrets.choice(ALFABETO) for _ in range(LONGITUD))


def es_valido(valor: str) -> bool:
    """True si valor tiene el formato de un ID de Glosa."""
    return isinstance(valor, str) and bool(_PATRON.match(valor))


def emitir(conn: sqlite3.Connection, generador: Callable[[], str] = generar) -> str:
    """Genera un ID nuevo, lo registra en id_emitido y lo devuelve.

    Debe llamarse dentro de la transacción que crea la acepción: si la
    transacción se revierte, el ID tampoco queda emitido, y eso está bien
    porque nadie llegó a verlo.
    """
    for _ in range(MAX_INTENTOS):
        candidato = generador()
        if not es_valido(candidato):
            raise ValueError(f"el generador devolvió un ID inválido: {candidato!r}")
        try:
            conn.execute("INSERT INTO id_emitido (id) VALUES (?)", (candidato,))
        except sqlite3.IntegrityError:
            continue  # ya emitido: probar con otro
        return candidato
    raise IdAgotadoError(f"sin ID libre tras {MAX_INTENTOS} intentos")


def id_para_origen(
    conn: sqlite3.Connection,
    fuente_nombre: str,
    clave: str,
) -> str | None:
    """Devuelve el ID ya asignado a una acepción de origen, o None si es nueva.

    Es lo que evita renumerar al procesar un volcado nuevo: la etapa de
    acepciones consulta aquí antes de emitir.
    """
    fila = conn.execute(
        "SELECT acepcion_id FROM acepcion_origen WHERE fuente_nombre = ? AND clave = ?",
        (fuente_nombre, clave),
    ).fetchone()
    return fila[0] if fila else None
