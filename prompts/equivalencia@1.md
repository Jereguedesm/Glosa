---
esquema: {"type":"object","properties":{"categoria":{"enum":["directa","lexica","cultural","no_corresponde"]},"direccion":{"enum":["mas_amplia","mas_estrecha","ninguna"]}},"required":["categoria","direccion"]}
---
Clasificá la equivalencia entre estas dos palabras.
Origen: {origen}
Destino: {destino}
Sentido buscado: {sentido}
directa = mismo sentido; lexica = sentido cercano con alcance distinto (decí si el destino es mas_amplia o mas_estrecha); cultural = sin equivalente real, función análoga; no_corresponde = las dos definiciones hablan de sentidos distintos. La dirección es solo para lexica; en las demás va ninguna.
