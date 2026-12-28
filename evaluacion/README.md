# Evaluación de las equivalencias

`equivalencias-2026-12-28.jsonl`: 496 pares al azar con la respuesta esperada, para comparar modelos y consignas.

- Los primeros 116 están estratificados por idioma, frecuencia y cantidad de acepciones. Los 80 siguientes son 40 de los más comunes y 40 del resto. Los últimos 60 (30 y 30) validaron las rutas con embeddings: no se usaron para elegir umbrales. Los 100 siguientes son al azar sobre todos los pares, se anotaron antes de ver ninguna respuesta y validaron el combinador de señales. Los últimos 140 (80 entre los 10.000 pares más usados y 60 del resto) también se anotaron a ciegas y validaron la ruta ya congelada.
- `aceptadas` y `dudosas`: pares de ID de acepción (origen, destino). `ninguna`: si corresponde responder que no hay equivalencia. `categorias`: las que se toman por buenas.
- Las respuestas las anotó Claude, un modelo de IA, sin ver las de los modelos evaluados. **Falta la revisión de una persona.**

Las palabras vienen de Wiktionary: CC BY-SA 4.0, como el resto de los datos (ver `LICENSE-DATA`).
