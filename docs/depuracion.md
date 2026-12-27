# Criterios de depuración

La depuración **marca, no borra**. Cada marca guarda el criterio, el detalle (los valores concretos que la dispararon) y su efecto:

- `excluir`: la entrada sale del export **curado**. Sigue en el **completo**, con su marca.
- `revisar`: la entrada queda en los dos exports; la marca avisa que conviene mirarla.

## Por qué criterios medibles

El plan original hablaba de quitar entradas "sin valor literario". Es el criterio más expuesto a sesgo, porque depende de gustos, y dos personas razonables no coincidirían. Se reemplazó por criterios que se pueden medir y discutir: tipo de entrada, frecuencia y dominio. Cada exclusión queda explicada en la propia entrada, y el export completo conserva todo para quien quiera otra curaduría.

Una regla de fondo: **la rareza sola nunca excluye**. Una palabra poco frecuente, arcaica o literaria ("inefable", "albricias", "nefelibata") es justo lo que alguien que escribe busca en un diccionario. La frecuencia baja solo excluye combinada con un dominio técnico estrecho.

## Criterios

| Criterio | Efecto | Cuándo se aplica | Dato que lo mide |
|---|---|---|---|
| `sin_definicion` | excluir | La acepción no tiene definición utilizable tras la normalización. | definición vacía |
| `forma_flexionada` | excluir | La entrada solo remite a otra forma ("plural de", "tercera persona de"). Se conserva el enlace al lema en la tabla `forma`. | etapa `normalizacion`: *form-of* de la fuente o patrón de texto |
| `variante_ortografica` | excluir | Grafía alternativa que remite a una forma principal. Se conserva el enlace, y la entrada principal lista sus variantes. | etapa `normalizacion`: *alt-of* de la fuente o patrón de texto |
| `nombre_propio` | excluir | Topónimos, antropónimos y marcas. | `pos = PROPN` |
| `taxonomia` | excluir | Nombres científicos de especies o géneros sin uso fuera del dominio. | dominio biológico + forma binomial latina + frecuencia sin dato |
| `tecnicismo_estrecho` | excluir | Jerga de un dominio especializado sin uso general. | marca de dominio de la lista de dominios estrechos + rango por debajo de `rango_frecuencia_minimo` (o sin dato) |
| `duplicado` | excluir | Misma definición normalizada para el mismo lema; se conserva la primera. | igualdad de definición normalizada |
| `definicion_circular` | revisar | La definición contiene el lema o su raíz. | heurística de la etapa `circulares` |
| `relacion_ambigua` | revisar | Hay relaciones de la fuente que no se pudieron asignar a una acepción. | filas en `relacion_sin_resolver` |
| `equivalencia_dudosa` | revisar | La categoría de la equivalencia es provisoria y el modelo no la pudo confirmar. | `traduccion.estado = provisoria` tras la etapa del modelo |

La etapa `normalizacion` agrega otros criterios con efecto `revisar`; están en [etapas.md](etapas.md).

Las marcas de `uso` (arcaico, desusado, poco usado) y de `registro` (coloquial, vulgar) **no** excluyen: son información para quien consulta.

## Umbrales y calibración

Los umbrales por idioma viven en `config/idiomas.yaml` (por ejemplo, `rango_frecuencia_minimo`), no en el código. La lista de dominios estrechos también irá ahí. Se calibran con la revisión por muestras: si una muestra de lo excluido por un criterio tiene demasiadas entradas que deberían quedar, se ajusta el criterio, se sube la versión de la etapa y se recalculan las marcas.

## Los dos niveles de export

- **Completo:** todo, con sus marcas. Para quien quiera curar distinto.
- **Curado:** sin lo marcado `excluir`. Es el que usa Tesela por defecto.
