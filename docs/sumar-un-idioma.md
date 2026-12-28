# Cómo sumar un idioma

Glosa no tiene nada fijado para un idioma en particular: lemas, acepciones, relaciones y traducciones llevan su código ISO 639, las categorías gramaticales son UPOS y las fuentes se declaran en la configuración. Sumar alemán o portugués no requiere rehacer nada.

## Pasos

1. **Declarar el idioma** en `config/idiomas.yaml`, con `activo: true`:

   ```yaml
   de:
     nombre: alemán
     iso639_3: deu
     activo: true
     fuentes:
       wiktionary: {nombre: kaikki-de-wiktionary, licencia: CC BY-SA 4.0}
       wordnet: {nombre: odenet, licencia: CC BY-SA 4.0}
     umbrales:
       rango_frecuencia_minimo: 200000
   ```

2. **Declarar los pares** de equivalencias que se quieren (por ejemplo `[es, de]` y `[en, de]`).

3. **Verificar las licencias.** Toda fuente nueva tiene que ser compatible con CC BY-SA 4.0 y queda registrada en `fuente` y en el archivo de atribución de cada Release.

4. **Bajar los volcados** a `data/raw/` y correr la ingesta:

   ```bash
   glosa init
   glosa ingest --fuente kaikki --idioma de --archivo data/raw/<volcado>.jsonl
   ```

5. **Correr las etapas** en orden (`glosa status` muestra qué falta). Las acepciones nuevas reciben sus propios IDs; las existentes no se tocan.

6. **Enlazar por CILI.** Si el idioma tiene un WordNet enlazado al Collaborative Interlingual Index (OdeNet para alemán, OpenWordnet-PT para portugués), la ingesta de WordNet completa `acepcion.cili`. Dos acepciones de idiomas distintos con el mismo CILI son candidatas a equivalencia directa, lo que complementa las tablas de traducción de Wiktionary.

7. **Escribir los patrones de texto** (`patrones` en `config/idiomas.yaml`) si la edición de Wiktionary de ese idioma no marca todas las formas y variantes. Las que ya vienen con `form_of` o `alt_of` no los necesitan.

8. **Revisar las heurísticas.** Las que dependen de la forma de las palabras (como la detección de circulares) se probaron con español e inglés. Antes de dar por buena una etapa en un idioma nuevo, revisar una muestra.

## Qué no hace falta tocar

- El esquema de la base.
- Los IDs: son globales y no codifican el idioma.
- Las reglas de los prompts. La consigna se escribe en el idioma de la definición (`circular@1.es.md`), así que un idioma nuevo necesita su traducción, y sus `palabras_distintivas` en la configuración.
- Las `palabras_vacias` de sus definiciones ("acción", "relativo"), para detectar fórmulas circulares.
