# Decisiones

Registro de decisiones de diseño, con su motivo. Las nuevas van al final.

1. **Acepción como unidad.** Sinónimos, antónimos y traducciones se enlazan de acepción a acepción, no de palabra a palabra.
2. **IDs opacos, aleatorios y fijos.** 8 caracteres base32 (Crockford, minúscula). Aleatorios para que no codifiquen orden ni idioma, y para que insertar una acepción no desplace a las demás. Se comprueba que el nuevo nunca se repita (`id_emitido`) y nunca se reutiliza uno emitido. Una etiqueta legible va aparte y puede cambiar.
3. **Estabilidad entre volcados.** La tabla `acepcion_origen` asocia la clave de cada acepción en la fuente con su ID, para que un volcado nuevo no regenere IDs.
4. **Equivalencias según OntoLex vartrans.** Directa, léxica (con dirección más amplia o más estrecha) y cultural, con el registro distinto como campo aparte. Siempre se busca un equivalente, aunque no sea perfecto.
5. **Neutralidad.** Definiciones en español general; región y registro como marcas descriptivas.
6. **Depuración medible.** El criterio "sin valor literario" se reemplazó por criterios medibles (frecuencia, dominio, tipo de entrada), con export completo y curado. La rareza sola nunca excluye. Ver [depuracion.md](depuracion.md).
7. **Nada se borra.** Se marca con motivo.
8. **Multilingüe desde el diseño.** ISO 639 por lema, UPOS para categorías, enlace opcional a CILI y configuración por idioma en `config/idiomas.yaml`.
9. **SQLite como único estado.** Modo WAL, `synchronous=FULL`, una transacción por entidad, etapas idempotentes y reanudables, respaldo al cerrar cada etapa. Resiste cortes de luz.
10. **Fuentes.** Wiktionary en español e inglés vía kaikki.org (wiktextract). Las tablas de traducción de en.wiktionary son las más completas para es↔en.
11. **Modelo local acotado.** Un modelo de ~8B en Ollama solo para reescribir circulares, escribir ejemplos y confirmar equivalencias, con JSON validado y todo lo generado marcado. Nunca pisa un dato de la fuente.
12. **Licencias.** Código MIT; datos CC BY-SA 4.0 con atribución a Wiktionary.
13. **Datos fuera de git.** `data/` está ignorado; los datos publicados viajan como archivos de los Releases.
14. **Candidatas antes que acepciones.** La ingesta guarda lo leído en `entrada_origen` y `acepcion_candidata`, sin emitir IDs. Así las etapas siguientes se pueden rehacer sin releer el volcado, y ningún ID se emite para algo que la normalización todavía no miró.
15. **Las formas no son entradas.** Conjugaciones, plurales y variantes gráficas salen del diccionario, pero se conservan en `forma` para poder buscar por ellas. Se decide con las marcas de la fuente y con patrones, sin modelo; una forma con significado propio se queda.
16. **Varias entidades por transacción, solo si hace falta.** Con millones de lemas, confirmar a disco uno por uno tarda horas. `por_transaccion` los agrupa sin perder la garantía de que cada entidad quede entera o nada.
17. **Enlazar antes que reescribir.** Una definición que usa una palabra de su familia es correcta si además dice algo ("sitio poblado de acebos"). Si es una fórmula vacía ("que apabulla") y la base está definida, se enlaza a ella y se muestran juntas. Al modelo van solo las fórmulas vacías sin base que las explique: unas 2.600, contra las 298.000 que marcaba la primera versión. Ojo: sin un dato de apoyo el modelo a veces inventa, así que esas salidas necesitan revisión.
18. **Ejemplos solo para verbos.** Ni sustantivos ni el resto de las categorías.
19. **Largo máximo.** El prompt pide 25 palabras por definición y se rechaza lo que pase de 40; en los ejemplos, 20. Lo que se pasa se vuelve a pedir una vez, no se recorta.
20. **Pausar es parte del diseño.** El modelo se llama fuera de la transacción, así la base no queda bloqueada, y cada entrada se confirma sola. La pausa es un archivo junto a la base que la corrida mira entre entradas; el aviso de "corriendo" es un bloqueo del sistema operativo, que desaparece solo si el proceso muere.
21. **Tres listas de frecuencia.** Subtítulos (FrequencyWords), Wikipedia y libros (Google Books Ngram, desde 1950). Cada una tiene su sesgo, así que una palabra cuenta como rara solo si lo es en las tres. Se descartó wordfreq porque su autora pide que no se use con IA generativa. El corte por frecuencia es opcional al exportar (`--zipf-minimo`) y no marca ni borra nada.
22. **Registro por acepción, perfil por palabra.** El registro sale de las etiquetas de Wiktionary y va en cada acepción, porque una palabra puede ser coloquial en un solo sentido. La comparación entre listas da un perfil (escrito, oral, técnico) que se publica como `perfil_estimado` y nunca se mezcla con el registro.
23. **Pares de traducción: primero el código.** Antes del modelo se unifican los pares repetidos, se apartan los que no tienen entrada de destino y se marcan directos los obvios. Todas las filas quedan en `par_traduccion` con su estado. El resto se procesa por frecuencia, de lo más común a lo más raro.
24. **Modelo elegido: qwen3.5:9b.** Contra qwen3.6:35b, en 280 casos iguales: más del doble de rápido, se abstiene cuando no sabe y acierta mejor las equivalencias. Escribe ejemplos de verbos y clasifica equivalencias.
25. **Definiciones vacías sin modelo.** Sin contexto, los dos modelos inventan significados que ningún control automático detecta. Se enlazan a su palabra base cuando existe; el resto conserva su definición original, marcada para revisar.
26. **Todo abierto, y con qué licencias (28/12/2026).** Glosa es de código y datos abiertos, siempre, salvo que se decida otra cosa. Se confirma el punto 12: el código va con MIT, la opción más simple y permisiva; los datos van con CC BY-SA 4.0 porque derivan de Wiktionary, que obliga a compartir bajo la misma licencia. Las listas de frecuencia (CC BY-SA 4.0, MIT y CC BY 3.0) son compatibles y se atribuyen en el README y en `LICENSE-DATA`. El modelo local, qwen3.5:9b, es Apache 2.0.
