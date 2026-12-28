# Etapas del procesamiento

El procesamiento es una cadena de etapas que se corren de a una con `glosa run --etapa <nombre>`. Todas comparten el motor de [`glosa/stages/base.py`](../glosa/stages/base.py).

## Cómo funciona el motor

- Cada etapa declara qué entidades le corresponden (acepciones o lemas) y qué hace con cada una.
- Cada entidad se procesa en **una transacción** que también escribe su fila en `etapa_estado`. Si se corta la luz, la entidad quedó hecha entera o no quedó nada. Una etapa de millones de entidades cortas puede agrupar varias por transacción (`por_transaccion`), cada una en su SAVEPOINT: un corte solo obliga a rehacer el último grupo.
- **Reanudación:** `glosa run` solo toma las entidades que no tienen fila en `etapa_estado` para la versión actual de la etapa. Volver a correr después de un corte retoma por la siguiente pendiente.
- **Idempotencia:** procesar dos veces una entidad da el mismo resultado. Las etapas usan upserts.
- **Versiones:** cada etapa tiene una `version`. Cambiar la lógica de una etapa (o el prompt, en las del modelo) obliga a subir la versión, y eso hace que se reprocese todo con la lógica nueva.
- **Errores:** una entidad que falla queda con estado `error` y el detalle, y la etapa sigue con las demás. Se reintentan con `--reintentar-errores`.
- **Respaldo:** al cerrar una corrida que procesó algo se copia la base a `data/work/respaldos/` con la API de backup de SQLite. Se desactiva con `--sin-respaldo`.
- `glosa status` muestra, por etapa, cuántas entidades están hechas, con error o pendientes.

## Las etapas

| # | Etapa | Estado | Qué hace |
|---|---|---|---|
| — | `ingest` (comando aparte) | **implementada** para kaikki | Lee los volcados de `data/raw/`, registra la fuente (sha256 y fecha) y carga lemas y acepciones candidatas con su clave de origen. Confirma por lotes, junto con el desplazamiento leído, y retoma desde ahí. |
| 1 | `normalizacion` | **implementada** | Separa las formas flexionadas ("corrieron") y las variantes ("setiembre") de los lemas. Pendiente: limpiar los pocos restos de marcado wiki. |
| 2 | `registro` | **implementada** | Marca registro (coloquial, vulgar...), uso (anticuado...) y región de cada acepción candidata según las etiquetas de la fuente (`config/marcas.yaml`). |
| 2 | `pares` | **implementada** | Resuelve con código los pares de traducción que no necesitan al modelo: lleva formas a su lema, unifica el par contado desde los dos lados y marca directas las palabras de una sola acepción que se listan mutuamente. |
| 2 | `acepciones` | **implementada** | Asigna ID a cada acepción, reusando el de `acepcion_origen` si ya existía, y le pasa sus marcas y ejemplos. |
| 3 | `relaciones` | pendiente | Asigna sinónimos, antónimos e hiperónimos a acepciones. Los que la fuente da a nivel de palabra se asignan comparando definiciones; lo ambiguo va a `relacion_sin_resolver`. |
| 4 | `traducciones` | **implementada** | Guarda como equivalencia directa los pares que resolvió `pares`. |
| — | `ingest --fuente frecuencia` | **implementada** | Después de `normalizacion`: suma por entrada la frecuencia de su lema y sus formas, en cada lista, y arma el resumen `frecuencia_combinada`. |
| 6 | `circulares` | **implementada** | Separa las definiciones que usan una palabra de su familia: correctas, fórmulas vacías que se enlazan a su palabra base (`definicion_enlace`) y las que no tienen base, que se marcan. |
| 7 | `depuracion` | pendiente | Aplica los criterios de [depuracion.md](depuracion.md). |
| 8 | `modelo_circulares` | en espera | En las pruebas los modelos locales inventaron demasiado: las definiciones vacías sin base conservan su texto, marcadas para revisar. |
| 9 | `modelo_ejemplos` | **implementada** | Modelo local: ejemplos, solo para verbos. |
| — | `ingest --fuente otras-traducciones` | **implementada** | Después de `pares`, una vez por volcado: guarda las traducciones a todos los idiomas de las entradas que participan de algún par. |
| 10 | `senales` | **implementada** | Compara las acepciones de cada par con dos modelos de vectores, un reordenador, las palabras de otros idiomas que comparten y la vuelta de la traducción. |
| 11 | `modelo_equivalencias` | **implementada** | Elige la acepción de cada lado, o avisa que ninguna corresponde, en cascada: señales solas, una letra del modelo local, tres preguntas más. Cada paso recibe solo lo que quedó en duda. Guarda la seguridad de cada equivalencia: confirmada, provisoria o retenida (`seguridad_baja` en `generacion`, sin traducción). Va de lo más frecuente a lo más raro. |
| — | revisión | pendiente | Muestras aleatorias por etapa para revisión humana; la tasa de error decide si un prompt o una heurística sirve. |
| — | publicación | parcial | `glosa publicar` arma los archivos de la Release: base SQLite completa sin rutas locales, JSONL curado, atribución, sumas y notas. Publicarla es un paso aparte y manual. Falta el formato de Tesela. |

