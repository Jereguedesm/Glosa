# Modelo de datos

La base de trabajo es un único archivo SQLite (`data/work/glosa.db`) en modo WAL. El esquema vigente está en [`schema/schema.sql`](../schema/schema.sql), generado desde las migraciones de [`glosa/migraciones/`](../glosa/migraciones/), que llevan los comentarios de cada tabla.

## Entidades

```
idioma ─┬─ lema ─── acepcion ─┬─ marca
        │                     ├─ ejemplo
fuente ─┘                     ├─ relacion (acepción → acepción, mismo idioma)
                              ├─ traduccion (acepción → acepción u otro lema, entre idiomas)
id_emitido ───────────────────┤
acepcion_origen ──────────────┘
entrada_origen ─── acepcion_candidata (lo leído del volcado, todavía sin ID)
frecuencia (por lema) · depuracion (marcas) · generacion (salidas del modelo)
etapa_estado · corrida (control del procesamiento)
```

### idioma
Idiomas activos. `codigo` es ISO 639-1 cuando existe (`es`, `en`, `de`, `pt`) y ISO 639-3 si no; `iso639_3` siempre se completa. Se carga desde `config/idiomas.yaml` en cada comando.

### fuente
Cada volcado o lista que entra a la base: nombre lógico (estable entre volcados, como `kaikki-es-wiktionary`), idioma, URL, licencia, fecha que declara la fuente y sha256 del archivo. Un volcado nuevo de la misma fuente es una fila nueva, así que la procedencia de cada dato queda fechada.

### lema
Forma canónica + idioma + categoría gramatical (`pos`) + tipo de entrada. `pos` usa las etiquetas UPOS de Universal Dependencies, comunes a todos los idiomas. Lo que UPOS no distingue va en `tipo_entrada`: `palabra`, `locucion`, `afijo`, `abreviatura`, `sigla`, `simbolo`, `forma_flexionada`, `variante`, `otro`. La correspondencia desde wiktextract está en `glosa/ingest/pos.py`.

### entrada_origen y acepcion_candidata
Lo que la ingesta lee de un volcado, casi crudo, antes de que la etapa `acepciones` emita IDs. `entrada_origen` es una entrada de la fuente (palabra, categoría y etimología) con sus relaciones a nivel de palabra y sus traducciones a idiomas activos. `acepcion_candidata` es cada acepción de esa entrada, con su clave de origen, su definición (la glosa más específica; la lista completa queda en `datos`), etiquetas y ejemplos. `datos` es JSON con los nombres de campo de wiktextract.

De cada volcado solo se cargan las entradas del idioma pedido: así las definiciones están en el idioma de la palabra.

### forma
Lleva de una forma a su entrada: "corrió" → "correr" (`flexion`), "setiembre" → "septiembre" (`variante`). `destino_forma` es lo que dice la fuente y `destino_lema_id`, la entrada que queda en el diccionario. Un lema que se queda también puede estar acá: "gafas" tiene entrada propia y además es plural de "gafa".

### id_emitido y acepcion
La acepción es la unidad del diccionario. Su `id` es opaco: 8 caracteres del base32 de Crockford en minúscula (sin `i`, `l`, `o`, `u` para evitar confusiones), unos 1,1 billones de valores posibles. Se genera al azar, se inserta en `id_emitido` (clave primaria, así que no puede repetirse) y, si choca, se genera otro.

`id_emitido` nunca pierde filas: un ID que salió una vez queda ocupado para siempre, aunque su acepción se descarte. `acepcion.id` apunta ahí.

Campos de la acepción: lema, orden dentro del lema, `etiqueta` (nombre legible que puede cambiar, como `banco#asiento`), definición, idioma de la definición, enlace opcional a CILI, origen (`fuente`, `heuristica`, `modelo`, `manual`) y fuente.

### acepcion_origen
Asocia la clave de una acepción en su fuente con su ID de Glosa. Es lo que permite procesar un volcado nuevo sin renumerar: antes de emitir un ID, la etapa `acepciones` busca la clave y, si existe, reusa el ID.

Clave para Wiktionary: `<palabra>|<pos>|<n.º de etimología>|<senseid>`, y si la fuente no trae `senseid`, un hash de la glosa normalizada. Si el `senseid` se repite dentro de la entrada (las subacepciones heredan el de la principal), se le agrega ese hash, para que la clave no dependa del orden. Las que aun así se repiten, porque la glosa es idéntica, llevan `~2`, `~3`... La clave usa el nombre lógico de la fuente, no el ID del volcado, para sobrevivir entre volcados. Si una acepción de la fuente cambia de redacción y su hash cambia, la etapa intenta emparejarla por similitud con la anterior antes de emitir un ID nuevo; lo que no se pueda emparejar con seguridad se marca para revisar.

