from __future__ import annotations

import pytest

from glosa import db, stages
from glosa.stages.base import Etapa


class Contadora(Etapa):
    """Etapa de prueba: cuenta cuántas veces procesa cada acepción y puede
    simular un corte de luz al llegar a cierta entidad."""

    nombre = "contadora"
    version = "1"
    entidades_sql = "SELECT id FROM acepcion ORDER BY id"

    def __init__(self, cortar_en: int | None = None, fallar: set[str] | None = None):
        self.cortar_en = cortar_en
        self.fallar = fallar or set()
        self.vistas = 0

    def procesar(self, conn, entidad_id):
        self.vistas += 1
        if self.cortar_en is not None and self.vistas == self.cortar_en:
            # Escribe algo y "se corta la luz" antes de confirmar.
            conn.execute("UPDATE acepcion SET etiqueta = 'a medias' WHERE id = ?", (entidad_id,))
            raise KeyboardInterrupt("corte simulado")
        if entidad_id in self.fallar:
            raise ValueError("dato roto")
        conn.execute(
            "UPDATE acepcion SET orden = orden + 1 WHERE id = ?", (entidad_id,))


def _poblar(conn, n=25):
    return [conn.agregar(f"palabra{i}", f"Definición número {i}.") for i in range(n)]


def test_reanuda_tras_corte_sin_duplicar(con_datos):
    conn = con_datos
    _poblar(conn)
    with pytest.raises(KeyboardInterrupt):
        stages.ejecutar(conn, Contadora(cortar_en=11))
    # Las 10 primeras quedaron hechas; la 11 se revirtió entera.
    assert conn.execute("SELECT COUNT(*) FROM etapa_estado WHERE etapa='contadora'").fetchone()[0] == 10
    assert conn.execute("SELECT COUNT(*) FROM acepcion WHERE etiqueta = 'a medias'").fetchone()[0] == 0

    res = stages.ejecutar(conn, Contadora())
    assert res.procesadas == 15
    # Cada acepción procesada exactamente una vez en total.
    ordenes = [f[0] for f in conn.execute("SELECT orden FROM acepcion")]
    assert ordenes == [1] * 25


def test_segunda_corrida_no_hace_nada(con_datos):
    conn = con_datos
    _poblar(conn, 5)
    assert stages.ejecutar(conn, Contadora()).procesadas == 5
    assert stages.ejecutar(conn, Contadora()).procesadas == 0


def test_errores_se_registran_y_se_reintentan(con_datos):
    conn = con_datos
    aids = _poblar(conn, 6)
    malo = aids[2]
    res = stages.ejecutar(conn, Contadora(fallar={malo}))
    assert (res.procesadas, res.errores) == (5, 1)
    estado, detalle = conn.execute(
        "SELECT estado, detalle FROM etapa_estado WHERE etapa='contadora' AND entidad_id=?",
        (malo,)).fetchone()
    assert estado == "error" and "dato roto" in detalle
    # Sin --reintentar-errores, no se vuelve a intentar.
    assert stages.ejecutar(conn, Contadora()).procesadas == 0
    res = stages.ejecutar(conn, Contadora(), reintentar_errores=True)
    assert (res.procesadas, res.errores) == (1, 0)


def test_cambio_de_version_reprocesa(con_datos):
    conn = con_datos
    _poblar(conn, 4)
    stages.ejecutar(conn, Contadora())
    nueva = Contadora()
    nueva.version = "2"
    assert stages.ejecutar(conn, nueva).procesadas == 4


def test_limite(con_datos):
    conn = con_datos
    _poblar(conn, 10)
    assert stages.ejecutar(conn, Contadora(), limite=3).procesadas == 3
    assert Contadora().contar(conn)["pendiente"] == 7


def test_respaldo_al_cerrar(con_datos, tmp_path):
    conn = con_datos
    _poblar(conn, 2)
    res = stages.ejecutar(conn, Contadora(), carpeta_respaldo=tmp_path / "resp")
    assert res.respaldo is not None and res.respaldo.exists()


def test_corrida_queda_registrada(con_datos):
    conn = con_datos
    _poblar(conn, 3)
    stages.ejecutar(conn, Contadora())
    fila = conn.execute("SELECT procesadas, terminada_en FROM corrida WHERE etapa='contadora'").fetchone()
    assert fila["procesadas"] == 3 and fila["terminada_en"]


def test_etapa_no_implementada(conn):
    with pytest.raises(stages.EtapaNoImplementada):
        stages.ejecutar(conn, stages.obtener("relaciones"))


def test_registro_completo():
    nombres = list(stages.REGISTRO)
    assert len(nombres) == len(set(nombres))
    assert "circulares" in nombres
    with pytest.raises(KeyError):
        stages.obtener("no_existe")
