# Glosa

Diccionario abierto español-inglés, indexado por acepción y depurado.

Glosa toma el contenido de Wiktionary, lo ordena por **acepción** (no por palabra), le da a cada acepción un identificador propio y estable, enlaza sinónimos, antónimos y equivalencias entre idiomas acepción por acepción, y marca el ruido en vez de borrarlo. Está pensado para integrarse a [Tesela](https://github.com/Jereguedesm/Tesela) y para sumar más idiomas (alemán, portugués) sin rehacer nada.

> **Estado:** esqueleto. Están el esquema de la base, los IDs, el motor de etapas reanudable, la línea de comandos, la ingesta de Wiktionary, la separación de formas y variantes, la detección de definiciones circulares y el export JSONL. El resto de las etapas todavía no está implementado. Ver [Hoja de ruta](#hoja-de-ruta).

## Qué lo distingue

- **Una entrada por acepción.** "Banco" (asiento) y "banco" (entidad financiera) son entradas distintas, con sus propios sinónimos y traducciones.
- **IDs opacos y fijos.** Cada acepción tiene un ID aleatorio de 8 caracteres (`k3x9m2qa`) que no cambia nunca y no se reutiliza, aunque la acepción se descarte. Un volcado nuevo de Wiktionary no renumera nada.
- **Equivalencias con calidad explícita.** Cada traducción dice si es *directa* (mismo sentido), *léxica* (alcance más amplio o más estrecho) o *cultural* (función análoga en otra cultura), según las categorías de [OntoLex vartrans](https://www.w3.org/2016/05/ontolex/#translation-as-a-relation-between-senses). El cambio de registro se marca aparte. Siempre se busca un equivalente, aunque no sea perfecto.
- **Definiciones en el idioma de cada palabra**, en español general. Los regionalismos y el registro son marcas descriptivas, no juicios.
- **Depuración con criterios medibles.** Nada se borra: se marca con su motivo. Hay dos exports, *completo* y *curado*, y los criterios están documentados en [docs/depuracion.md](docs/depuracion.md).
- **Circulares corregidas.** "Apabullante: que apabulla" se detecta por código y se reescribe con un modelo local, con cada texto generado marcado como tal.
- **A prueba de cortes de luz.** SQLite en modo WAL, una transacción por entrada y etapas que retoman donde quedaron.

## Uso

Requiere Python 3.11 o superior.

```bash
git clone https://github.com/Jereguedesm/glosa
cd glosa
python -m venv .venv
# Windows: .venv\Scripts\activate   ·   Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

glosa init                         # crea data/work/glosa.db
glosa status                       # estado de la base y de cada etapa
glosa run --etapa circulares       # corre una etapa; si se corta, se vuelve a correr y retoma
glosa export --nivel curado        # escribe data/out/glosa-curado-<versión>.jsonl
pytest                             # tests
```

Comandos:

| Comando | Qué hace |
|---|---|
| `glosa init` | Crea o migra la base y carga los idiomas de `config/idiomas.yaml`. |
| `glosa ingest --fuente F --idioma I --archivo RUTA` | Ingiere un volcado ya descargado en `data/raw/` (`.jsonl` o `.jsonl.gz`); si se corta, retoma. Fuentes: `kaikki` y, después de la etapa `normalizacion`, `frecuencia` (con `--lista subtitulos`, `wikipedia` o `libros`); `wordnet` está pendiente. Opciones: `--fecha`, `--limite N` (líneas), `--sin-respaldo`. |
| `glosa run --etapa X` | Corre una etapa. Opciones: `--limite N`, `--reintentar-errores`, `--sin-respaldo`. |
| `glosa dudosos --etapa X` | Escribe un CSV con los lemas que la etapa marcó para revisar, con su conteo. |
| `glosa pausar` | Termina la entrada en curso, para la corrida y libera la placa de video. |
| `glosa reanudar` | Sigue las etapas del modelo local donde quedaron. |
| `glosa avance` | Cuánto va, cuánto falta y cuántas horas quedan de las etapas del modelo. |
| `glosa cortes [--zipf 1 2 3]` | Cuántas entradas quedarían con cada corte de frecuencia. Para aplicarlo: `glosa export --zipf-minimo N`. |
| `glosa status` | Cuenta filas y muestra cuántas entidades hizo, falló o tiene pendientes cada etapa. |
| `glosa export --nivel completo\|curado` | Exporta a JSONL (SQLite y el formato de Tesela llegan después). |
| `glosa esquema --escribir` | Regenera `schema/schema.sql` desde las migraciones. |

La base vive en `data/work/glosa.db` (o en `--db` / `$GLOSA_DB`). Tiene que estar en un disco local, fuera de carpetas sincronizadas como OneDrive o Dropbox.

## Pausar y retomar

Las etapas del modelo local tardan muchas horas y se pueden cortar cuando haga falta. En Windows alcanza con doble clic en los archivos de `accesos/`: **Pausar Glosa**, **Reanudar Glosa** y **Avance de Glosa**. Hacen lo mismo que `glosa pausar`, `glosa reanudar` y `glosa avance`.

- Cada respuesta se guarda en disco apenas pasa los controles. Al reanudar se sigue por la primera entrada pendiente.
- Al pausar se termina la entrada en curso y se descarga el modelo de la placa de video, que queda libre para otra cosa.
- Ctrl+C, cerrar la ventana o un corte de luz también son seguros: a lo sumo se rehace la entrada que estaba en curso. Si la ventana se cierra de golpe, Ollama tarda hasta un minuto en liberar la placa.
- Si la placa de video llega a 80 °C, la corrida descansa al menos un minuto, espera a que baje a 60 °C y sigue sola. Si esas esperas suman más del 10 % del tiempo de trabajo, pasa a seguir en 70 °C. También descansa hasta los 60 °C entre una etapa del modelo y la siguiente. «Avance» muestra la temperatura, la máxima y esas pausas. Los límites están en `config/modelo.yaml`.
- Después de un corte de luz la corrida no arranca sola: hay que reanudarla.
- Si Ollama no responde, la corrida se detiene sin marcar errores. Hay una sola corrida a la vez por base.

El modelo y sus parámetros están en `config/modelo.yaml`.

## Estructura

```
config/idiomas.yaml   idiomas, fuentes y umbrales: sumar un idioma empieza acá
schema/schema.sql     esquema vigente (generado desde las migraciones)
glosa/
  ids.py              IDs aleatorios, únicos y nunca reutilizados
  db.py               conexión (WAL), migraciones, transacciones, respaldos
  config.py           lectura y validación de la configuración
  migraciones/        cambios de esquema numerados
  ingest/             kaikki (Wiktionary), frecuencias, WordNet
  stages/             motor de etapas y una etapa por archivo
  export/             JSONL; luego SQLite y Tesela
accesos/              pausar, reanudar y ver el avance con doble clic (Windows)
prompts/              plantillas del modelo local, versionadas
docs/                 modelo de datos, etapas, depuración, idiomas, decisiones
tests/
data/                 fuera de git: raw/, work/, out/
```

## Documentación

- [Modelo de datos](docs/modelo-de-datos.md)
- [Etapas del procesamiento](docs/etapas.md)
- [Criterios de depuración](docs/depuracion.md)
- [Cómo sumar un idioma](docs/sumar-un-idioma.md)
- [Ingesta en la PC](docs/ingesta.md)
- [Decisiones](docs/decisiones.md)

## Hoja de ruta

1. ~~Esqueleto: esquema, IDs, motor de etapas, CLI, tests.~~
2. ~~Ingesta de Wiktionary en español e inglés (kaikki.org) y de listas de frecuencia.~~
3. ~~Normalización~~, acepciones con ID, relaciones y traducciones.
4. Circulares y depuración.
5. Modelo local (Ollama): reescritura de circulares, ejemplos y confirmación de equivalencias.
6. Revisión por muestras y primera publicación como Release.
7. Integración en Tesela.

## Licencias

- **Código:** MIT ([LICENSE](LICENSE)).
- **Datos:** CC BY-SA 4.0 ([LICENSE-DATA](LICENSE-DATA)). Es obligatorio: derivan de Wiktionary, que exige compartir bajo la misma licencia.

### Atribución

| Fuente | Qué aporta | Licencia |
|---|---|---|
| [Wiktionary en español](https://es.wiktionary.org) y [en inglés](https://en.wiktionary.org), por sus colaboradores, vía [kaikki.org](https://kaikki.org) (wiktextract, de Tatu Ylonen) | Definiciones, ejemplos, relaciones y traducciones | CC BY-SA 4.0 |
| [FrequencyWords](https://github.com/hermitdave/FrequencyWords), de Hermit Dave | Frecuencia en subtítulos | CC BY-SA 4.0 (los datos; su código es MIT) |
| [Wikipedia Word Frequency](https://github.com/IlyaSemenov/wikipedia-word-frequency), de Ilya Semenov | Frecuencia en Wikipedia | MIT |
| [Google Books Ngram v3](https://storage.googleapis.com/books/ngrams/books/datasetsv3.html), de Google | Frecuencia en libros desde 1950 | CC BY 3.0 |

Glosa modifica estos datos: reordena el contenido por acepción, marca el ruido, suma las frecuencias por entrada y agrega textos generados con un modelo local, siempre señalados como tales. Ninguna de estas fuentes avala a Glosa.

Los datos no se guardan en git: se publican como archivos adjuntos en los [Releases](https://github.com/Jereguedesm/glosa/releases).
