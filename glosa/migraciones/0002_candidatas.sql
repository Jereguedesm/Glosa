-- Migración 0002: lo que la ingesta lee de un volcado, antes de emitir IDs.
--
-- acepcion exige un ID ya emitido, y los IDs los asigna la etapa
-- `acepciones`. Hasta entonces, lo leído queda en estas dos tablas, con su
-- clave de origen. Los datos se guardan casi crudos: limpiarlos es trabajo de
-- las etapas siguientes, que así pueden repetirse sin releer el volcado.

-- Cada entrada (palabra + categoría + etimología) de un volcado.
-- datos (JSON) lleva lo que vale para toda la entrada: relaciones a nivel de
-- palabra, tablas de traducción (solo a idiomas activos), etiquetas.
CREATE TABLE entrada_origen (
    id              INTEGER PRIMARY KEY,
    fuente_id       INTEGER NOT NULL REFERENCES fuente(id),
    desplazamiento  INTEGER NOT NULL,   -- byte de la línea en el volcado sin comprimir
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    pos_fuente      TEXT NOT NULL,      -- categoría tal como la da la fuente
    etimologia      TEXT,               -- n.º de etimología, si la fuente lo da
    datos           TEXT NOT NULL,
    UNIQUE (fuente_id, desplazamiento)
);
CREATE INDEX entrada_origen_lema ON entrada_origen (lema_id);

-- Cada acepción de esas entradas, todavía sin ID de Glosa.
-- clave es la que después va a acepcion_origen. definicion es NULL si la
-- fuente no la trae. datos (JSON) lleva glosas completas, etiquetas, temas,
-- ejemplos y relaciones propias de la acepción.
CREATE TABLE acepcion_candidata (
    id              INTEGER PRIMARY KEY,
    entrada_id      INTEGER NOT NULL REFERENCES entrada_origen(id),
    fuente_id       INTEGER NOT NULL REFERENCES fuente(id),
    clave           TEXT NOT NULL,
    orden           INTEGER NOT NULL,   -- orden dentro de la entrada
    definicion      TEXT,
    idioma_def      TEXT NOT NULL REFERENCES idioma(codigo),
    datos           TEXT NOT NULL,
    UNIQUE (fuente_id, clave),
    UNIQUE (entrada_id, orden)
);
