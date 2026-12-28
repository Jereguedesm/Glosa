-- Varias listas de frecuencia por idioma (subtítulos, Wikipedia, libros) y su
-- resumen por lema, que se rehace entero al cargar cada lista.
ALTER TABLE frecuencia ADD COLUMN lista TEXT NOT NULL DEFAULT 'subtitulos';

CREATE TABLE frecuencia_combinada (
    lema_id         INTEGER PRIMARY KEY REFERENCES lema(id),
    zipf            REAL NOT NULL,      -- del promedio entre las listas del idioma
    zipf_max        REAL NOT NULL,      -- en la lista donde es más frecuente: es la que
                                        -- usa el corte, así algo es raro solo si lo es en todas
    listas          INTEGER NOT NULL,   -- en cuántas aparece
    libros_menos_subtitulos REAL        -- señal de registro: positivo, más escrito que hablado
);
