"""Línea de comandos de Glosa.

    glosa init                     crea o migra la base y carga los idiomas
    glosa ingest --fuente F --idioma I --archivo RUTA
    glosa run --etapa X            corre una etapa (reanudable)
    glosa status                   estado de la base y de cada etapa
    glosa dudosos --etapa X        lista para revisar lo que la etapa marcó
    glosa export --nivel N         exporta (completo o curado)
    glosa esquema [--escribir]     muestra o regenera schema/schema.sql
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from . import __version__, config, db, stages
from .export import jsonl
from .ingest.kaikki import IngestaError

ESQUEMA = db.RAIZ / "schema" / "schema.sql"
CARPETA_RESPALDO = db.RAIZ / "data" / "work" / "respaldos"
CARPETA_SALIDA = db.RAIZ / "data" / "out"
FUENTES = ("kaikki", "frecuencia", "wordnet")
TABLAS_STATUS = ("idioma", "fuente", "lema", "entrada_origen", "acepcion_candidata",
                 "forma", "acepcion", "id_emitido", "relacion", "traduccion", "ejemplo",
                 "depuracion", "generacion")


def _abrir(args) -> "db.sqlite3.Connection":
    conn = db.conectar(args.db)
    cfg = config.cargar(args.config)
    with db.transaccion(conn):
        config.sincronizar_idiomas(conn, cfg)
    return conn


def cmd_init(args) -> int:
    conn = _abrir(args)
    print(f"Base lista en {db.ruta_db(args.db)} (esquema v{db.version_esquema(conn)}).")
    return 0


def cmd_ingest(args) -> int:
    conn = _abrir(args)
    if args.fuente == "kaikki":
        return _ingest_kaikki(conn, args)
    if args.fuente == "frecuencia":
        from .ingest import frecuencia as modulo
    else:
        from .ingest import wordnet as modulo
    try:
        n = modulo.ingerir(conn, Path(args.archivo), args.idioma)
    except NotImplementedError as exc:
        print(f"Sin implementar: {exc}", file=sys.stderr)
        return 2
    print(f"Ingeridas {n} entradas.")
    return 0


def _ingest_kaikki(conn, args) -> int:
    from .ingest import kaikki

    def avance(e: kaikki.Estado) -> None:
        print(f"  {e.lineas} líneas leídas, {e.entradas} entradas, {e.candidatas} acepciones,"
              f" {e.errores} con error", flush=True)

    try:
        est = kaikki.ingerir(conn, Path(args.archivo), args.idioma, cfg=config.cargar(args.config),
                             fecha=args.fecha, limite=args.limite, al_avanzar=avance)
    except IngestaError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"Ingesta {'completa' if est.completa else 'parcial (volver a correr para seguir)'}: "
          f"{est.entradas} entradas, {est.candidatas} acepciones candidatas, "
          f"{est.errores} con error.")
    for detalle in est.detalle_errores:
        print(f"  {detalle}", file=sys.stderr)
    if est.completa and not args.sin_respaldo:
        print(f"Respaldo: {db.respaldar(conn, CARPETA_RESPALDO, f'ingest-{args.idioma}')}")
    return 1 if est.errores else 0


def cmd_run(args) -> int:
    conn = _abrir(args)
    try:
        etapa = stages.obtener(args.etapa)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 2
    etapa.cfg = config.cargar(args.config)

    def avance(procesadas: int, errores: int) -> None:
        print(f"  {etapa.nombre}: {procesadas} hechas, {errores} con error", flush=True)

    try:
        res = stages.ejecutar(
            conn, etapa,
            limite=args.limite,
            reintentar_errores=args.reintentar_errores,
            carpeta_respaldo=None if args.sin_respaldo else CARPETA_RESPALDO,
            al_avanzar=avance,
        )
    except stages.EtapaNoImplementada as exc:
        print(f"Sin implementar: {exc}", file=sys.stderr)
        return 2
    print(f"Etapa {etapa.nombre} v{etapa.version}: {res.procesadas} hechas, "
          f"{res.errores} con error.")
    if res.respaldo:
        print(f"Respaldo: {res.respaldo}")
    return 1 if res.errores else 0


def cmd_dudosos(args) -> int:
    """CSV con los lemas marcados 'revisar' por una etapa, y su conteo."""
    conn = _abrir(args)
    destino = Path(args.salida) if args.salida else (
        CARPETA_SALIDA / f"dudosos-{args.etapa}.csv")
    destino.parent.mkdir(parents=True, exist_ok=True)
    cuenta: dict[tuple[str, str], int] = {}
    # utf-8-sig: para que Excel reconozca las tildes.
    with open(destino, "w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(("idioma", "criterio", "palabra", "categoria", "detalle"))
        for fila in conn.execute(
            "SELECT l.idioma, d.criterio, l.forma, l.pos, d.detalle FROM depuracion d"
            " JOIN lema l ON l.id = CAST(d.entidad_id AS INTEGER)"
            " WHERE d.entidad = 'lema' AND d.efecto = 'revisar' AND d.etapa = ?"
            " ORDER BY l.idioma, d.criterio, l.forma", (args.etapa,)):
            escritor.writerow(tuple(fila))
            cuenta[fila[0], fila[1]] = cuenta.get((fila[0], fila[1]), 0) + 1
    for (idioma, criterio), n in cuenta.items():
        print(f"  {idioma}  {criterio:<22} {n:>8}")
    print(f"{sum(cuenta.values())} casos en {destino}.")
    return 0


def cmd_status(args) -> int:
    conn = _abrir(args)
    print(f"Glosa {__version__} · base {db.ruta_db(args.db)} · esquema v{db.version_esquema(conn)}")
    print("\nTablas:")
    for t in TABLAS_STATUS:
        n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t:<18} {n:>10}")
    print("\nEtapas:")
    for clase in stages.ORDEN:
        etapa = clase()
        if not etapa.implementada:
            print(f"  {etapa.nombre:<22} sin implementar")
            continue
        c = etapa.contar(conn)
        print(f"  {etapa.nombre:<22} v{etapa.version}  {c['hecho']}/{c['total']} hechas,"
              f" {c['error']} con error, {c['pendiente']} pendientes")
    return 0


def cmd_export(args) -> int:
    conn = _abrir(args)
    if args.formato != "jsonl":
        print(f"Sin implementar: el formato '{args.formato}' llega con la etapa de "
              "publicación.", file=sys.stderr)
        return 2
    destino = Path(args.salida) if args.salida else (
        CARPETA_SALIDA / f"glosa-{args.nivel}-{__version__}.jsonl")
    n = jsonl.exportar(conn, destino, args.nivel)
    print(f"Exportadas {n} acepciones ({args.nivel}) a {destino}.")
    return 0


def cmd_esquema(args) -> int:
    conn = db.conectar(":memory:")
    texto = db.volcar_esquema(conn)
    if args.escribir:
        ESQUEMA.parent.mkdir(parents=True, exist_ok=True)
        ESQUEMA.write_text(texto, encoding="utf-8", newline="\n")
        print(f"Escrito {ESQUEMA}.")
    else:
        sys.stdout.write(texto)
    return 0


def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="glosa", description="Diccionario abierto por acepción.")
    p.add_argument("--version", action="version", version=f"glosa {__version__}")
    p.add_argument("--db", help="ruta de la base (por defecto data/work/glosa.db o $GLOSA_DB)")
    p.add_argument("--config", help="ruta de idiomas.yaml (por defecto config/idiomas.yaml)")
    sub = p.add_subparsers(dest="comando", required=True)

    sub.add_parser("init", help="crea o migra la base").set_defaults(func=cmd_init)

    s = sub.add_parser("ingest", help="ingiere una fuente descargada en data/raw/")
    s.add_argument("--fuente", choices=FUENTES, required=True)
    s.add_argument("--idioma", required=True)
    s.add_argument("--archivo", required=True, help=".jsonl o .jsonl.gz")
    s.add_argument("--fecha", help="fecha del volcado (por defecto, la del nombre del archivo)")
    s.add_argument("--limite", type=int, help="leer como máximo N líneas en esta corrida")
    s.add_argument("--sin-respaldo", action="store_true", help="no copiar la base al terminar")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("run", help="corre una etapa; retoma donde quedó")
    s.add_argument("--etapa", required=True, help=", ".join(stages.REGISTRO))
    s.add_argument("--limite", type=int, help="procesar como máximo N entidades")
    s.add_argument("--reintentar-errores", action="store_true")
    s.add_argument("--sin-respaldo", action="store_true", help="no copiar la base al cerrar")
    s.set_defaults(func=cmd_run)

    sub.add_parser("status", help="estado de la base y las etapas").set_defaults(func=cmd_status)

    s = sub.add_parser("dudosos", help="lista los lemas que una etapa marcó para revisar")
    s.add_argument("--etapa", required=True)
    s.add_argument("--salida", help="archivo CSV (por defecto data/out/dudosos-<etapa>.csv)")
    s.set_defaults(func=cmd_dudosos)

    s = sub.add_parser("export", help="exporta la base")
    s.add_argument("--nivel", choices=jsonl.NIVELES, default="completo")
    s.add_argument("--formato", choices=("jsonl", "sqlite", "tesela"), default="jsonl")
    s.add_argument("--salida", help="archivo de salida")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("esquema", help="muestra o regenera schema/schema.sql")
    s.add_argument("--escribir", action="store_true")
    s.set_defaults(func=cmd_esquema)
    return p


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
