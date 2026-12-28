"""Señales baratas de cada par: cuánto se parecen sus acepciones, sin preguntarle nada
al modelo que escribe. Las usa la etapa modelo_equivalencias."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from array import array
from functools import lru_cache

from .base import Etapa
from .traducciones import _numeros, acepciones_de_lema, acepciones_de_origen

MAX_ACEPCIONES = 20
MAX_REORDENADAS = 6         # acepciones de origen que se pasan por el reordenador
VECTORES_EN_MEMORIA = 150_000
_PALABRA = re.compile(r"\w+")

# Pares que decide el modelo, de lo más frecuente a lo más raro: si la corrida se
# corta antes, ya está lo que más se usa.
PARES_SQL = (
    "SELECT p.entrada_id || ':' || p.fila AS id FROM par_traduccion p"
    " LEFT JOIN frecuencia_combinada fo ON fo.lema_id = p.origen_lema_id"
    " LEFT JOIN frecuencia_combinada fd ON fd.lema_id = p.destino_lema_id"
    " WHERE p.estado = 'modelo'"
    " AND EXISTS (SELECT 1 FROM acepcion a WHERE a.lema_id = p.origen_lema_id AND a.definicion IS NOT NULL)"
    " AND EXISTS (SELECT 1 FROM acepcion a WHERE a.lema_id = p.destino_lema_id AND a.definicion IS NOT NULL)"
    "{filtro}"
    " ORDER BY MAX(COALESCE(fo.zipf, -99), COALESCE(fd.zipf, -99)) DESC, p.entrada_id, p.fila"
)


def normal(texto: str) -> str:
    return " ".join(_PALABRA.findall(texto.casefold()))


def con_letras(texto: str | None) -> bool:
    return bool(texto) and any(c.isalpha() for c in texto)


def par(conn: sqlite3.Connection, entidad_id: str) -> sqlite3.Row:
    entrada, fila = map(int, entidad_id.split(":"))
    return conn.execute(
        "SELECT p.entrada_id, p.fila, p.sentido, p.origen_lema_id, p.destino_lema_id,"
        " o.forma AS origen, o.idioma AS idioma_o, o.pos AS pos_o,"
        " d.forma AS destino, d.idioma AS idioma_d, d.pos AS pos_d FROM par_traduccion p"
        " JOIN lema o ON o.id = p.origen_lema_id JOIN lema d ON d.id = p.destino_lema_id"
        " WHERE p.entrada_id = ? AND p.fila = ?", (entrada, fila)).fetchone()


class Fuente:
    """Lo que dice la fuente de cada acepción y de cada entrada, con memoria."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.acepcion = lru_cache(20_000)(self._acepcion)
        self.entrada = lru_cache(5_000)(self._entrada)
        self.traducciones = lru_cache(5_000)(self._traducciones)
        self.palabras = lru_cache(5_000)(self._palabras)

    def _acepcion(self, acepcion_id: str) -> tuple[int, int, dict] | None:
        f = self.conn.execute(
            "SELECT c.entrada_id, c.orden, c.datos FROM acepcion_origen o"
            " JOIN fuente u ON u.nombre = o.fuente_nombre"
            " JOIN acepcion_candidata c ON c.fuente_id = u.id AND c.clave = o.clave"
            " WHERE o.acepcion_id = ? ORDER BY c.entrada_id DESC, c.orden DESC LIMIT 1",
            (acepcion_id,)).fetchone()
        return (f[0], f[1], json.loads(f[2])) if f else None

    def _entrada(self, entrada_id: int) -> dict:
        return json.loads(self.conn.execute("SELECT datos FROM entrada_origen WHERE id = ?",
                                            (entrada_id,)).fetchone()[0])

    def _traducciones(self, entrada_id: int) -> dict[str, dict[str, list[str]]]:
        f = self.conn.execute("SELECT datos FROM entrada_traducciones WHERE entrada_id = ?",
                              (entrada_id,)).fetchone()
        return json.loads(f[0]) if f else {}

    def _palabras(self, entrada_id: int) -> dict[str, set[tuple[str, str]]]:
        """{sentido: {(idioma, palabra)}} de la entrada."""
        return {s: {(i, normal(p)) for i, ps in t.items() for p in ps}
                for s, t in self.traducciones(entrada_id).items()}

    def sinonimos(self, acepcion_id: str, tipos: tuple[str, ...] = ("synonyms",)) -> list[str]:
        """Los de la acepción y los de la entrada que llevan su número."""
        if not (a := self.acepcion(acepcion_id)):
            return []
        entrada_id, _, datos = a
        salida = [x["word"] for t in tipos for x in datos.get(t) or []]
        if numero := datos.get("sense_index"):
            salida += [x["word"] for x in self.entrada(entrada_id).get("synonyms") or []
                       if x.get("sense_index") and _numeros(numero) & _numeros(x["sense_index"])]
        return salida

    def temas(self, acepcion_id: str) -> list[str]:
        a = self.acepcion(acepcion_id)
        return (a[2].get("topics") or []) if a else []


