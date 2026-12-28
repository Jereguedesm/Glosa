"""Google Books Ngram v3 (1-grams): resume los archivos .gz sin descomprimirlos a disco.

Cada línea trae una palabra y sus conteos por año: "palabra<TAB>1950,31,20<TAB>...".
Solo se cuentan las palabras del diccionario y los años desde DESDE, para medir el uso
moderno. Cada archivo deja su resumen en una carpeta: si se corta, sigue por el próximo.
"""

from __future__ import annotations

import gzip
import hashlib
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Callable

DESDE = 1950
_vocabulario: frozenset[str] = frozenset()


def _iniciar(ruta_vocabulario: str) -> None:
    global _vocabulario
    _vocabulario = frozenset(Path(ruta_vocabulario).read_text(encoding="utf-8").split("\n"))


def _resumir(carpeta: str, archivo: str) -> str:
    destino = Path(carpeta) / (Path(archivo).name + ".tsv")
    if destino.exists():
        return archivo
    cuentas: dict[str, int] = {}
    with gzip.open(archivo, "rb") as f:
        for linea in f:
            corte = linea.find(b"\t")
            cabeza = linea[:corte]
            if b"_" in cabeza:      # "canto_NOUN": la misma palabra, repetida por categoría
                continue
            palabra = cabeza.decode("utf-8", "replace").casefold()
            if palabra not in _vocabulario:
                continue
            n = 0
            for dato in reversed(linea[corte + 1:].split(b"\t")):   # años en orden creciente
                anio, veces, _ = dato.split(b",")
                if int(anio) < DESDE:
                    break
                n += int(veces)
            if n:
                cuentas[palabra] = cuentas.get(palabra, 0) + n
    tmp = destino.with_suffix(".tmp")
    tmp.write_text("".join(f"{p}\t{n}\n" for p, n in cuentas.items()), encoding="utf-8")
    tmp.replace(destino)
    return archivo


def leer_total(ruta: Path) -> int:
    """Archivo totalcounts-1: "año,palabras,páginas,libros" separados por tabuladores."""
    datos = (d.split(",") for d in ruta.read_text(encoding="utf-8").split("\t") if d.strip())
    return sum(int(d[1]) for d in datos if int(d[0]) >= DESDE)


def contar(archivos: list[Path], vocabulario: set[str], trabajo: Path, procesos: int = 4,
           al_avanzar: Callable[[int, int], None] | None = None) -> dict[str, int]:
    texto = "\n".join(sorted(vocabulario))
    # La carpeta lleva la huella del vocabulario: si el diccionario cambia, se rehace.
    carpeta = trabajo / f"ngrams-{hashlib.sha256(f'{DESDE}{texto}'.encode()).hexdigest()[:12]}"
    carpeta.mkdir(parents=True, exist_ok=True)
    lista = carpeta / "vocabulario.txt"
    lista.write_text(texto, encoding="utf-8", newline="\n")
    with ProcessPoolExecutor(procesos, initializer=_iniciar, initargs=(str(lista),)) as grupo:
        for n, _ in enumerate(grupo.map(partial(_resumir, str(carpeta)), map(str, archivos)), 1):
            if al_avanzar:
                al_avanzar(n, len(archivos))
    cuentas: dict[str, int] = {}
    for a in archivos:
        for linea in (carpeta / f"{a.name}.tsv").read_text(encoding="utf-8").splitlines():
            palabra, n = linea.split("\t")
            cuentas[palabra] = cuentas.get(palabra, 0) + int(n)
    return cuentas
