-- Esquema vigente de la base de trabajo de Glosa.
-- ARCHIVO GENERADO con `glosa esquema --escribir`: no editar a mano.
-- Los cambios se hacen con una migración nueva en glosa/migraciones/.
-- Los comentarios de cada tabla están en las migraciones y en
-- docs/modelo-de-datos.md.

CREATE TABLE acepcion (
    id              TEXT PRIMARY KEY REFERENCES id_emitido(id),
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    orden           INTEGER NOT NULL DEFAULT 0,   -- orden dentro del lema
    etiqueta        TEXT,
    definicion      TEXT,
    idioma_def      TEXT NOT NULL REFERENCES idioma(codigo),
    cili            TEXT,                         -- enlace a CILI (p. ej. 'i35545')
    origen          TEXT NOT NULL DEFAULT 'fuente' CHECK (origen IN (
                        'fuente','heuristica','modelo','manual')),
    fuente_id       INTEGER REFERENCES fuente(id),
    creada_en       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) WITHOUT ROWID;

CREATE TABLE acepcion_candidata (
    id              INTEGER PRIMARY KEY,
    entrada_id      INTEGER NOT NULL REFERENCES entrada_origen(id),
    fuente_id       INTEGER NOT NULL REFERENCES fuente(id),
    clave           TEXT NOT NULL,
    orden           INTEGER NOT NULL,   -- orden dentro de la entrada
    definicion      TEXT,
    idioma_def      TEXT NOT NULL REFERENCES idioma(codigo),
    datos           TEXT NOT NULL, clase TEXT
    CHECK (clase IN ('propia','abreviatura','flexion','variante','vacia')),
    UNIQUE (fuente_id, clave),
    UNIQUE (entrada_id, orden)
);

CREATE TABLE acepcion_origen (
    fuente_nombre   TEXT NOT NULL,     -- nombre lógico, estable entre volcados
    clave           TEXT NOT NULL,
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    visto_en        INTEGER REFERENCES fuente(id),   -- último volcado que la trajo
    PRIMARY KEY (fuente_nombre, clave)
) WITHOUT ROWID;

CREATE TABLE corrida (
    id              INTEGER PRIMARY KEY,
    etapa           TEXT NOT NULL,
    version         TEXT NOT NULL,
    iniciada_en     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    terminada_en    TEXT,
    procesadas      INTEGER NOT NULL DEFAULT 0,
    errores         INTEGER NOT NULL DEFAULT 0,
    respaldo        TEXT                -- ruta del respaldo tomado al cerrar
);

CREATE TABLE definicion_enlace (
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    PRIMARY KEY (acepcion_id, lema_id)
) WITHOUT ROWID;

CREATE TABLE depuracion (
    id              INTEGER PRIMARY KEY,
    entidad         TEXT NOT NULL CHECK (entidad IN ('lema','acepcion')),
    entidad_id      TEXT NOT NULL,
    criterio        TEXT NOT NULL,      -- p. ej. 'forma_flexionada', 'frecuencia_nula'
    detalle         TEXT,               -- valores concretos que dispararon el criterio
    efecto          TEXT NOT NULL DEFAULT 'excluir' CHECK (efecto IN ('excluir','revisar')),
    etapa           TEXT NOT NULL,
    version_etapa   TEXT NOT NULL,
    marcado_en      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (entidad, entidad_id, criterio)
);

CREATE TABLE ejemplo (
    id              INTEGER PRIMARY KEY,
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    texto           TEXT NOT NULL,
    origen          TEXT NOT NULL DEFAULT 'fuente' CHECK (origen IN (
                        'fuente','modelo','manual')),
    fuente_id       INTEGER REFERENCES fuente(id),
    generacion_id   INTEGER REFERENCES generacion(id)
);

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

CREATE TABLE entrada_traducciones (
    entrada_id  INTEGER PRIMARY KEY REFERENCES entrada_origen(id),
    datos       TEXT NOT NULL       -- JSON: {sentido: {idioma: [palabras]}}
);

CREATE TABLE etapa_estado (
    etapa           TEXT NOT NULL,
    entidad_id      TEXT NOT NULL,
    version         TEXT NOT NULL,      -- versión de la etapa (código o prompt)
    estado          TEXT NOT NULL CHECK (estado IN ('hecho','error')),
    detalle         TEXT,
    actualizado_en  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (etapa, entidad_id)
) WITHOUT ROWID;

CREATE TABLE forma (
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('flexion','variante')),
    destino_forma   TEXT NOT NULL,
    destino_lema_id INTEGER REFERENCES lema(id),
    PRIMARY KEY (lema_id, tipo, destino_forma)
) WITHOUT ROWID;

