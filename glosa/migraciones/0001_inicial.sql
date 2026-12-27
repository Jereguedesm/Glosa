-- Migración 0001: esquema inicial de Glosa.
--
-- Reglas que el esquema hace cumplir:
--   * Ningún ID de acepción se reutiliza: todo ID emitido queda en id_emitido
--     para siempre, y acepcion.id apunta ahí.
--   * Nada se borra: la depuración se registra en la tabla depuracion.
--   * Todo dato sabe de dónde viene (fuente_id u origen).
--   * Nada específico de un idioma: los idiomas viven en la tabla idioma y en
--     config/idiomas.yaml.
--
-- schema/schema.sql es la referencia legible del esquema vigente. Un test
-- comprueba que coincida con el resultado de aplicar todas las migraciones.

-- Idiomas habilitados. codigo es ISO 639-1 cuando existe (es, en, de, pt) y
-- ISO 639-3 si no; iso639_3 siempre se completa.
CREATE TABLE idioma (
    codigo      TEXT PRIMARY KEY,
    iso639_3    TEXT NOT NULL UNIQUE,
    nombre      TEXT NOT NULL
);

-- Cada volcado o lista que entra a la base. Un volcado nuevo de la misma
-- fuente es una fila nueva: la procedencia de cada dato queda fechada.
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

-- Lema: forma canónica + idioma + categoría gramatical.
-- pos usa las etiquetas universales de Universal Dependencies (UPOS):
-- NOUN, VERB, ADJ, ADV, PRON, DET, ADP, CCONJ, SCONJ, NUM, PART, INTJ,
-- PROPN, AUX, SYM, PUNCT, X. Lo que la fuente distinga más fino (locución,
-- sufijo, abreviatura) va en tipo_entrada.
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
CREATE INDEX lema_idioma_forma ON lema (idioma, forma);

-- Registro de todo ID de acepción emitido. Nunca se borra una fila: así un ID
-- no puede volver a salir aunque su acepción se descarte.
CREATE TABLE id_emitido (
    id          TEXT PRIMARY KEY CHECK (length(id) = 8),
    emitido_en  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) WITHOUT ROWID;

-- Acepción: la unidad del diccionario. id es opaco, aleatorio y fijo.
-- etiqueta es un nombre legible para humanos (p. ej. 'banco#asiento') que
-- puede cambiar; el id no.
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
CREATE INDEX acepcion_lema ON acepcion (lema_id, orden);
CREATE INDEX acepcion_cili ON acepcion (cili) WHERE cili IS NOT NULL;

-- Asocia cada acepción de una fuente con su ID de Glosa. Es lo que permite
-- procesar un volcado nuevo sin renumerar: si la clave ya existe, se reusa
-- el ID. clave la arma la etapa de ingesta (ver docs/modelo-de-datos.md).
CREATE TABLE acepcion_origen (
    fuente_nombre   TEXT NOT NULL,     -- nombre lógico, estable entre volcados
    clave           TEXT NOT NULL,
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    visto_en        INTEGER REFERENCES fuente(id),   -- último volcado que la trajo
    PRIMARY KEY (fuente_nombre, clave)
) WITHOUT ROWID;
CREATE INDEX acepcion_origen_acepcion ON acepcion_origen (acepcion_id);

-- Marcas descriptivas (no juicios): región, registro, dominio, uso.
-- Ejemplos: ('region','AR'), ('registro','coloquial'), ('dominio','medicina'),
-- ('uso','arcaico').
CREATE TABLE marca (
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('region','registro','dominio','uso')),
    valor           TEXT NOT NULL,
    fuente_id       INTEGER REFERENCES fuente(id),
    PRIMARY KEY (acepcion_id, tipo, valor)
) WITHOUT ROWID;

