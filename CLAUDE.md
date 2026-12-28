# Instrucciones para Claude Code en Glosa

Glosa es un diccionario abierto español-inglés indexado por acepción. Este archivo fija las reglas de trabajo en el repo. Leé también `docs/decisiones.md` antes de cambiar algo de fondo.

## Reglas que no se rompen

1. **No borrar datos: marcar con motivo.** La depuración escribe en la tabla `depuracion` (criterio, detalle, efecto). Nunca un `DELETE` sobre `lema`, `acepcion`, `relacion`, `traduccion`, `ejemplo` ni `id_emitido`. Las marcas sí se pueden recalcular.
2. **Los IDs de acepción son sagrados.** Nunca cambiar, reasignar ni reutilizar un ID. Todo ID nuevo sale de `glosa.ids.emitir()`. Antes de emitir, consultar `acepcion_origen` (`ids.id_para_origen`) para reusar el ID de una acepción que ya existía.
3. **Etapas idempotentes y reanudables.** Cada etapa procesa una entidad por transacción con el motor de `glosa/stages/base.py` (o un grupo, con un SAVEPOINT por entidad, si declara `por_transaccion`). Procesar dos veces debe dar lo mismo: upserts, no inserts ciegos. Si cambia la lógica de una etapa, subir su `version`. Lo lento y sin escrituras (llamar al modelo) va en `preparar`, fuera de la transacción.
4. **Esquema solo por migración.** Un cambio de esquema es un archivo nuevo `glosa/migraciones/NNNN_nombre.sql` (numeración seguida). Después, `glosa esquema --escribir` y commitear `schema/schema.sql`. Nunca editar una migración ya publicada.
5. **Lo generado no pisa la fuente.** Toda salida del modelo local va a `generacion` con modelo y versión del prompt, pasa controles automáticos y se marca `origen = 'modelo'`. Un dato de Wiktionary nunca se sobrescribe con texto generado.
6. **Prompts versionados.** Un prompt es `prompts/<tarea>@<versión>.<idioma>.md`. Cambiar un prompt = versión nueva, nunca editar la anterior.
7. **Nada específico de un idioma en el código.** Lo propio de cada idioma va en `config/idiomas.yaml`. Categorías gramaticales en UPOS; códigos de idioma ISO 639.
8. **Neutralidad.** Definiciones en español general. Región y registro como marcas descriptivas (`marca`), nunca como juicio. Los criterios de depuración son medibles (`docs/depuracion.md`), no de gusto.
9. **Nada de `data/` en git.** Volcados, bases y exports quedan fuera. Los datos se publican en Releases.
10. **Tests verdes antes de cada commit:** `pytest`.
11. **Preguntar antes de instalar** cualquier paquete, programa o modelo en la PC.
12. **Atribución y licencias al día.** Código MIT, datos CC BY-SA 4.0. Toda fuente nueva se registra en `fuente` y en `config/idiomas.yaml` con su licencia, y solo entra si es compatible con CC BY-SA 4.0.
13. **Sin datos personales** en el repo, en los commits ni en los datos publicados.

## Comandos

```bash
pip install -e ".[dev]"
glosa init
glosa ingest --fuente kaikki --idioma es --archivo data/raw/<archivo>.jsonl
glosa ingest --fuente otras-traducciones --idioma es --archivo data/raw/<archivo>.jsonl   # después de `pares`
glosa run --etapa <nombre> [--limite N] [--reintentar-errores] [--sin-respaldo]
glosa dudosos --etapa <nombre>
glosa pausar | reanudar | avance   # etapas del modelo local
glosa status
glosa export --nivel completo|curado [--formato jsonl]
glosa publicar [--version-datos V]   # arma los archivos de la Release; no publica
glosa esquema --escribir
pytest
```

Etapas, en orden: `normalizacion`, `registro`, `pares`, `acepciones`, `relaciones`, `traducciones`, `circulares`, `depuracion`, `modelo_circulares`, `modelo_ejemplos`, `senales`, `modelo_equivalencias`. Ver `docs/etapas.md`.

## Modelo de datos (resumen)

- `idioma`: idiomas activos (código ISO 639).
- `fuente`: cada volcado, con licencia, fecha y sha256.
- `lema`: forma + idioma + UPOS + tipo de entrada.
- `entrada_origen`, `acepcion_candidata`: lo leído del volcado, todavía sin ID.
- `marca_candidata`: registro, uso y región de cada candidata.
- `par_traduccion`: cada fila de traducción de la fuente, con lo que resolvió el código.
- `forma`: forma flexionada o variante → su entrada.
- `id_emitido`: todo ID emitido, para siempre.
- `acepcion`: ID opaco, lema, definición, idioma de la definición, enlace CILI, origen.
- `acepcion_origen`: clave de la acepción en la fuente → ID de Glosa.
- `marca`: región, registro, dominio, uso.
- `ejemplo`, `relacion`, `relacion_sin_resolver`.
- `traduccion`: categoría directa / léxica (con dirección) / cultural, registro distinto, estado, origen, seguridad (0 a 1).
- `entrada_traducciones`: traducciones de la fuente a todos los idiomas, por entrada.
- `senal_par`: señales de cada par (trabajo intermedio, recalculable).
- `frecuencia`, `depuracion`, `generacion`, `etapa_estado`, `corrida`.

Detalle en `docs/modelo-de-datos.md`.

## Entorno de la PC

- Windows. La base debe quedar en disco local, nunca en OneDrive ni en una unidad de red (WAL lo necesita).
- Modelo local: Ollama con un modelo de ~8B, salida JSON validada contra un esquema y temperatura baja. Solo para las etapas `modelo_*`.
- Volcados en `data/raw/`; base en `data/work/glosa.db`; respaldos en `data/work/respaldos/`; exports en `data/out/`.
