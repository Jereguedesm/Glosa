# Glosa

Diccionario abierto español-inglés, indexado por acepción y depurado.

Glosa toma el contenido de Wiktionary, lo ordena por **acepción** (no por palabra), le da a cada acepción un identificador propio y estable, enlaza sinónimos, antónimos y equivalencias entre idiomas acepción por acepción, y marca el ruido en vez de borrarlo. Está pensado para integrarse a [Tesela](https://github.com/Jereguedesm/Tesela) y para sumar más idiomas (alemán, portugués) sin rehacer nada.

> **Estado:** en desarrollo. Están la ingesta de Wiktionary, las acepciones con ID, los ejemplos para verbos y las equivalencias por acepción. Faltan los sinónimos y antónimos, parte de la depuración, la reescritura de definiciones circulares y el formato de Tesela. Ver [Hoja de ruta](#hoja-de-ruta).

## Qué lo distingue

- **Una entrada por acepción.** "Banco" (asiento) y "banco" (entidad financiera) son entradas distintas, con sus propios sinónimos y traducciones.
- **IDs opacos y fijos.** Cada acepción tiene un ID aleatorio de 8 caracteres (`k3x9m2qa`) que no cambia nunca y no se reutiliza, aunque la acepción se descarte. Un volcado nuevo de Wiktionary no renumera nada.
- **Equivalencias con calidad explícita.** Cada traducción dice si es *directa* (mismo sentido), *léxica* (alcance más amplio o más estrecho) o *cultural* (función análoga en otra cultura), según las categorías de [OntoLex vartrans](https://www.w3.org/2016/05/ontolex/#translation-as-a-relation-between-senses). El cambio de registro se marca aparte. Siempre se busca un equivalente, aunque no sea perfecto.
- **Definiciones en el idioma de cada palabra**, en español general. Los regionalismos y el registro son marcas descriptivas, no juicios.
- **Depuración con criterios medibles.** Nada se borra: se marca con su motivo. Hay dos exports, *completo* y *curado*, y los criterios están documentados en [docs/depuracion.md](docs/depuracion.md).
- **Circulares enlazadas.** "Apabullante: que apabulla" se detecta por código y se enlaza a la definición de "apabullar". Las que no llevan a ninguna explicación quedan marcadas para revisar.
- **A prueba de cortes de luz.** SQLite en modo WAL, una transacción por entrada y etapas que retoman donde quedaron.

## Calidad de los datos

> **Glosa es un trabajo en curso y tiene errores.** Los ejemplos y las equivalencias que decidió un modelo no fueron revisados por personas. En muestras al azar revisadas por otra IA estaban mal cerca de 1 de cada 6 ejemplos generados y 1 de cada 30 equivalencias. No los uses como única referencia.

*Cifras del 28/12/2026, con las equivalencias terminadas.*

### Qué viene de cada lado

| Contenido | Origen | Cantidad |
|---|---|---|
| Acepciones y sus definiciones | Wiktionary, sin modelo | 1.308.554 (5.924 sin definición) |
| Ejemplos de la fuente | Wiktionary, sin modelo | 719.705 |
| Ejemplos generados, solo para acepciones de verbos que no tenían | Modelo | 53.712 |
| Equivalencias por código, cuando las dos entradas tienen una sola acepción y se citan entre sí | Wiktionary, con una regla | 3.328 |
| Equivalencias que deciden los modelos: el par de palabras viene de Wiktionary; los modelos eligen qué acepciones se corresponden | Wiktionary + modelos | 82.998, a partir de 98.997 pares |

Todo lo que hizo un modelo lleva `origen = 'modelo'`, así que se puede filtrar, y nunca pisa un dato de la fuente. Los errores propios de Wiktionary también pasan a Glosa: no los medimos.

**Modelos** (todos abiertos, en una PC):

- **Ejemplos:** `qwen3.5:9b` (9.000 millones de parámetros, cuantización Q4_K_M, compilación `56671c2ab938`, Apache 2.0), con temperatura 0,2 y la consigna `ejemplo@1`.
- **Equivalencias:** `bge-m3` (MIT), `qwen3-embedding:0.6b` y `bge-reranker-v2-m3` (Apache 2.0) comparan las definiciones. Si no alcanza, `qwen3.5:9b` elige la acepción, y en los casos dudosos responde hasta tres preguntas más. Consignas `equivalencia@4`, `equivalencia_inversa@1`, `equivalencia_origen@1` y `equivalencia_idea@1`, en [`prompts/`](prompts/).

### Cómo terminaron las equivalencias

Cada una lleva su `seguridad`, de 0 a 1, y su `estado`.

| Resultado | Pares | Parte |
|---|---|---|
| Confirmada | 74.774 | 75,5 % |
| Provisoria: se publica, con menos seguridad | 17.635 | 17,8 % |
| Retenida por seguridad baja: no se publica como equivalencia y queda para revisar | 6.588 | 6,7 % |

- **Sin correspondencia:** en 6.769 de los pares confirmados o provisorios la respuesta fue que ninguna acepción se corresponde, así que no generan equivalencia.
- **Por qué hay menos equivalencias que pares:** varios pares pueden llegar a la misma.
- **Quién resolvió:** 25.588 pares (26 %) se decidieron comparando definiciones, sin preguntarle al 9B.
- **Tipo de equivalencia:** todas figuran como *directa*. Todavía no se distingue si una acepción es más amplia que la otra.

### Controles automáticos de los ejemplos

Cubren las 60.262 respuestas, no una muestra. Una respuesta rechazada se reintenta una vez y no se publica.

- **Respuestas rechazadas:** 6.550 (10,9 %). No usa el verbo pedido (3.505), usa otro parecido (2.924), otro idioma (67), muy largo (41), muy corto (13).
- **Acepciones sin resultado válido:** 2.957 de 56.672 (5,2 %), más 3 respuestas cortadas.
- **Definiciones circulares sin resolver:** 2.637, marcadas para revisar.

Estos controles miran la forma. **No detectan un ejemplo con el sentido equivocado.**

### Estimado con muestras al azar

La revisión la hizo Claude, un modelo de IA, y no una persona. Vale como orientación.

| Muestra | Bien | Dudosas | Mal | Margen de «mal» (95 %) |
|---|---|---|---|---|
| 60 ejemplos (30 en español, 30 en inglés) | 41 (68 %) | 9 (15 %) | 10 (17 %) | 9 a 28 % |
| 126 equivalencias publicadas | 111 (88 %) | 11 (9 %) | 4 (3 %) | 1 a 8 % |

- **De dónde salen las equivalencias:** de 160 pares sorteados después de la corrida (60 entre los 10.000 más usados y 100 del resto), con la respuesta esperada anotada antes de ver la de Glosa. De los otros 34, 16 estaban retenidos y en 18 la respuesta fue «ninguna». Entre los más usados hubo 1 mal de 42; en el resto, 3 de 84. Los pares y sus respuestas están en [`evaluacion/`](evaluacion/).
- **Errores típicos en los ejemplos:** otro sentido del verbo, el verbo usado como sustantivo («his bonus on *piffle*») o mal conjugado («discordan»).
- **Errores típicos en las equivalencias:** a la palabra de destino le falta en Wiktionary la acepción que corresponde y queda unida a otra. Por ejemplo, *vignette* (relato breve) quedó unida a «viñeta» (pequeña ilustración).

### Todavía sin medir

- Los errores que ya traen las definiciones y traducciones de Wiktionary.
- Una revisión hecha por personas, pendiente antes de la primera versión estable.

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
| `glosa export --nivel completo\|curado` | Exporta a JSONL (el formato de Tesela llega después). |
| `glosa publicar [--version-datos V]` | Arma en `data/out/release-V/` los archivos de una Release: base SQLite y JSONL comprimidos, atribución, sumas SHA-256 y notas. No publica nada. |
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
3. ~~Normalización, acepciones con ID y traducciones.~~ Relaciones (sinónimos y antónimos).
4. Circulares y depuración.
5. Modelo local: ~~ejemplos y equivalencias~~; reescritura de circulares.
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
