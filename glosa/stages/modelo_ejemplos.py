"""Escribe con el modelo local un ejemplo para cada acepción verbal que no tiene."""

from __future__ import annotations

import json
import sqlite3

from .. import controles
from .base import Etapa

INTENTOS = 2


def lemas_de(conn: sqlite3.Connection, palabra: str, idioma: str) -> set[str]:
    """Lemas a los que pertenece una palabra. Una entrada vigente también es lema
    de sí misma, aunque en algún sentido sea variante de otra."""
    return {f[0].casefold() for f in conn.execute(
        "SELECT COALESCE(l.forma, f.destino_forma) FROM lema o JOIN forma f ON f.lema_id = o.id"
        " LEFT JOIN lema l ON l.id = f.destino_lema_id WHERE o.forma = :p AND o.idioma = :i"
        " UNION SELECT o.forma FROM lema o WHERE o.forma = :p AND o.idioma = :i AND NOT EXISTS ("
        "   SELECT 1 FROM depuracion d WHERE d.entidad = 'lema'"
        "   AND d.entidad_id = CAST(o.id AS TEXT) AND d.efecto = 'excluir')",
        {"p": palabra, "i": idioma})}


class ModeloEjemplos(Etapa):
    nombre = "modelo_ejemplos"
    version = "2"
    descripcion = "Modelo local: escribe ejemplos, solo para verbos."
    usa_modelo = True
    aviso_cada = 25
    # Los ejemplos del propio modelo no sacan a la acepción de la lista: el
    # total queda fijo y el avance se puede medir.
    entidades_sql = (
        "SELECT a.id AS id FROM acepcion a JOIN lema l ON l.id = a.lema_id"
        " LEFT JOIN frecuencia_combinada fc ON fc.lema_id = l.id"
        " WHERE l.pos = 'VERB' AND a.definicion IS NOT NULL AND a.idioma_def = l.idioma"
        " AND NOT EXISTS (SELECT 1 FROM ejemplo e WHERE e.acepcion_id = a.id AND e.origen <> 'modelo')"
        " AND NOT EXISTS (SELECT 1 FROM depuracion d WHERE d.entidad = 'lema'"
        "   AND d.entidad_id = CAST(l.id AS TEXT) AND d.efecto = 'excluir')"
        " ORDER BY COALESCE(fc.zipf, -99) DESC, l.id, a.orden, a.id"     # primero lo más usado
    )

    def preparar(self, conn: sqlite3.Connection, entidad_id: str) -> list[tuple]:
        from ..modelo import cargar_prompt

        fila = conn.execute(
            "SELECT l.forma, l.idioma, a.definicion FROM acepcion a"
            " JOIN lema l ON l.id = a.lema_id WHERE a.id = ?", (entidad_id,)).fetchone()
        prompt = cargar_prompt(f"ejemplo@1.{fila['idioma']}")
        distintivas = {i.codigo: i.palabras_distintivas for i in self.cfg.activos}
        texto = (prompt.texto.replace("{lema}", fila["forma"])
                 .replace("{definicion}", fila["definicion"]))
        salidas = []
        for intento in range(INTENTOS):
            salida = self.modelo.generar(texto, prompt.esquema, semilla=7 + intento)
            motivo = controles.ejemplo(fila["forma"], salida["ejemplo"], fila["idioma"], distintivas,
                                       lambda p: lemas_de(conn, p, fila["idioma"]))
            salidas.append((prompt.nombre, salida, motivo))
            if motivo is None:
                break
        return salidas

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        for prompt, salida, motivo in self.preparado:
            generacion_id = conn.execute(
                "INSERT INTO generacion (tarea, entidad_id, modelo, prompt, salida, estado,"
                " motivo_rechazo) VALUES ('ejemplo', ?, ?, ?, ?, ?, ?)",
                (entidad_id, self.modelo.nombre, prompt, json.dumps(salida, ensure_ascii=False),
                 "rechazada" if motivo else "aceptada", motivo)).lastrowid
            if motivo:
                continue
            previo = conn.execute(
                "SELECT id FROM ejemplo WHERE acepcion_id = ? AND origen = 'modelo'",
                (entidad_id,)).fetchone()
            if previo:
                conn.execute("UPDATE ejemplo SET texto = ?, generacion_id = ? WHERE id = ?",
                             (salida["ejemplo"].strip(), generacion_id, previo["id"]))
            else:
                conn.execute(
                    "INSERT INTO ejemplo (acepcion_id, texto, origen, generacion_id)"
                    " VALUES (?, ?, 'modelo', ?)",
                    (entidad_id, salida["ejemplo"].strip(), generacion_id))
