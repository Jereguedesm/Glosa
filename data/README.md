# data/

Carpeta de trabajo local. Todo su contenido, salvo este archivo, está fuera de git.

```
data/
  raw/    volcados descargados (kaikki, listas de frecuencia, WordNet), sin tocar
  work/   glosa.db (base de trabajo, SQLite en WAL) y respaldos por etapa
  out/    archivos exportados, listos para subir como Release
```

No pongas esta carpeta en una unidad de red ni en una carpeta sincronizada (OneDrive, Dropbox, Google Drive): SQLite en modo WAL necesita un disco local, y la sincronización puede corromper la base mientras se escribe.
