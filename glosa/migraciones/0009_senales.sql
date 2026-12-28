-- Traducciones de la fuente a todos los idiomas, no solo a los activos: que dos
-- acepciones compartan la palabra francesa o alemana dice que nombran lo mismo.
-- Solo para las entradas que participan de algún par.
CREATE TABLE entrada_traducciones (
    entrada_id  INTEGER PRIMARY KEY REFERENCES entrada_origen(id),
    datos       TEXT NOT NULL       -- JSON: {sentido: {idioma: [palabras]}}
);
-- Señales de cada par, por combinación de acepciones. Se pueden recalcular:
-- son trabajo intermedio entre las etapas senales y modelo_equivalencias.
CREATE TABLE senal_par (
    entrada_id  INTEGER NOT NULL,
    fila        INTEGER NOT NULL,
    datos       TEXT NOT NULL,      -- JSON: {o: [ID], d: [ID], s: [[señales], ...]}
    PRIMARY KEY (entrada_id, fila),
    FOREIGN KEY (entrada_id, fila) REFERENCES par_traduccion(entrada_id, fila)
) WITHOUT ROWID;
-- Probabilidad que le da el combinador a la equivalencia elegida (0 a 1).
ALTER TABLE traduccion ADD COLUMN seguridad REAL;