CREATE TABLE frecuencia (
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    fuente_id       INTEGER NOT NULL REFERENCES fuente(id),
    rango           INTEGER,
    por_millon      REAL, lista TEXT NOT NULL DEFAULT 'subtitulos',
    PRIMARY KEY (lema_id, fuente_id)
) WITHOUT ROWID;

CREATE TABLE frecuencia_combinada (
    lema_id         INTEGER PRIMARY KEY REFERENCES lema(id),
    zipf            REAL NOT NULL,      -- del promedio entre las listas del idioma
    zipf_max        REAL NOT NULL,      -- en la lista donde es más frecuente: es la que
                                        -- usa el corte, así algo es raro solo si lo es en todas
    listas          INTEGER NOT NULL,   -- en cuántas aparece
    libros_menos_subtitulos REAL        -- señal de registro: positivo, más escrito que hablado
, franja TEXT
    CHECK (franja IN ('muy_comun','comun','poco_comun','rara')), perfil_estimado TEXT
    CHECK (perfil_estimado IN ('escrito','oral','tecnico')));

CREATE TABLE fuente (
    id              INTEGER PRIMARY KEY,
    nombre          TEXT NOT NULL,          -- p. ej. 'kaikki-es-wiktionary'
    idioma          TEXT REFERENCES idioma(codigo),
    url             TEXT,
    licencia        TEXT NOT NULL,          -- p. ej. 'CC BY-SA 4.0'
    fecha_volcado   TEXT,                   -- fecha que declara la fuente
    sha256          TEXT,                   -- del archivo descargado
    ingresado_en    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (nombre, sha256)
);

CREATE TABLE generacion (
    id              INTEGER PRIMARY KEY,
    tarea           TEXT NOT NULL,      -- 'reescribir_circular', 'ejemplo', 'equivalencia'
    entidad_id      TEXT NOT NULL,
    modelo          TEXT NOT NULL,
    prompt          TEXT NOT NULL,      -- nombre y versión, p. ej. 'circular@1'
    salida          TEXT NOT NULL,      -- JSON validado contra el esquema del prompt
    estado          TEXT NOT NULL CHECK (estado IN ('aceptada','rechazada')),
    motivo_rechazo  TEXT,
    creada_en       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE id_emitido (
    id          TEXT PRIMARY KEY CHECK (length(id) = 8),
    emitido_en  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) WITHOUT ROWID;

CREATE TABLE idioma (
    codigo      TEXT PRIMARY KEY,
    iso639_3    TEXT NOT NULL UNIQUE,
    nombre      TEXT NOT NULL
);

CREATE TABLE lema (
    id              INTEGER PRIMARY KEY,
    forma           TEXT NOT NULL,
    idioma          TEXT NOT NULL REFERENCES idioma(codigo),
    pos             TEXT NOT NULL CHECK (pos IN (
                        'NOUN','VERB','ADJ','ADV','PRON','DET','ADP','CCONJ',
                        'SCONJ','NUM','PART','INTJ','PROPN','AUX','SYM',
                        'PUNCT','X')),
    tipo_entrada    TEXT NOT NULL DEFAULT 'palabra' CHECK (tipo_entrada IN (
                        'palabra','locucion','afijo','abreviatura','sigla',
                        'simbolo','forma_flexionada','variante','otro')),
    fuente_id       INTEGER REFERENCES fuente(id),
    UNIQUE (forma, idioma, pos, tipo_entrada)
);

CREATE TABLE marca (
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('region','registro','dominio','uso')),
    valor           TEXT NOT NULL,
    fuente_id       INTEGER REFERENCES fuente(id),
    PRIMARY KEY (acepcion_id, tipo, valor)
) WITHOUT ROWID;

CREATE TABLE marca_candidata (
    candidata_id    INTEGER NOT NULL REFERENCES acepcion_candidata(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('region','registro','dominio','uso')),
    valor           TEXT NOT NULL,
    PRIMARY KEY (candidata_id, tipo, valor)
) WITHOUT ROWID;

CREATE TABLE migracion ( version INTEGER PRIMARY KEY, nombre TEXT NOT NULL, aplicada_en TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));

CREATE TABLE par_traduccion (
    entrada_id      INTEGER NOT NULL REFERENCES entrada_origen(id),
    fila            INTEGER NOT NULL,   -- posición en la tabla de la entrada
    origen_lema_id  INTEGER NOT NULL REFERENCES lema(id),
    destino_lema_id INTEGER REFERENCES lema(id),
    palabra         TEXT NOT NULL,      -- la traducción tal como está en la fuente
    sentido         TEXT,               -- glosa o número de acepción que da la fuente
    por_forma       INTEGER NOT NULL DEFAULT 0 CHECK (por_forma IN (0, 1)),
                                        -- la fuente da una forma y se pasó a su lema
    estado          TEXT NOT NULL CHECK (estado IN (
                        'modelo',       -- tiene que decidir el modelo
                        'directa',      -- una acepción por lado y se listan mutuamente
                        'repetida',     -- el mismo par ya está en otra fila
                        'sin_destino')),-- la traducción no es una entrada vigente
    PRIMARY KEY (entrada_id, fila),
    CHECK ((destino_lema_id IS NULL) = (estado = 'sin_destino'))
) WITHOUT ROWID;

