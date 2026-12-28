from __future__ import annotations

import json
import lzma
import sqlite3

import pytest

from glosa import db
from glosa.export import publicacion as pub

README = "# G\n\n## Calidad de los datos\n\nVer [consignas](prompts/) y [x](https://e.org).\n\n## Uso\n\nno va\n"
SECRETO = r"C:\Carpeta\de\alguien"


@pytest.fixture
def raiz(tmp_path):
    r = tmp_path / "raiz"
    (r / "LICENSES").mkdir(parents=True)
    (r / "README.md").write_text(README, encoding="utf-8")
    (r / "LICENSE-DATA").write_text("Licencia", encoding="utf-8")
    (r / "LICENSES" / "CC-BY-SA-4.0.txt").write_text("CC", encoding="utf-8")
    return r


@pytest.fixture
def origen(con_datos, tmp_path):
    con_datos.agregar("verde", "Del color de la hierba.")
    with db.transaccion(con_datos):
        con_datos.execute("INSERT INTO corrida (etapa, version, respaldo) VALUES ('x', '1', ?)",
                          (SECRETO + r"\glosa.db",))
    return db.respaldar(con_datos, tmp_path / "resp", "t")


def test_armar(origen, raiz, tmp_path):
    antes = origen.read_bytes()
    carpeta = tmp_path / "sale"
    adjuntos = pub.armar(origen, carpeta, "9.9", raiz, hilos=2, prohibidos=[SECRETO])
    assert origen.read_bytes() == antes
    nombres = {a.name for a in adjuntos}
    assert {"glosa-9.9.db.xz", "glosa-curado-9.9.jsonl.xz", "ATRIBUCION.md", "SHA256SUMS.txt"} <= nombres
    assert "NOTAS.md" not in nombres
    base = tmp_path / "b.db"
    base.write_bytes(lzma.decompress((carpeta / "glosa-9.9.db.xz").read_bytes()))
    assert SECRETO.encode() not in base.read_bytes()
    conn = sqlite3.connect(base)
    assert conn.execute("SELECT COUNT(*), COUNT(respaldo) FROM corrida").fetchone() == (1, 0)
    conn.close()
    fila = json.loads(lzma.decompress((carpeta / "glosa-curado-9.9.jsonl.xz").read_bytes()))
    assert fila["lema"] == "verde"
    for linea in (carpeta / "SHA256SUMS.txt").read_text().splitlines():
        huella, nombre = linea.split("  ")
        assert pub.sha256_de(carpeta / nombre) == huella
    texto = (carpeta / "NOTAS.md").read_text(encoding="utf-8")
    assert f"[consignas]({pub.REPO}/blob/main/prompts/)" in texto
    assert "[x](https://e.org)" in texto and "no va" not in texto
    pub.armar(origen, carpeta, "9.9", raiz, hilos=2, prohibidos=[SECRETO])     # se puede repetir


def test_ruta_local_en_otra_tabla_frena(origen, tmp_path):
    conn = sqlite3.connect(origen)
    conn.execute("UPDATE acepcion SET definicion = ?", (SECRETO.upper(),))
    conn.commit()
    conn.close()
    with pytest.raises(pub.PublicacionError, match="ruta local"):
        pub.copia_limpia(origen, tmp_path / "c.db", [SECRETO])
    assert not (tmp_path / "c.db").exists()


def test_comprimir_y_partir(tmp_path):
    datos = bytes(range(256)) * 50
    f = tmp_path / "a"
    f.write_bytes(datos)
    pub.comprimir(f, tmp_path / "a.xz", hilos=3, bloque=1000)
    todo = (tmp_path / "a.xz").read_bytes()
    assert lzma.decompress(todo) == datos
    pub.verificar(tmp_path / "a.xz", pub.sha256_de(f))
    with pytest.raises(pub.PublicacionError):
        pub.verificar(tmp_path / "a.xz", "0")
    partes = pub.partir(tmp_path / "a.xz", tope=len(todo) // 2 - 1)
    assert [p.suffix for p in partes] == [".001", ".002", ".003"]
    assert b"".join(p.read_bytes() for p in partes) == todo
    assert not (tmp_path / "a.xz").exists()
    texto = pub.notas("1", [tmp_path / "glosa-1.db.xz.001", tmp_path / "glosa-1.db.xz.002"], "c")
    assert "copy /b glosa-1.db.xz.001+glosa-1.db.xz.002 glosa-1.db.xz" in texto


def test_contiene_entre_bloques(tmp_path):
    f = tmp_path / "a"
    f.write_bytes(b"x" * ((1 << 24) - 3) + b"SeCreto")
    assert pub.contiene(f, ["secreto"]) == "secreto"
    assert pub.contiene(f, ["otro"]) is None
