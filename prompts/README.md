# prompts/

Plantillas para el modelo local de las etapas `modelo_circulares`, `modelo_ejemplos` y `modelo_equivalencias`. Todavía no hay ninguna.

## Convenciones

- Un archivo por tarea y versión: `<tarea>@<versión>.md`, por ejemplo `circular@1.md`.
- Nunca se edita una versión publicada: un cambio es una versión nueva. Así cada salida guardada en la tabla `generacion` sabe exactamente con qué prompt se hizo.
- Cada plantilla declara al principio el esquema JSON de la salida esperada. La etapa valida la respuesta contra ese esquema y la rechaza si no cumple.
- Temperatura baja y salida JSON forzada.
- Las plantillas son independientes del idioma: el idioma, el lema y la definición entran como variables.

## Controles automáticos de toda salida

- Es JSON válido y cumple el esquema.
- Está en el idioma esperado.
- No repite el lema ni su raíz (para reescrituras de circulares).
- Tiene una longitud razonable.

Lo rechazado vuelve a la cola, con el motivo guardado en `generacion.motivo_rechazo`.
