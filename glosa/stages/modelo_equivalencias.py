"""Elige qué acepción de cada lado une un par de traducción, en cascada.

Cada paso solo recibe lo que el anterior dejó en duda:
  1. las señales baratas de la etapa senales;
  2. el modelo local elige con una letra la acepción de destino;
  3. el modelo contesta tres preguntas más: la misma elección con más contexto y el
     orden invertido, qué acepción de origen es, y si las dos nombran la misma idea.
glosa/combinador.py junta todo en una probabilidad, que queda en traduccion.seguridad."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3

from .. import combinador
from .base import Detener, Etapa
from .senales import PARES_SQL, Fuente, con_letras, par

PROMPT, INVERSA, ORIGEN, IDEA = ("equivalencia@4", "equivalencia_inversa@1",
                                 "equivalencia_origen@1", "equivalencia_idea@1")
MAX_PALABRAS = 28
_MARCA = re.compile(r"\{(\w+)\}")
_LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXY"      # Z: ninguna


def _corta(definicion: str) -> str:
    return " ".join(definicion.split()[:MAX_PALABRAS])


def _opciones(textos: list[str]) -> str:
    return "\n".join(f"{letra}. {t}" for letra, t in zip(_LETRAS, textos))


class ModeloEquivalencias(Etapa):
    nombre = "modelo_equivalencias"
    version = "4"
    descripcion = "Señales y modelo local, en cascada: elige las acepciones de cada par."
    usa_modelo = True
    por_transaccion = 32
    aviso_cada = 512
    entidades_sql = PARES_SQL.format(
        filtro=" AND EXISTS (SELECT 1 FROM senal_par s WHERE s.entrada_id = p.entrada_id AND s.fila = p.fila)")
    servidor = None

    def iniciar(self, conn: sqlite3.Connection) -> None:
        if self.servidor is None:
            from ..servidor import Servidor

            self.modelo.descargar()
            cfg = self.modelo.cfg["servidor"]
            self.servidor = Servidor(self.modelo.nombre, cfg["letras"], cfg["carpeta"]).abrir()

    def cerrar(self) -> None:
        if self.servidor:
            self.servidor.cerrar()
        self.servidor = None

    # --- preguntas ---------------------------------------------------------

    def _preguntar(self, prompt: str, valores: dict[str, str], letras: str) -> dict[str, float]:
        from ..modelo import cargar_prompt

        texto = _MARCA.sub(lambda m: valores[m[1]], cargar_prompt(prompt).texto)
        clave = hashlib.sha256(f"{letras}\n{texto}".encode()).digest()
        vistas = self.__dict__.setdefault("_vistas", {})        # la misma consulta se repite un 4 %
        if clave not in vistas:
            plantilla = self.modelo.cfg["servidor"]["plantilla"]
            vistas[clave] = self.servidor.letra(plantilla.replace("{texto}", texto), letras)
        return vistas[clave]

    def _detallada(self, a: tuple[str, str]) -> str:
        temas, sin = self._fuente.temas(a[0])[:1], list(dict.fromkeys(self._fuente.sinonimos(a[0])))[:3]
        return (f"{f'({temas[0]}) ' if temas else ''}{_corta(a[1])}"
                f"{' [sinónimos: ' + ', '.join(sin) + ']' if sin else ''}")

    def _cercanas(self, x: dict, cuantas: int) -> list[int]:
        """Acepciones de origen más parecidas a alguna de destino, en su orden."""
        n = len(x["d"])
        cerca = [max(s[0] + s[1] for s in x["s"][m * n:(m + 1) * n]) for m in range(len(x["o"]))]
        return sorted(sorted(range(len(cerca)), key=lambda m: -cerca[m])[:cuantas])

    def _letra(self, x: dict) -> dict:
        p, o = x["p"], x["o"]
        elegidas = [_corta(o[m][1]) for m in self._cercanas(x, 4)]
        sentido = p["sentido"] if con_letras(p["sentido"]) and len(o) > 1 else ""
        r = self._preguntar(PROMPT, {
            "origen": p["origen"], "destino": p["destino"],
            "sentido": f" (en el sentido de «{sentido}»)" if sentido else "",
            "definicion": elegidas[0] if len(o) == 1 else "alguna de estas: " + " / ".join(elegidas),
            "opciones": _opciones([_corta(d) for _, d in x["d"]])}, _LETRAS[:len(x["d"])] + "Z")
        return {None if k == "Z" else _LETRAS.index(k): v for k, v in r.items()}

    @staticmethod
    def _sentido(x: dict) -> str:
        s = x["p"]["sentido"]
        return s if con_letras(s) and s != "Translations" else ""   # título suelto de la fuente

    def _inversa(self, x: dict) -> dict:
        p, n = x["p"], len(x["d"])
        otras = [w for w in self._fuente.traducciones(p["entrada_id"]).get(p["sentido"] or "", {})
                 .get(p["idioma_d"], []) if w != p["destino"]][:4]
        sentido = self._sentido(x)
        r = self._preguntar(INVERSA, {
            "origen": p["origen"], "destino": p["destino"],
            "sentido": f", sentido: {sentido}" if sentido else "",
            "definicion": " / ".join(self._detallada(x["o"][m]) for m in self._cercanas(x, 3)),
            "otras": f"\nOtras traducciones de A en ese sentido: {', '.join(otras)}" if otras else "",
            "opciones": _opciones([self._detallada(a) for a in reversed(x["d"])])}, _LETRAS[:n] + "Z")
        return {None if k == "Z" else n - 1 - _LETRAS.index(k): v for k, v in r.items()}

    def _origen(self, x: dict) -> dict:
        p, sentido = x["p"], self._sentido(x)
        r = self._preguntar(ORIGEN, {
            "origen": p["origen"], "destino": p["destino"],
            "sentido": f" en el sentido «{sentido}»" if sentido else "",
            "definicion": self._detallada(x["d"][x["candidata"][1]]),
            "opciones": _opciones([self._detallada(a) for a in x["o"]])}, _LETRAS[:len(x["o"])] + "Z")
        return {None if k == "Z" else _LETRAS.index(k): v for k, v in r.items()}

    def _idea(self, x: dict) -> tuple[int, int, float]:
        o, d = x["candidata"]
        r = self._preguntar(IDEA, {
            "origen": x["p"]["origen"], "definicion": self._detallada(x["o"][o]),
            "destino": x["p"]["destino"], "definicion_destino": self._detallada(x["d"][d])}, "SN")
        return o, d, r.get("S", 0.0) / (sum(r.values()) or 1.0)

    @staticmethod
    def _candidata(x: dict) -> tuple[int, int]:
        """La elegida hasta ahora; si fue «ninguna», la de señales más altas."""
        if x["elegida"]:
            return x["elegida"]
        n = len(x["d"])
        _, d = divmod(max(range(len(x["s"])), key=lambda i: sum(x["s"][i][:3])), n)
        return max(range(len(x["o"])), key=lambda m: sum(x["s"][m * n + d][:2])), d

    # --- etapa -------------------------------------------------------------

    def _abrir_par(self, conn: sqlite3.Connection, entidad_id: str) -> dict:
        p = par(conn, entidad_id)
        x = json.loads(conn.execute("SELECT datos FROM senal_par WHERE entrada_id = ? AND fila = ?",
                                    (p["entrada_id"], p["fila"])).fetchone()[0])
        for lado in "od":
            x[lado] = [(a, conn.execute("SELECT definicion FROM acepcion WHERE id = ?", (a,)).fetchone()[0])
                       for a in x[lado]]
        return x | {"p": p, "respuestas": {}}

    def _decidir(self, x: dict, paso: str) -> bool:
        x["paso"] = paso
        x["elegida"], x["seguridad"] = combinador.elegir(paso, x["s"], len(x["d"]), **x["respuestas"])
        return x["seguridad"] > combinador.cargar()["umbrales"][paso]

    def _intentar(self, pedidos: list[tuple[str, dict, str]], salida: dict) -> None:
        """Hace las preguntas en paralelo. La que falla deja su error en `salida`."""
        def una(pedido):
            _, x, cual = pedido
            try:
                return getattr(self, f"_{cual}")(x)
            except Detener:
                raise
            except Exception as exc:  # noqa: BLE001 - la registra el motor
                return exc
        for (i, x, cual), r in zip(pedidos, self.servidor.repartir(una, pedidos)):
            if isinstance(r, Exception):
                salida[i] = r
            else:
                x["respuestas"][cual] = r

    def preparar_grupo(self, conn: sqlite3.Connection, ids: list[str]) -> dict:
        self._fuente = getattr(self, "_fuente", None) or Fuente(conn)
        salida: dict = {i: self._abrir_par(conn, i) for i in ids}
        dudas = {i: x for i, x in salida.items() if not self._decidir(x, "sin_modelo")}
        self._intentar([(i, x, "letra") for i, x in dudas.items()], salida)
        dudas = {i: x for i, x in dudas.items()
                 if salida[i] is x and not self._decidir(x, "una_letra")}
        for x in dudas.values():
            x["candidata"] = self._candidata(x)
            # Se leen acá: los hilos no pueden usar la conexión.
            self._fuente.traducciones(x["p"]["entrada_id"])
            for a in x["o"] + x["d"]:
                self._fuente.sinonimos(a[0])
        self._intentar([(i, x, cual) for cual in ("inversa", "origen", "idea") for i, x in dudas.items()
                        if cual != "origen" or len(x["o"]) > 1], salida)
        for i, x in dudas.items():
            if salida[i] is x:
                x["segura"] = self._decidir(x, "segundas_preguntas")
        return salida

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        x = self.preparado
        # Al reprocesar, lo que se dijo antes de este par deja de valer.
        conn.execute(
            "UPDATE traduccion SET estado = 'rechazada' WHERE generacion_id IN"
            " (SELECT id FROM generacion WHERE tarea = 'equivalencia' AND entidad_id = ?)", (entidad_id,))
        con_modelo = x["paso"] != "sin_modelo"
        retenida = x["seguridad"] < combinador.cargar()["umbrales"]["publicar"]
        detalle = {"paso": x["paso"], "seguridad": round(x["seguridad"], 4)}
        if x["elegida"]:
            detalle |= {"origen_id": x["o"][x["elegida"][0]][0], "destino_id": x["d"][x["elegida"][1]][0]}
        # Con las respuestas guardadas, cambiar pesos o umbrales no obliga a preguntar de nuevo.
        respuestas = {k: ([*r[:2], round(r[2], 4)] if k == "idea" else
                          {"ninguna" if n is None else n: round(v, 4) for n, v in r.items() if v >= 1e-4})
                      for k, r in x["respuestas"].items()}
        if respuestas:
            detalle["respuestas"] = respuestas
        modelos = self.modelo.cfg["servidor"]["senales"]
        generacion_id = conn.execute(
            "INSERT INTO generacion (tarea, entidad_id, modelo, prompt, salida, estado, motivo_rechazo)"
            " VALUES ('equivalencia', ?, ?, ?, ?, ?, ?)",
            (entidad_id,
             self.modelo.nombre if con_modelo else " + ".join(m["modelo"] for m in modelos.values()),
             PROMPT if con_modelo else "sin prompt",
             json.dumps(detalle, ensure_ascii=False),
             "rechazada" if retenida else "aceptada", "seguridad_baja" if retenida else None)).lastrowid
        if retenida or not x["elegida"]:
            return
        # Dos filas de la fuente pueden llegar a la misma equivalencia: vale la más segura.
        conn.execute(
            "INSERT INTO traduccion (origen_id, destino_id, destino_lema_id, categoria, estado, origen,"
            " generacion_id, seguridad) VALUES (?, ?, ?, 'directa', ?, 'modelo', ?, ?)"
            " ON CONFLICT (origen_id, destino_id, destino_lema_id) DO UPDATE SET"
            " categoria = excluded.categoria, direccion = NULL, estado = excluded.estado,"
            " generacion_id = excluded.generacion_id, seguridad = excluded.seguridad"
            " WHERE origen = 'modelo' AND (estado = 'rechazada' OR COALESCE(seguridad, 0) <= excluded.seguridad)",
            (detalle["origen_id"], detalle["destino_id"], x["p"]["destino_lema_id"],
             "confirmada" if x.get("segura", True) else "provisoria", generacion_id, x["seguridad"]))