CREATE TABLE relacion (
    origen_id       TEXT NOT NULL REFERENCES acepcion(id),
    destino_id      TEXT NOT NULL REFERENCES acepcion(id),
    tipo            TEXT NOT NULL CHECK (tipo IN (
                        'sinonimo','antonimo','hiperonimo','hiponimo',
                        'meronimo','holonimo')),
    estado          TEXT NOT NULL DEFAULT 'confirmada' CHECK (estado IN (
                        'confirmada','pendiente')),
    origen          TEXT NOT NULL CHECK (origen IN (
                        'fuente','heuristica','modelo','manual')),
    fuente_id       INTEGER REFERENCES fuente(id),
    PRIMARY KEY (origen_id, destino_id, tipo),
    CHECK (origen_id <> destino_id)
) WITHOUT ROWID;

CREATE TABLE relacion_sin_resolver (
    id              INTEGER PRIMARY KEY,
    origen_id       TEXT NOT NULL REFERENCES acepcion(id),
    destino_forma   TEXT NOT NULL,
    destino_idioma  TEXT NOT NULL REFERENCES idioma(codigo),
    tipo            TEXT NOT NULL,
    motivo          TEXT NOT NULL,      -- por qué no se resolvió
    fuente_id       INTEGER REFERENCES fuente(id)
);

CREATE TABLE senal_par (
    entrada_id  INTEGER NOT NULL,
    fila        INTEGER NOT NULL,
    datos       TEXT NOT NULL,      -- JSON: {o: [ID], d: [ID], s: [[señales], ...]}
    PRIMARY KEY (entrada_id, fila),
    FOREIGN KEY (entrada_id, fila) REFERENCES par_traduccion(entrada_id, fila)
) WITHOUT ROWID;

CREATE TABLE traduccion (
    id                  INTEGER PRIMARY KEY,
    origen_id           TEXT NOT NULL REFERENCES acepcion(id),
    destino_id          TEXT REFERENCES acepcion(id),
    destino_lema_id     INTEGER REFERENCES lema(id),
    categoria           TEXT NOT NULL CHECK (categoria IN ('directa','lexica','cultural')),
    direccion           TEXT CHECK (direccion IN ('mas_amplia','mas_estrecha')),
    registro_distinto   INTEGER NOT NULL DEFAULT 0 CHECK (registro_distinto IN (0, 1)),
    estado              TEXT NOT NULL DEFAULT 'provisoria' CHECK (estado IN (
                            'provisoria','confirmada','rechazada')),
    origen              TEXT NOT NULL CHECK (origen IN (
                            'fuente','heuristica','modelo','manual')),
    fuente_id           INTEGER REFERENCES fuente(id),
    generacion_id       INTEGER REFERENCES generacion(id), seguridad REAL,
    CHECK (destino_id IS NOT NULL OR destino_lema_id IS NOT NULL),
    CHECK (direccion IS NULL OR categoria = 'lexica'),
    UNIQUE (origen_id, destino_id, destino_lema_id)
);

CREATE INDEX acepcion_cili ON acepcion (cili) WHERE cili IS NOT NULL;

CREATE INDEX acepcion_lema ON acepcion (lema_id, orden);

CREATE INDEX acepcion_origen_acepcion ON acepcion_origen (acepcion_id);

CREATE INDEX definicion_enlace_lema ON definicion_enlace (lema_id);

CREATE INDEX ejemplo_acepcion ON ejemplo (acepcion_id);

CREATE INDEX entrada_origen_lema ON entrada_origen (lema_id);

CREATE INDEX forma_destino ON forma (destino_lema_id);

CREATE INDEX generacion_entidad ON generacion (entidad_id, tarea);

CREATE INDEX lema_idioma_forma ON lema (idioma, forma);

CREATE INDEX par_traduccion_estado ON par_traduccion (estado);

CREATE INDEX relacion_destino ON relacion (destino_id);

CREATE INDEX traduccion_destino ON traduccion (destino_id);

CREATE INDEX traduccion_generacion ON traduccion (generacion_id) WHERE generacion_id IS NOT NULL;

CREATE INDEX traduccion_origen ON traduccion (origen_id);
