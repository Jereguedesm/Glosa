-- La etapa modelo_equivalencias busca lo que escribió para un par al reprocesarlo.
CREATE INDEX traduccion_generacion ON traduccion (generacion_id) WHERE generacion_id IS NOT NULL;
