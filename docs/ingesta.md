# Ingesta en la PC

La descarga de volcados y el procesamiento pesado corren en una PC con disco local, no en la nube.

## Qué hace falta

- Python 3.11 o superior.
- Unos 25-30 GB libres en disco local para volcados, base de trabajo y respaldos (órdenes de magnitud: 0,1 GB el volcado en español y 3 GB el volcado en inglés, comprimidos, la base de trabajo unos GB, el modelo local unos 5 GB).
- Para las etapas del modelo: Ollama con un modelo de ~8B. Se instala recién cuando se llegue a esas etapas.

La carpeta `data/` no puede estar en OneDrive, Dropbox, Google Drive ni en una unidad de red: SQLite en modo WAL necesita un disco local.

## Pasos

1. Clonar el repo e instalar en un entorno virtual:

   ```bash
   git clone https://github.com/Jereguedesm/glosa
   cd glosa
   python -m venv .venv
   .venv\Scripts\activate
   pip install -e ".[dev]"
   pytest
   glosa init
   ```

2. Bajar a `data/raw/` las extracciones de kaikki.org (formato JSONL, una entrada por línea). Conviene la versión `.gz`: la ingesta la lee sin descomprimirla en disco, y la de inglés ocupa unos 25 GB descomprimida.
   - Wiktionary en español (definiciones en español): <https://kaikki.org/eswiktionary/rawdata.html>.
   - Wiktionary en inglés (definiciones en inglés y tablas de traducción): <https://kaikki.org/dictionary/rawdata.html>.

   Poner en el nombre del archivo la fecha del volcado que figura en la página (o pasarla con `--fecha`). La ingesta calcula y guarda el sha256 de cada archivo.

3. Correr la ingesta:

   ```bash
   glosa ingest --fuente kaikki --idioma es --archivo data/raw/es-wiktionary-2026-12-01.jsonl.gz
   glosa ingest --fuente kaikki --idioma en --archivo data/raw/en-wiktionary-2026-10-01.jsonl.gz
   ```

   Para probar con una muestra, usar otra base: `glosa --db prueba.db ingest ... --limite 60000`.

4. Correr las etapas en orden, revisando `glosa status` entre una y otra.

## Si se corta la luz

Volver a correr el mismo comando. La ingesta y las etapas retoman donde quedaron. Si la base llegara a dañarse (no debería, con WAL y `synchronous=FULL`), el último respaldo está en `data/work/respaldos/`.