-- Ejemplos de uso.
CREATE TABLE ejemplo (
    id              INTEGER PRIMARY KEY,
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    texto           TEXT NOT NULL,
    origen          TEXT NOT NULL DEFAULT 'fuente' CHECK (origen IN (
                        'fuente','modelo','manual')),
    fuente_id       INTEGER REFERENCES fuente(id),
    generacion_id   INTEGER REFERENCES generacion(id)
);
CREATE INDEX ejemplo_acepcion ON ejemplo (acepcion_id);

-- Relaciones semánticas entre acepciones del mismo idioma.
-- estado 'pendiente' = la fuente la daba a nivel de palabra y no se pudo
-- asignar con seguridad a una acepción; no se adivina.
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
CREATE INDEX relacion_destino ON relacion (destino_id);

-- Relaciones que la fuente da contra una palabra y todavía no tienen
-- acepción de destino. Quedan registradas para resolverlas después.
CREATE TABLE relacion_sin_resolver (
    id              INTEGER PRIMARY KEY,
    origen_id       TEXT NOT NULL REFERENCES acepcion(id),
    destino_forma   TEXT NOT NULL,
    destino_idioma  TEXT NOT NULL REFERENCES idioma(codigo),
    tipo            TEXT NOT NULL,
    motivo          TEXT NOT NULL,      -- por qué no se resolvió
    fuente_id       INTEGER REFERENCES fuente(id)
);

-- Equivalencias entre idiomas, de acepción a acepción, con las categorías de
-- OntoLex vartrans (trcat):
--   directa  : mismo sentido, intercambiables.
--   lexica   : sentido cercano pero de alcance distinto; direccion dice si el
--              destino es más amplio o más estrecho que el origen.
--   cultural : no hay equivalente real; el destino cumple una función
--              análoga en su cultura.
-- registro_distinto se marca aparte (p. ej. coloquial ↔ neutro).
-- Mientras la acepción de destino no se resuelva, destino_id queda NULL y
-- destino_lema_id dice al menos a qué palabra apunta.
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
    generacion_id       INTEGER REFERENCES generacion(id),
    CHECK (destino_id IS NOT NULL OR destino_lema_id IS NOT NULL),
    CHECK (direccion IS NULL OR categoria = 'lexica'),
    UNIQUE (origen_id, destino_id, destino_lema_id)
);
CREATE INDEX traduccion_origen ON traduccion (origen_id);
CREATE INDEX traduccion_destino ON traduccion (destino_id);

-- Frecuencia por lema, por fuente. rango 1 = la más frecuente.
CREATE TABLE frecuencia (
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    fuente_id       INTEGER NOT NULL REFERENCES fuente(id),
    rango           INTEGER,
    por_millon      REAL,
    PRIMARY KEY (lema_id, fuente_id)
) WITHOUT ROWID;

-- Depuración: marcas con motivo. Nunca se borra la entrada marcada.
-- Los criterios están documentados en docs/depuracion.md. El export
-- 'curado' excluye lo marcado con efecto = 'excluir'; el 'completo' lo
-- incluye todo, con sus marcas.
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

-- Cada salida del modelo local, aceptada o rechazada. Lo generado nunca pisa
-- un dato de la fuente: se guarda aquí y, si pasa los controles, se enlaza.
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
CREATE INDEX generacion_entidad ON generacion (entidad_id, tarea);

-- Estado por etapa y por entidad. Una etapa procesa una entidad dentro de
-- una transacción que también escribe esta fila: si se corta la luz, o la
-- entidad quedó hecha entera o no quedó nada.
CREATE TABLE etapa_estado (
    etapa           TEXT NOT NULL,
    entidad_id      TEXT NOT NULL,
    version         TEXT NOT NULL,      -- versión de la etapa (código o prompt)
    estado          TEXT NOT NULL CHECK (estado IN ('hecho','error')),
    detalle         TEXT,
    actualizado_en  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (etapa, entidad_id)
) WITHOUT ROWID;

-- Corridas de etapas, para status y para auditar.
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
