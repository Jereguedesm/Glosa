# Ingesta en la PC

La descarga de volcados y el procesamiento pesado corren en una PC con disco local, no en la nube.

## Qué hace falta

- Python 3.11 o superior.
- Unos 15-20 GB libres en disco local para volcados, base de trabajo y respaldos (órdenes de magnitud: 1-3 GB por volcado de Wiktionary, la base de trabajo unos GB, el modelo local unos 5 GB).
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

2. Bajar a `data/raw/` las extracciones de kaikki.org (formato JSONL, una entrada por línea):
   - Wiktionary en español (definiciones en español): desde la sección de la edición en español de kaikki.org.
   - Wiktionary en inglés (definiciones en inglés y tablas de traducción): desde la sección principal de kaikki.org.

   Anotar la fecha del volcado que figura en la página. La ingesta calcula y guarda el sha256 de cada archivo.

3. Implementar y correr la ingesta (`glosa/ingest/kaikki.py` documenta el plan) y después las etapas en orden, revisando `glosa status` entre una y otra.

## Si se corta la luz

Volver a correr el mismo comando. La ingesta y las etapas retoman donde quedaron. Si la base llegara a dañarse (no debería, con WAL y `synchronous=FULL`), el último respaldo está en `data/work/respaldos/`.
