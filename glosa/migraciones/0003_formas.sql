-- Migración 0003: formas flexionadas y variantes, separadas de los lemas.
--
-- Una conjugación, un plural o una grafía alternativa no es una entrada del
-- diccionario, pero hace falta para llegar a la entrada desde la forma que
-- alguien consulta ('corrió' → 'correr', 'setiembre' → 'septiembre').

-- lema_id es la forma; destino_forma, la palabra a la que remite la fuente.
-- destino_lema_id es la entrada que queda en el diccionario (siguiendo la
-- cadena si el destino también es una forma), o NULL si no está en la base.
CREATE TABLE forma (
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('flexion','variante')),
    destino_forma   TEXT NOT NULL,
    destino_lema_id INTEGER REFERENCES lema(id),
    PRIMARY KEY (lema_id, tipo, destino_forma)
) WITHOUT ROWID;
CREATE INDEX forma_destino ON forma (destino_lema_id);

-- Qué es cada acepción candidata, según la etapa normalizacion:
--   propia      : define algo; es la que después recibe ID.
--   abreviatura : sigla o acortamiento de otra expresión; también se queda.
--   flexion     : solo dice de qué palabra es forma.
--   variante    : solo dice de qué palabra es otra grafía.
--   vacia       : la fuente no trae definición.
ALTER TABLE acepcion_candidata ADD COLUMN clase TEXT
    CHECK (clase IN ('propia','abreviatura','flexion','variante','vacia'));
