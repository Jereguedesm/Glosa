-- Definiciones vacías que se entienden con la de su palabra base:
-- "apabullante: que apabulla" enlaza a "apabullar". La base puede ser el mismo
-- texto con otra categoría ("metaphor", verbo → "metaphor", sustantivo).
CREATE TABLE definicion_enlace (
    acepcion_id     TEXT NOT NULL REFERENCES acepcion(id),
    lema_id         INTEGER NOT NULL REFERENCES lema(id),
    PRIMARY KEY (acepcion_id, lema_id)
) WITHOUT ROWID;
CREATE INDEX definicion_enlace_lema ON definicion_enlace (lema_id);
