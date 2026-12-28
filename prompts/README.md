# prompts/

Plantillas para el modelo local de las etapas `modelo_circulares`, `modelo_ejemplos` y `modelo_equivalencias`.

## Convenciones

- Un archivo por tarea y versión: `<tarea>@<versión>.<idioma>.md`, por ejemplo `circular@1.es.md`.
- Nunca se edita una versión publicada: un cambio es una versión nueva. Así cada salida guardada en la tabla `generacion` sabe exactamente con qué prompt se hizo.
- Cada plantilla declara al principio el esquema JSON de la salida esperada. La etapa valida la respuesta contra ese esquema y la rechaza si no cumple.
- Temperatura baja y salida JSON forzada.
- La consigna está escrita en el idioma de la respuesta: con la consigna en español, el modelo contestaba en español algunas definiciones inglesas. `equivalencia` mira los dos idiomas y tiene una sola versión.

## Controles automáticos de toda salida

- Es JSON válido y cumple el esquema.
- Está en el idioma esperado (`palabras_distintivas` de la configuración).
- No repite el lema ni su raíz (para reescrituras de circulares; un nombre propio de la definición original sí se puede repetir).
- No pasa de 40 palabras (definición; el prompt pide 25) o 20 (ejemplo).

Están en `glosa/controles.py`.

Lo rechazado se intenta una vez más. Si vuelve a fallar, la entrada queda sin texto generado, con el motivo guardado en `generacion.motivo_rechazo`.

## Respuestas de una letra

`equivalencia@4`, `equivalencia_inversa@1`, `equivalencia_origen@1` y `equivalencia_idea@1` no piden JSON: el modelo contesta una sola letra, restringida por gramática, y se usan las probabilidades de todas las opciones. Las junta `glosa/combinador.py` con los pesos de `config/equivalencias.yaml`.
