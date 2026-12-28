"""Clasifica con el modelo local los pares de traducción que el código no resolvió."""

from __future__ import annotations

import json
import sqlite3

from .. import controles
from .base import Etapa
from .traducciones import acepciones_de_lema, acepciones_de_origen

INTENTOS = 2
PROMPT = "equivalencia@3"
MAX_ACEPCIONES, MAX_PALABRAS = 20, 22      # para que entre en el contexto del modelo


def _lista(acepciones: list[tuple[str, str]]) -> str:
    lineas = []
    for n, (_, definicion) in enumerate(acepciones, 1):
        palabras = definicion.split()
        corte = " ..." if len(palabras) > MAX_PALABRAS else ""
        lineas.append(f"{n}. {' '.join(palabras[:MAX_PALABRAS])}{corte}")
    return "\n".join(lineas)


def _leer(salida: dict, n_origen: int, n_destino: int) -> dict:
    """Respuesta del modelo → categoría y dirección. Si de un lado hay una sola
    acepción no había nada que elegir, diga lo que diga."""
    r = salida["r"]
    amplitud = r in controles.DIRECCIONES
    return {"origen": 1 if n_origen == 1 else salida["o"],
            "destino": 1 if n_destino == 1 and r != "no_corresponde" else salida["d"],
            "categoria": "lexica" if amplitud else r, "direccion": r if amplitud else "ninguna"}


class ModeloEquivalencias(Etapa):
    nombre = "modelo_equivalencias"
    version = "2"
    descripcion = "Modelo local: elige las acepciones de cada par y clasifica la equivalencia."
    usa_modelo = True
    aviso_cada = 25
    # De lo más frecuente a lo más raro: si se corta antes, ya está lo que más se usa.
    entidades_sql = (
        "SELECT p.entrada_id || ':' || p.fila AS id FROM par_traduccion p"
        " LEFT JOIN frecuencia_combinada fo ON fo.lema_id = p.origen_lema_id"
        " LEFT JOIN frecuencia_combinada fd ON fd.lema_id = p.destino_lema_id"
        " WHERE p.estado = 'modelo'"
        " AND EXISTS (SELECT 1 FROM acepcion a WHERE a.lema_id = p.origen_lema_id AND a.definicion IS NOT NULL)"
        " AND EXISTS (SELECT 1 FROM acepcion a WHERE a.lema_id = p.destino_lema_id AND a.definicion IS NOT NULL)"
        " ORDER BY MAX(COALESCE(fo.zipf, -99), COALESCE(fd.zipf, -99)) DESC, p.entrada_id, p.fila"
    )

    def _par(self, conn: sqlite3.Connection, entidad_id: str) -> tuple[sqlite3.Row, list, list]:
        entrada, fila = map(int, entidad_id.split(":"))
        p = conn.execute(
            "SELECT p.*, o.forma AS origen, d.forma AS destino FROM par_traduccion p"
            " JOIN lema o ON o.id = p.origen_lema_id JOIN lema d ON d.id = p.destino_lema_id"
            " WHERE p.entrada_id = ? AND p.fila = ?", (entrada, fila)).fetchone()
        origen = (acepciones_de_origen(conn, entrada, p["sentido"])
                  or acepciones_de_lema(conn, p["origen_lema_id"]))
        return p, origen[:MAX_ACEPCIONES], acepciones_de_lema(conn, p["destino_lema_id"])[:MAX_ACEPCIONES]

    def preparar(self, conn: sqlite3.Connection, entidad_id: str) -> tuple:
        from ..modelo import cargar_prompt

        p, origen, destino = self._par(conn, entidad_id)
        prompt = cargar_prompt(PROMPT)
        # Un número de acepción no le dice nada al modelo; una glosa, sí.
        glosa = p["sentido"] if p["sentido"] and any(c.isalpha() for c in p["sentido"]) else None
        valores = {"{origen}": p["origen"], "{destino}": p["destino"],
                   "{sentido}": f", en el sentido de «{glosa}»" if glosa and len(origen) > 1 else "",
                   "{acepciones_origen}": _lista(origen), "{acepciones_destino}": _lista(destino)}
        texto = prompt.texto
        for marca, valor in valores.items():
            texto = texto.replace(marca, valor)
        salidas = []
        for intento in range(INTENTOS):
            salida = _leer(self.modelo.generar(texto, prompt.esquema, semilla=7 + intento),
                           len(origen), len(destino))
            motivo = controles.equivalencia(salida["categoria"], salida["direccion"])
            if motivo is None and salida["categoria"] != "no_corresponde" and not (
                    1 <= salida["origen"] <= len(origen) and 1 <= salida["destino"] <= len(destino)):
                motivo = "acepcion_inexistente"
            salidas.append((salida, motivo))
            if motivo is None:
                break
        return p, origen, destino, salidas

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        p, origen, destino, salidas = self.preparado
        # Al reprocesar, lo que se dijo antes de este par deja de valer.
        conn.execute(
            "UPDATE traduccion SET estado = 'rechazada' WHERE generacion_id IN"
            " (SELECT id FROM generacion WHERE tarea = 'equivalencia' AND entidad_id = ?)", (entidad_id,))
        for salida, motivo in salidas:
            # Se anotan los ID: el número de la lista depende del momento.
            detalle = dict(salida)
            if motivo is None and salida["categoria"] != "no_corresponde":
                detalle |= {"origen_id": origen[salida["origen"] - 1][0],
                            "destino_id": destino[salida["destino"] - 1][0]}
            generacion_id = conn.execute(
                "INSERT INTO generacion (tarea, entidad_id, modelo, prompt, salida, estado,"
                " motivo_rechazo) VALUES ('equivalencia', ?, ?, ?, ?, ?, ?)",
                (entidad_id, self.modelo.nombre, PROMPT, json.dumps(detalle, ensure_ascii=False),
                 "rechazada" if motivo else "aceptada", motivo)).lastrowid
            if "destino_id" not in detalle:
                continue
            conn.execute(
                "INSERT INTO traduccion (origen_id, destino_id, destino_lema_id, categoria, direccion,"
                " estado, origen, generacion_id) VALUES (?, ?, ?, ?, ?, 'confirmada', 'modelo', ?)"
                " ON CONFLICT (origen_id, destino_id, destino_lema_id) DO UPDATE SET"
                " categoria = excluded.categoria, direccion = excluded.direccion,"
                " estado = excluded.estado, generacion_id = excluded.generacion_id"
                " WHERE origen = 'modelo'",
                (detalle["origen_id"], detalle["destino_id"], p["destino_lema_id"], salida["categoria"],
                 None if salida["direccion"] == "ninguna" else salida["direccion"], generacion_id))