## Separación de formas y variantes

Con reglas, sin modelo. Cada acepción candidata recibe una clase (`propia`, `abreviatura`, `flexion`, `variante` o `vacia`) y la decisión se toma por lema:

- Si todas sus acepciones son flexiones o variantes, el lema se marca `excluir` y queda en la tabla `forma`, apuntando a su entrada. Si el destino también es una forma, se sigue la cadena ("colours" → "colour" → "color").
- Si alguna acepción define algo, el lema se queda ("gafas", "cansado" como adjetivo).

La clase sale de los campos `form_of` y `alt_of` de la fuente y de sus etiquetas: en inglés, `form_of` también cubre derivados ("agent noun of evaluate"), que se quedan, y variantes ("rare form of") (`flexiones_etiquetadas` en la configuración). Donde faltan, de los patrones de texto de `config/idiomas.yaml` ("Grafía obsoleta de tío"), que solo valen si la palabra de destino está en la base. Las siglas y los acortamientos se quedan, y también los diminutivos, aumentativos y superlativos, que son palabras derivadas.

Cuál de dos variantes es la principal lo decide la fuente. Si dos entradas solo remiten una a la otra, no se excluye ninguna.

Lo que las reglas no resuelven se marca `revisar`, y `glosa dudosos --etapa normalizacion` lo lista:

| Criterio | Qué es | Mientras tanto |
|---|---|---|
| `forma_sin_lema` | Flexión de una palabra que no está en la base. | se excluye |
| `variante_sin_lema` | Variante de una palabra que no está en la base. | se queda |
| `ciclo_de_formas` | Entradas que solo remiten una a otra. | se quedan |
| `forma_con_definicion` | Marcada como forma, pero con texto propio. | se queda |
| `marca_sin_destino` | Marcada como forma, sin decir de qué palabra. | se queda |
| `posible_forma` | El texto parece de forma, pero no hay destino claro. | se queda |

Pendiente: un volcado nuevo que agregue acepciones a un lema ya procesado no lo vuelve a poner en la cola; hay que subir la versión de la etapa.

## Detección de circulares

La heurística es independiente del idioma: normaliza mayúsculas y tildes, y marca la definición si contiene el lema exacto o una palabra que comparte con él un prefijo de al menos el 60 % de la más corta de las dos (y nunca menos de 4 letras). "Apabullante: que apabulla" y "rápidamente: de manera rápida" se marcan; "canción: composición que se canta" no. Para locuciones busca la locución entera.

Marca con efecto `revisar`, no `excluir`: puede haber falsos positivos, y la decisión final la toma la revisión.

Pendiente: los ciclos de dos pasos (A se define con B y B con A), que necesitan mirar toda la base y van en una etapa aparte.

## Reglas para el modelo local

- Solo para tareas acotadas: reescribir circulares, escribir ejemplos y confirmar categorías de equivalencia.
- Salida JSON validada contra el esquema del prompt; temperatura baja.
- Toda salida se guarda en `generacion` con modelo y versión del prompt, aceptada o rechazada.
- Controles automáticos antes de aceptar: no repite el lema ni su raíz, está en el idioma correcto, tiene una longitud razonable.
- Nada generado pisa un dato de Wiktionary.
