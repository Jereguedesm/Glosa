-- Registro, uso y región de cada acepción candidata, según las etiquetas de la
-- fuente. La etapa acepciones las pasa a `marca` cuando emite el ID.
CREATE TABLE marca_candidata (
    candidata_id    INTEGER NOT NULL REFERENCES acepcion_candidata(id),
    tipo            TEXT NOT NULL CHECK (tipo IN ('region','registro','dominio','uso')),
    valor           TEXT NOT NULL,
    PRIMARY KEY (candidata_id, tipo, valor)
) WITHOUT ROWID;

-- Derivados de la frecuencia, por palabra. perfil_estimado sale de comparar las
-- listas: es una ESTIMACIÓN estadística, no una marca de registro de la fuente.
ALTER TABLE frecuencia_combinada ADD COLUMN franja TEXT
    CHECK (franja IN ('muy_comun','comun','poco_comun','rara'));
ALTER TABLE frecuencia_combinada ADD COLUMN perfil_estimado TEXT
    CHECK (perfil_estimado IN ('escrito','oral','tecnico'));
