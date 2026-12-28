"""Arma la carpeta con los archivos de una Release. No publica nada.

  * glosa-<versión>.db.xz            la base completa, sin rutas de esta PC
  * glosa-curado-<versión>.jsonl.xz  una acepción por línea, sin lo excluido
  * ATRIBUCION.md, LICENSE-DATA, CC-BY-SA-4.0.txt
  * SHA256SUMS.txt
  * NOTAS.md                         el texto de la Release (no se adjunta)

La base de trabajo se abre en solo lectura: se puede correr con una etapa andando.
"""

from __future__ import annotations

import lzma
import os
import re
import shutil
import sqlite3
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .. import db
from ..ingest.comun import sha256_de
from . import jsonl

REPO = "https://github.com/Jereguedesm/glosa"
TOPE_ADJUNTO = 1900 * 1024 * 1024   # GitHub exige menos de 2 GiB por archivo
BLOQUE = 32 * 1024 * 1024


class PublicacionError(RuntimeError):
    pass


def comprimir(origen: Path, destino: Path, hilos: int = 0, bloque: int = BLOQUE) -> None:
    """Escribe un .xz por bloques en paralelo (varios flujos seguidos son un .xz válido)."""
    hilos = hilos or max(1, min(6, (os.cpu_count() or 2) // 2))
    tmp = destino.with_name(destino.name + ".tmp")
    with open(origen, "rb") as e, open(tmp, "wb") as s, ThreadPoolExecutor(hilos) as grupo:
        cola: deque = deque()
        while True:
            datos = e.read(bloque)
            if datos:
                cola.append(grupo.submit(lzma.compress, datos, preset=6))
            while cola and (not datos or len(cola) > hilos):
                s.write(cola.popleft().result())
            if not datos:
                break
    tmp.replace(destino)


def partir(archivo: Path, tope: int = TOPE_ADJUNTO) -> list[Path]:
    """Si pasa el tope, lo reemplaza por partes .001, .002… que se unen en orden."""
    if archivo.stat().st_size <= tope:
        return [archivo]
    partes = []
    with open(archivo, "rb") as e:
        while e.peek(1):
            parte = archivo.with_name(f"{archivo.name}.{len(partes) + 1:03d}")
            resta = tope
            with open(parte, "wb") as s:
                while resta and (datos := e.read(min(resta, 1 << 20))):
                    s.write(datos)
                    resta -= len(datos)
            partes.append(parte)
    archivo.unlink()
    return partes


def contiene(archivo: Path, textos: list[str]) -> str | None:
    """Primer texto que aparezca en los bytes del archivo, sin distinguir mayúsculas ASCII."""
    agujas = [(t, t.encode("utf-8").lower()) for t in textos if t]
    cola, largo = b"", max((len(a) for _, a in agujas), default=1)
    with open(archivo, "rb") as f:
        while datos := f.read(1 << 24):
            zona = cola + datos.lower()
            for texto, aguja in agujas:
                if aguja in zona:
                    return texto
            cola = zona[-largo:]
    return None


def rutas_locales() -> list[str]:
    """Lo que delataría a esta PC: la carpeta personal y la del proyecto."""
    rutas = {str(Path.home()), str(db.RAIZ)}
    return sorted(rutas | {r.replace("\\", "/") for r in rutas} | {r.replace("\\", "\\\\") for r in rutas})


def copia_limpia(origen: Path, destino: Path, prohibidos: list[str] | None = None) -> dict:
    """Copia la base, le quita las rutas de los respaldos y la comprueba."""
    destino.unlink(missing_ok=True)
    fuente = sqlite3.connect(f"{origen.resolve().as_uri()}?mode=ro", uri=True)
    copia = sqlite3.connect(destino, isolation_level=None)
    try:
        fuente.backup(copia)
        copia.execute("UPDATE corrida SET respaldo = NULL")
        copia.execute("DELETE FROM senal_par")      # trabajo intermedio, se recalcula
        copia.execute("PRAGMA journal_mode = DELETE")
        copia.execute("VACUUM")     # sin esto, lo quitado sigue en páginas libres
        if (r := copia.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
            raise PublicacionError(f"la copia no está sana: {r}")
        if copia.execute("PRAGMA foreign_key_check").fetchone():
            raise PublicacionError("la copia tiene referencias rotas")
        cuentas = {}
        for tabla in ("acepcion", "ejemplo", "traduccion", "generacion"):
            cuentas[tabla] = copia.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
    finally:
        copia.close()
        fuente.close()
    if hallado := contiene(destino, rutas_locales() if prohibidos is None else prohibidos):
        destino.unlink()
        raise PublicacionError(f"la copia todavía contiene una ruta local ({hallado})")
    return cuentas


def atribucion(conn: sqlite3.Connection, licencia_datos: str) -> str:
    """ATRIBUCION.md con las fuentes exactas que tiene esta base."""
    filas = [f"| {f['nombre']} | {f['idioma'] or ''} | {f['licencia']} | {f['fecha_volcado'] or ''}"
             f" | {f['url'] or ''} | `{f['sha256'] or ''}` |"
             for f in conn.execute("SELECT * FROM fuente ORDER BY id")]
    modelos = [f"- `{m['modelo']}`, consigna `{m['prompt']}`: {m['n']} respuestas aceptadas."
               for m in conn.execute("SELECT modelo, prompt, COUNT(*) AS n FROM generacion"
                                     " WHERE estado = 'aceptada' GROUP BY 1, 2 ORDER BY 1, 2")]
    return "\n".join([
        "# Atribución", "",
        "Fuentes exactas usadas para generar estos archivos. La suma SHA-256 es la del",
        "archivo descargado (o de los conteos, si la fuente son varios archivos).", "",
        "| Fuente | Idioma | Licencia | Fecha del volcado | Dirección | SHA-256 |",
        "|---|---|---|---|---|---|", *filas, "",
        "## Contenido generado con un modelo de lenguaje", "",
        *(modelos or ["Ninguno."]), "",
        "## Licencia de los datos", "", "```text", licencia_datos.strip(), "```", ""])


def seccion_calidad(readme: str) -> str:
    """La sección del README, con los enlaces relativos pasados al repositorio."""
    m = re.search(r"^## Calidad de los datos\n.*?(?=^## |\Z)", readme.replace("\r\n", "\n"), re.M | re.S)
    if not m:
        raise PublicacionError("el README no tiene la sección «Calidad de los datos»")
    return re.sub(r"\]\((?!https?:|#)", f"]({REPO}/blob/main/", m.group(0)).strip()


def notas(version: str, archivos: list[Path], calidad: str) -> str:
    nombre_db = f"glosa-{version}.db.xz"
    partes = [a.name for a in archivos if a.name.startswith(nombre_db + ".")]
    lineas = [f"# Glosa {version} (versión preliminar)", "",
              "Diccionario abierto español-inglés, organizado por acepción. **Preliminar: el contenido"
              " generado no fue revisado por personas, y faltan los sinónimos y antónimos y parte de"
              " la depuración.**", "",
              "## Qué descargar", "",
              f"- **`glosa-curado-{version}.jsonl.xz`**: para usar el diccionario. Una acepción por"
              " línea, en JSON, sin las formas flexionadas ni las variantes.",
              f"- **`{nombre_db}`**: la base SQLite completa, con todas las marcas y lo descartado.",
              "- **`ATRIBUCION.md`**: fuentes, fechas y licencias. Tiene que acompañar a los datos si"
              " los redistribuís.",
              "- **`SHA256SUMS.txt`**: para comprobar las descargas.", "",
              "Los `.xz` se abren con 7-Zip, con `xz -d` o con el módulo `lzma` de Python."]
    if partes:
        lineas += ["", "La base viene en partes. Para unirlas:", "", "```bash",
                   f"cat {nombre_db}.* > {nombre_db}", "```", "", "En Windows (cmd):", "", "```bat",
                   f"copy /b {'+'.join(partes)} {nombre_db}", "```"]
    return "\n".join(lineas + ["", calidad, "", "## Licencia", "",
                               "Datos bajo CC BY-SA 4.0, derivados de Wiktionary y sus colaboradores."
                               " Código bajo MIT.", ""])


def armar(origen: Path, carpeta: Path, version: str, raiz: Path = db.RAIZ, hilos: int = 0,
          al_avanzar: Callable[[str], None] = lambda _: None,
          prohibidos: list[str] | None = None) -> list[Path]:
    """Genera todos los archivos en `carpeta` y devuelve los que se adjuntan."""
    calidad = seccion_calidad((raiz / "README.md").read_text(encoding="utf-8"))
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"glosa-{version}.db"
    curado = carpeta / f"glosa-curado-{version}.jsonl"
    for viejo in (*carpeta.glob(f"{base.name}*"), *carpeta.glob(f"{curado.name}*")):
        viejo.unlink()      # restos de un armado anterior de la misma versión

    al_avanzar("Copiando y comprobando la base")
    cuentas = copia_limpia(origen, base, prohibidos)
    al_avanzar("Base: " + ", ".join(f"{n} {t}" for t, n in cuentas.items()))
    conn = sqlite3.connect(base)
    conn.row_factory = sqlite3.Row
    try:
        al_avanzar("Exportando el JSONL curado")
        al_avanzar(f"JSONL: {jsonl.exportar(conn, curado, 'curado')} acepciones")
        licencia = raiz / "LICENSE-DATA"
        (carpeta / "ATRIBUCION.md").write_text(
            atribucion(conn, licencia.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    finally:
        conn.close()
    shutil.copyfile(licencia, carpeta / "LICENSE-DATA")
    shutil.copyfile(raiz / "LICENSES" / "CC-BY-SA-4.0.txt", carpeta / "CC-BY-SA-4.0.txt")

    adjuntos = []
    for archivo in (curado, base):
        al_avanzar(f"Comprimiendo {archivo.name}")
        comprimido = archivo.with_name(archivo.name + ".xz")
        huella = sha256_de(archivo)
        comprimir(archivo, comprimido, hilos)
        verificar(comprimido, huella)
        archivo.unlink()
        adjuntos += partir(comprimido)
    adjuntos += [carpeta / n for n in ("ATRIBUCION.md", "LICENSE-DATA", "CC-BY-SA-4.0.txt")]
    sumas = carpeta / "SHA256SUMS.txt"
    sumas.write_text("".join(f"{sha256_de(a)}  {a.name}\n" for a in adjuntos),
                     encoding="utf-8", newline="\n")
    adjuntos.append(sumas)
    (carpeta / "NOTAS.md").write_text(notas(version, adjuntos, calidad), encoding="utf-8", newline="\n")
    return adjuntos


def verificar(comprimido: Path, huella: str) -> None:
    """Descomprime y compara con el original: recién entonces se puede borrar."""
    import hashlib

    h = hashlib.sha256()
    with lzma.open(comprimido, "rb") as f:
        while datos := f.read(1 << 20):
            h.update(datos)
    if h.hexdigest() != huella:
        raise PublicacionError(f"{comprimido.name} no descomprime igual al original")