def _punto(a: array, b: array) -> float:
    return math.sumprod(a, b) if hasattr(math, "sumprod") else sum(map(float.__mul__, a, b))


class Senales(Etapa):
    nombre = "senales"
    version = "1"
    descripcion = "Vectores y traducciones a otros idiomas: señales de cada par para elegir acepciones."
    usa_modelo = True
    por_transaccion = 256
    aviso_cada = 2048
    entidades_sql = PARES_SQL.format(filtro="")
    servidores: dict | None = None

    def iniciar(self, conn: sqlite3.Connection) -> None:
        if self.servidores is None:
            from ..servidor import Servidor

            self.modelo.descargar()
            cfg = self.modelo.cfg["servidor"]
            self.servidores = {}
            for papel, s in cfg["senales"].items():
                self.servidores[papel] = Servidor(s["modelo"], s["argumentos"], cfg["carpeta"], 8)
                self.servidores[papel].abrir()

    def cerrar(self) -> None:
        for s in (self.servidores or {}).values():
            s.cerrar()
        self.servidores = None

    def _vectores(self, papel: str, textos: list[str]) -> dict[str, array]:
        memoria = self.__dict__.setdefault("_memoria", {}).setdefault(papel, {})
        if len(memoria) > VECTORES_EN_MEMORIA:
            memoria.clear()
        faltan = [t for t in dict.fromkeys(textos) if t not in memoria]
        for t, v in zip(faltan, self.servidores[papel].vectores(faltan) if faltan else []):
            memoria[t] = array("f", v)
        return memoria

    def _reunir(self, conn: sqlite3.Connection, fuente: Fuente, entidad_id: str) -> dict:
        """Todo lo que se sabe del par y los textos que hay que comparar."""
        p = par(conn, entidad_id)
        origen = (acepciones_de_origen(conn, p["entrada_id"], p["sentido"])
                  or acepciones_de_lema(conn, p["origen_lema_id"]))[:MAX_ACEPCIONES]
        destino = acepciones_de_lema(conn, p["destino_lema_id"])[:MAX_ACEPCIONES]
        filas = fuente.palabras(p["entrada_id"])
        propias = filas.get(p["sentido"] or "") or set().union(*filas.values())
        idiomas = (p["idioma_o"], p["idioma_d"])
        cotrad = {w for i, w in propias if i == p["idioma_d"]} - {normal(p["destino"])}
        glosa = p["sentido"] if con_letras(p["sentido"]) else ""

        def contexto(acepcion_id: str, definicion: str) -> str:
            temas = ", ".join(fuente.temas(acepcion_id)[:3])
            sin = sorted({normal(s) for s in fuente.sinonimos(acepcion_id, ("synonyms", "hypernyms"))})[:4]
            return (f"{p['destino']}{f' [{temas}]' if temas else ''}: {definicion[:500]}"
                    f"{' = ' + ', '.join(sin) if sin else ''}")

        juntas = f", {', '.join(sorted(cotrad)[:4])}" if cotrad else ""
        glosas = {}
        for acepcion_id, _ in destino:
            if a := fuente.acepcion(acepcion_id):
                glosas |= {s: f"{p['destino']}: {s}" for s in fuente.palabras(a[0])
                           if con_letras(s) and not s.startswith("#")}
        inicio = f"{glosa}. " if glosa else ""
        return {
            "p": p, "origen": origen, "destino": destino, "cotrad": cotrad, "glosas": glosas,
            "terceras": {(i, w) for i, w in propias if i not in idiomas},
            "b_o": [f"{p['origen']}: {d[:600]}" for _, d in origen],
            "b_d": [f"{p['destino']}: {d[:600]}" for _, d in destino],
            "r_o": [f"{p['origen']} / {p['destino']}{juntas}: {inicio}{d[:500]}" for _, d in origen],
            "r_d": [contexto(a, d) for a, d in destino],
            "q_o": [d[:600] for _, d in origen], "q_d": [d[:600] for _, d in destino],
            "consultas": [(f"{p['origen']} = {p['destino']}: {inicio}{d[:400]}",
                           [f"{p['destino']}: {z[:400]}" for _, z in destino])
                          for _, d in origen[:MAX_REORDENADAS]]}

    def _por_destino(self, fuente: Fuente, x: dict, vb: dict) -> list[tuple[int, int, int]]:
        """De cada acepción de destino: palabras de otros idiomas en común con el origen,
        si la vuelta nombra la palabra de origen, y cuántos sinónimos del origen nombra."""
        p, salida = x["p"], []
        propia = (p["idioma_o"], normal(p["origen"]))
        sinonimos = {normal(s) for a, _ in x["origen"]
                     for s in fuente.sinonimos(a, ("synonyms", "hypernyms"))}
        for j, (acepcion_id, _) in enumerate(x["destino"]):
            comunes = vuelta = nombra = 0
            if a := fuente.acepcion(acepcion_id):
                entrada_id, orden, datos = a
                for s, palabras in fuente.palabras(entrada_id).items():
                    if s.startswith("#"):
                        toca = s == f"#{orden}"
                    elif con_letras(s):         # la glosa es de la acepción que más se le parece
                        v = [_punto(vb[x["glosas"][s]], vb[t]) for t in x["b_d"]]
                        toca = v[j] == max(v)
                    else:
                        numero = datos.get("sense_index")
                        toca = bool(numero and s and _numeros(s) & _numeros(numero))
                    if toca:
                        comunes += len({i for i, _ in palabras & x["terceras"]})
                        vuelta = max(vuelta, int(propia in palabras))
                        nombra += len({w for i, w in palabras if i == p["idioma_o"]} & sinonimos)
            salida.append((comunes, vuelta, nombra))
        return salida

    def _cotraducciones(self, fuente: Fuente, x: dict, j: int) -> int:
        """Otras traducciones del mismo sentido que aparecen en esa acepción de destino."""
        acepcion_id, definicion = x["destino"][j]
        sin = {normal(s) for s in fuente.sinonimos(acepcion_id, ("synonyms", "hypernyms"))}
        texto = normal(definicion)
        palabras = set(texto.split())
        return sum(w in sin or (len(w) > 3 and w in palabras) or (" " in w and w in texto)
                   for w in x["cotrad"])

    def preparar_grupo(self, conn: sqlite3.Connection, ids: list[str]) -> dict:
        fuente = self.__dict__.setdefault("_fuente", None) or Fuente(conn)
        self._fuente = fuente
        reunidos, salida = {}, {}
        for i in ids:
            try:
                reunidos[i] = self._reunir(conn, fuente, i)
            except Exception as exc:  # noqa: BLE001 - la registra el motor
                salida[i] = exc
        xs = list(reunidos.values())
        vb = self._vectores("vectores", [t for x in xs for k in ("b_o", "b_d", "r_o", "r_d")
                                         for t in x[k]] + [t for x in xs for t in x["glosas"].values()])
        vq = self._vectores("vectores_2", [t for x in xs for k in ("q_o", "q_d") for t in x[k]])
        puntajes = iter(self.servidores["reordenador"].puntajes([c for x in xs for c in x["consultas"]]))
        for i, x in reunidos.items():
            orden = [next(puntajes) for _ in x["consultas"]]
            minimo = min(map(min, orden))
            destino = self._por_destino(fuente, x, vb)
            cotrad = [self._cotraducciones(fuente, x, j) for j in range(len(x["destino"]))]
            categoria = int(x["p"]["pos_o"] == x["p"]["pos_d"])
            salida[i] = {
                "o": [a for a, _ in x["origen"]], "d": [a for a, _ in x["destino"]],
                "s": [[round(_punto(vb[x["b_o"][m]], vb[x["b_d"][j]]), 4),
                       round(_punto(vb[x["r_o"][m]], vb[x["r_d"][j]]), 4),
                       round(_punto(vq[x["q_o"][m]], vq[x["q_d"][j]]), 4),
                       round(orden[m][j] if m < len(orden) else minimo, 3),
                       *destino[j], cotrad[j], categoria]
                      for m in range(len(x["origen"])) for j in range(len(x["destino"]))]}
        return salida

    def procesar(self, conn: sqlite3.Connection, entidad_id: str) -> None:
        entrada, fila = map(int, entidad_id.split(":"))
        conn.execute("INSERT INTO senal_par (entrada_id, fila, datos) VALUES (?, ?, ?)"
                     " ON CONFLICT (entrada_id, fila) DO UPDATE SET datos = excluded.datos",
                     (entrada, fila, json.dumps(self.preparado, separators=(",", ":"))))
