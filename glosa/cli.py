"""Línea de comandos de Glosa.

    glosa init                     crea o migra la base y carga los idiomas
    glosa ingest --fuente F --idioma I --archivo RUTA
    glosa run --etapa X            corre una etapa (reanudable)
    glosa pausar                   para la corrida en marcha y libera la placa de video
    glosa reanudar                 sigue las etapas del modelo donde quedaron
    glosa avance                   cuánto va y cuánto falta de las etapas del modelo
    glosa status                   estado de la base y de cada etapa
    glosa dudosos --etapa X        lista para revisar lo que la etapa marcó
    glosa export --nivel N         exporta (completo o curado)
    glosa esquema [--escribir]     muestra o regenera schema/schema.sql
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

from . import __version__, config, control, db, stages, temperatura
from .export import jsonl, publicacion
from .ingest.kaikki import IngestaError

ESQUEMA = db.RAIZ / "schema" / "schema.sql"
CARPETA_RESPALDO = db.RAIZ / "data" / "work" / "respaldos"
CARPETA_TRABAJO = db.RAIZ / "data" / "work"
CARPETA_SALIDA = db.RAIZ / "data" / "out"
FUENTES = ("kaikki", "frecuencia", "otras-traducciones", "wordnet")
TABLAS_STATUS = ("idioma", "fuente", "lema", "entrada_origen", "acepcion_candidata",
                 "marca_candidata", "par_traduccion", "forma", "acepcion", "id_emitido", "relacion", "traduccion", "ejemplo",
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
    if args.fuente == "otras-traducciones":
        return _ingest_otras(conn, args)
    if args.fuente == "frecuencia":
        return _ingest_frecuencia(conn, args)
    from .ingest import wordnet as modulo
    try:
        n = modulo.ingerir(conn, Path(args.archivo), args.idioma)
    except NotImplementedError as exc:
        print(f"Sin implementar: {exc}", file=sys.stderr)
        return 2
    print(f"Ingeridas {n} entradas.")
    return 0


def _ingest_otras(conn, args) -> int:
    from .ingest import otras

    try:
        n = otras.ingerir(conn, Path(args.archivo),
                          lambda a, b: print(f"  {a}/{b} entradas", flush=True))
    except IngestaError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"{n} entradas quedaron con sus traducciones a todos los idiomas.")
    return 0


def _ingest_frecuencia(conn, args) -> int:
    from .ingest import frecuencia

    if args.lista not in frecuencia.LISTAS:
        print(f"Error: falta --lista ({', '.join(frecuencia.LISTAS)})", file=sys.stderr)
        return 2
    try:
        n = frecuencia.ingerir(conn, Path(args.archivo), args.idioma, config.cargar(args.config),
                               args.fecha, args.lista, CARPETA_TRABAJO,
                               lambda n, total: print(f"  {n}/{total} archivos", flush=True))
    except IngestaError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"Frecuencia cargada: {n} entradas de '{args.idioma}' tienen dato.")
    return 0


def cmd_cortes(args) -> int:
    from .ingest import frecuencia

    print("Entradas de una palabra que quedarían con cada mínimo de zipf (no se aplica nada):")
    for idioma, palabras, locuciones, quedan in frecuencia.cortes(_abrir(args), args.zipf):
        print(f"  {idioma}  total {palabras} (más {locuciones} locuciones, sin dato posible)")
        for minimo, n in zip(args.zipf, quedan):
            print(f"      zipf >= {minimo:<4g} {n:>8}  ({100 * n / palabras if palabras else 0:.1f} %)")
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
    try:
        etapa = stages.obtener(args.etapa)
    except KeyError as exc:
        print(exc.args[0], file=sys.stderr)
        return 2
    return _correr(args, [etapa])


def cmd_reanudar(args) -> int:
    args.limite, args.reintentar_errores, args.sin_respaldo = None, False, False
    return _correr(args, [e() for e in stages.ORDEN if e.usa_modelo and e.implementada])


def _correr(args, etapas: list[stages.Etapa]) -> int:
    from .modelo import Modelo

    base = db.ruta_db(args.db)
    modelo = Modelo() if any(e.usa_modelo for e in etapas) else None
    codigo = 0
    try:
        with control.corrida(base):
            control.quitar_pausa(base)
            conn = _abrir(args)
            try:
                trabajo = False     # si la etapa anterior usó la placa
                for etapa in etapas:
                    etapa.modelo = modelo
                    descansar = trabajo and etapa.usa_modelo and bool(etapa.pendientes(conn, 1))
                    parcial, trabajo = _correr_etapa(conn, args, etapa, base, descansar)
                    codigo = max(codigo, parcial)
                    if control.pausa_pedida(base):
                        break
            except KeyboardInterrupt:
                print("\nPausado. Lo hecho quedó guardado; `glosa reanudar` sigue desde acá.")
            except stages.Detener as exc:
                print(f"Corrida detenida: {exc}\nLo hecho quedó guardado.", file=sys.stderr)
                codigo = 3
            finally:
                if modelo:
                    modelo.descargar()
                conn.close()
    except control.YaCorriendo as exc:
        print(f"Error: {exc}. Para frenarla: `glosa pausar`.", file=sys.stderr)
        return 2
    return codigo


def _correr_etapa(conn, args, etapa: stages.Etapa, base: Path,
                  descansar: bool = False) -> tuple[int, bool]:
    """Código de salida y si procesó algo."""
    etapa.cfg = config.cargar(args.config)

    def avance(procesadas: int, errores: int) -> None:
        print(f"  {etapa.nombre}: {procesadas} hechas, {errores} con error", flush=True)

    vigilante = None
    if etapa.usa_modelo and etapa.modelo.cfg.get("gpu"):
        vigilante = temperatura.Vigilante(
            base, etapa.modelo.cfg["gpu"], avisar=lambda texto: print(f"  {texto}", flush=True))

    def pausar() -> bool:
        if vigilante and not control.pausa_pedida(base):
            vigilante.esperar_si_hace_falta()
        return control.pausa_pedida(base)

    if vigilante and descansar:
        vigilante.descansar_entre_etapas()
    try:
        res = stages.ejecutar(
            conn, etapa,
            limite=args.limite,
            reintentar_errores=args.reintentar_errores,
            carpeta_respaldo=None if args.sin_respaldo else CARPETA_RESPALDO,
            al_avanzar=avance,
            pausar=pausar,
        )
    except stages.EtapaNoImplementada as exc:
        print(f"Sin implementar: {exc}", file=sys.stderr)
        return 2, False
    print(f"Etapa {etapa.nombre} v{etapa.version}: {res.procesadas} hechas, "
          f"{res.errores} con error."
          + (" En pausa: `glosa reanudar` sigue desde acá." if res.pausada else ""))
    if res.respaldo:
        print(f"Respaldo: {res.respaldo}")
    return (1 if res.errores else 0), bool(res.procesadas)


def cmd_pausar(args) -> int:
    from .modelo import Modelo

    base = db.ruta_db(args.db)
    if control.corriendo(base):
        control.pedir_pausa(base)
        print("Terminando la entrada en curso...", flush=True)
        if not control.esperar_que_pare(base, args.espera):
            print("La corrida todavía no paró; el pedido de pausa sigue en pie.", file=sys.stderr)
            return 1
        print("Corrida en pausa. Todo lo hecho está guardado.")
    else:
        print("No había ninguna corrida en marcha.")
    if Modelo().descargar():
        print("Placa de video liberada.")
    return 0


def cmd_avance(args) -> int:
    base = db.ruta_db(args.db)
    conn = db.conectar(args.db, migrar_ahora=False)
    corriendo = control.corriendo(base)
    termico = temperatura.registro(base)
    pausas = termico["pausas"]
    if corriendo and pausas and not pausas[-1]["hasta"]:
        print("En espera: la placa de video se está enfriando. Sigue sola.")
    else:
        print("Corriendo ahora." if corriendo else "Sin corrida en marcha.")
    for clase in stages.ORDEN:
        etapa = clase()
        if not (etapa.usa_modelo and etapa.implementada):
            continue
        c = etapa.contar(conn)
        listas = c["hecho"] + c["error"]
        linea = (f"  {etapa.nombre:<22} {listas}/{c['total']}"
                 f" ({100 * listas / c['total'] if c['total'] else 0:.1f} %), {c['error']} con error,"
                 f" faltan {c['pendiente']}")
        ritmo = _segundos_por_entidad(conn, etapa)
        if ritmo and c["pendiente"]:
            linea += f", unas {ritmo * c['pendiente'] / 3600:.1f} h al ritmo actual"
        print(linea)
    _mostrar_temperatura(termico)
    return 0


def _mostrar_temperatura(termico: dict) -> None:
    ahora, medio = temperatura.leer()
    linea = f"  Placa de video: {ahora:.0f} °C ({medio})" if ahora is not None else (
        "  Placa de video: no se puede leer la temperatura")
    if termico["maxima"] is not None:
        linea += f", máxima {termico['maxima']:.0f} °C ({_hora(termico['maxima_en'])})"
    pausas = termico["pausas"]
    print(f"{linea}, {sum(not p.get('entre_etapas') for p in pausas)} pausas por temperatura")
    if c := termico["limites"]:
        cfg = c["config"]
        sigue = cfg["reanuda_si_demora"] if c["cambio_en"] else cfg["reanuda"]
        print(f"    Frena a {cfg['pausa']:.0f} °C y sigue a {sigue:.0f} °C. En espera por calor: "
              f"{c['espera'] / 60:.0f} min en {c['trabajo'] / 3600:.1f} h de trabajo")
        if c["cambio_en"]:
            print(f"    El {_hora(c['cambio_en'])} pasó de seguir a {cfg['reanuda']:.0f} °C a "
                  f"{sigue:.0f} °C, porque las esperas superaron el {cfg['demora_maxima']:.0%}")
    if termico["nvml_fallo_en"]:
        print(f"    NVML falló por última vez el {_hora(termico['nvml_fallo_en'])}; se usó nvidia-smi")
    for p in pausas[-5:]:
        grados = "sin lectura" if p["temperatura"] is None else f"{p['temperatura']:.0f} °C"
        print(f"    {_hora(p['desde'])}  {grados}, "
              + ("descanso entre etapas, " if p.get("entre_etapas") else "")
              + (f"hasta {_hora(p['hasta'])}" if p["hasta"] else "sin cierre"))


def _hora(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m %H:%M:%S")


def _segundos_por_entidad(conn, etapa: stages.Etapa) -> float | None:
    """Ritmo de las últimas 2.000 entidades, sin contar las pausas (huecos de más de 1 min)."""
    marcas = [f[0] for f in conn.execute(
        "SELECT CAST(strftime('%s', actualizado_en) AS INTEGER) FROM etapa_estado"
        " WHERE etapa = ? AND version = ? ORDER BY actualizado_en DESC LIMIT 2000",
        (etapa.nombre, etapa.version))]
    huecos = [a - b for a, b in zip(marcas, marcas[1:]) if a - b <= 60]
    return sum(huecos) / len(huecos) if len(huecos) >= 10 else None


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
    n = jsonl.exportar(conn, destino, args.nivel, args.zipf_minimo)
    print(f"Exportadas {n} acepciones ({args.nivel}) a {destino}.")
    return 0


def cmd_publicar(args) -> int:
    origen = db.ruta_db(args.db)
    carpeta = Path(args.salida) if args.salida else CARPETA_SALIDA / f"release-{args.version_datos}"
    try:
        adjuntos = publicacion.armar(origen, carpeta, args.version_datos,
                                     al_avanzar=lambda m: print(f"  {m}", flush=True))
    except (publicacion.PublicacionError, OSError, db.sqlite3.Error) as e:
        print(f"No se armó: {e}", file=sys.stderr)
        return 1
    print(f"Listo en {carpeta} (no se publicó nada):")
    for a in adjuntos:
        print(f"  {a.stat().st_size / 1e6:10.1f} MB  {a.name}")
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
    s.add_argument("--lista", help="para frecuencia: subtitulos, wikipedia o libros")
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

    s = sub.add_parser("pausar", help="para la corrida en marcha y libera la placa de video")
    s.add_argument("--espera", type=float, default=120, help="segundos a esperar (120)")
    s.set_defaults(func=cmd_pausar)

    sub.add_parser("reanudar", help="sigue las etapas del modelo local donde quedaron"
                   ).set_defaults(func=cmd_reanudar)
    sub.add_parser("avance", help="cuánto va y cuánto falta de las etapas del modelo"
                   ).set_defaults(func=cmd_avance)

    sub.add_parser("status", help="estado de la base y las etapas").set_defaults(func=cmd_status)

    s = sub.add_parser("cortes", help="cuántas entradas quedarían con cada corte de frecuencia")
    s.add_argument("--zipf", type=float, nargs="+", default=[1, 2, 3])
    s.set_defaults(func=cmd_cortes)

    s = sub.add_parser("dudosos", help="lista los lemas que una etapa marcó para revisar")
    s.add_argument("--etapa", required=True)
    s.add_argument("--salida", help="archivo CSV (por defecto data/out/dudosos-<etapa>.csv)")
    s.set_defaults(func=cmd_dudosos)

    s = sub.add_parser("export", help="exporta la base")
    s.add_argument("--nivel", choices=jsonl.NIVELES, default="completo")
    s.add_argument("--zipf-minimo", type=float,
                   help="dejar afuera las palabras menos frecuentes (las locuciones quedan)")
    s.add_argument("--formato", choices=("jsonl", "sqlite", "tesela"), default="jsonl")
    s.add_argument("--salida", help="archivo de salida")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("publicar", help="arma los archivos de una Release, sin publicarla")
    s.add_argument("--version-datos", default=__version__)
    s.add_argument("--salida", help="carpeta (por defecto data/out/release-<versión>)")
    s.set_defaults(func=cmd_publicar)

    s = sub.add_parser("esquema", help="muestra o regenera schema/schema.sql")
    s.add_argument("--escribir", action="store_true")
    s.set_defaults(func=cmd_esquema)
    return p


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
