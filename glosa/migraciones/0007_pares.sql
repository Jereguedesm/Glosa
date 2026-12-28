-- Cada fila de las tablas de traducción, con lo que el código pudo resolver
-- antes de recurrir al modelo. No se descarta ninguna: estado dice por qué
-- una fila no necesita al modelo.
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
CREATE INDEX par_traduccion_estado ON par_traduccion (estado);