### marca
Marcas descriptivas de una acepción: `region` (`AR`, `ES`, `MX`...), `registro` (`coloquial`, `formal`, `vulgar`...), `dominio` (`medicina`, `derecho`...) y `uso` (`arcaico`, `desusado`, `poco usado`...). Describen, no juzgan: ninguna marca excluye una acepción por sí sola.

### ejemplo
Ejemplos de uso, con su origen. Los generados por el modelo apuntan a su fila en `generacion`.

### relacion y relacion_sin_resolver
Relaciones semánticas entre acepciones del mismo idioma: sinónimo, antónimo, hiperónimo, hipónimo, merónimo, holónimo. Wiktionary a veces asocia los sinónimos a una acepción y a veces solo a la palabra; cuando no se puede elegir la acepción de destino con seguridad, la relación va a `relacion_sin_resolver` con el motivo, en vez de adivinarse.

### traduccion
Equivalencia entre una acepción y otra de otro idioma, según las categorías de OntoLex vartrans:

| categoria | significado | direccion |
|---|---|---|
| `directa` | mismo sentido, intercambiables | — |
| `lexica` | sentido cercano con alcance distinto | `mas_amplia` o `mas_estrecha`: el destino respecto del origen |
| `cultural` | no hay equivalente real; el destino cumple una función análoga en su cultura | — |

`registro_distinto` marca aparte cuando los dos términos difieren en registro (por ejemplo, coloquial frente a neutro). `estado` es `provisoria`, `confirmada` o `rechazada`. Mientras la acepción de destino no esté resuelta, `destino_id` queda vacío y `destino_lema_id` dice al menos a qué palabra apunta. El esquema impide una dirección fuera de la categoría léxica y una traducción sin destino.

Objetivo: ninguna acepción sin equivalente. Si no hay directo, se busca léxico o cultural.

### definicion_enlace
Palabras base de una definición vacía: "apabullante: que apabulla" → "apabullar". El export las da en `definicion_base` para mostrar las dos juntas.

### frecuencia
Rango y frecuencia por millón de cada lema según cada lista. Sirve para depurar y para decidir qué procesa primero el modelo. Suma el lema y sus formas; no distingue categorías ni cuenta locuciones.

`frecuencia_combinada` resume las tres listas en escala Zipf (logarítmica: 1 es una vez cada 100 millones de palabras): `zipf` es la del promedio y `zipf_max`, la de la lista donde la palabra es más frecuente. El corte usa `zipf_max`: algo es raro solo si lo es en todas. `libros_menos_subtitulos` es una señal de registro (positivo: más escrita que hablada).

De ahí salen `franja` (muy_comun, comun, poco_comun, rara), para mostrar, y `perfil_estimado` (escrito, oral, tecnico). El perfil es una estimación estadística por palabra y se guarda aparte del registro por acepción que da Wiktionary, que es el confiable.

### depuracion
Marcas de depuración: entidad (lema o acepción), criterio, detalle (los valores que dispararon el criterio), efecto (`excluir` del export curado o solo `revisar`), etapa y versión. Los criterios están en [depuracion.md](depuracion.md).

### generacion
Cada salida del modelo local, aceptada o rechazada: tarea, entidad, modelo, prompt con versión, salida JSON y motivo de rechazo.

### etapa_estado y corrida
Control del procesamiento. `etapa_estado` guarda, por etapa y entidad, la versión con que se procesó y si quedó `hecho` o con `error`. `corrida` registra cada ejecución, con cuántas entidades procesó y dónde quedó el respaldo. Ver [etapas.md](etapas.md).

## Formato del export JSONL

Una acepción por línea (los valores son ilustrativos):

```json
{
  "id": "k3x9m2qa",
  "lema": "banco", "idioma": "es", "pos": "NOUN", "tipo_entrada": "palabra",
  "etiqueta": "banco#asiento",
  "definicion": "Asiento largo y estrecho para varias personas.",
  "idioma_def": "es", "cili": "i58125", "origen": "fuente",
  "variantes": [],
  "marcas": [{"tipo": "dominio", "valor": "mobiliario"}],
  "ejemplos": [{"texto": "Se sentaron en un banco de la plaza.", "origen": "fuente"}],
  "relaciones": [{"tipo": "sinonimo", "destino": "p7wq1zrc", "estado": "confirmada"}],
  "equivalencias": [{"destino": "b2nf8ty0", "destino_lema": "bench", "destino_idioma": "en",
                     "categoria": "directa", "direccion": null, "registro_distinto": 0,
                     "estado": "confirmada", "origen": "fuente"}],
  "depuracion": []
}
```
