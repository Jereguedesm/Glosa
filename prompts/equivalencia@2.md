---
esquema: {"type":"object","properties":{"origen":{"type":"integer"},"destino":{"type":"integer"},"categoria":{"enum":["directa","lexica","cultural","no_corresponde"]},"direccion":{"enum":["mas_amplia","mas_estrecha","ninguna"]}},"required":["origen","destino","categoria","direccion"]}
---
Un diccionario bilingüe da «{destino}» como traducción de «{origen}»{sentido}. Decidí qué acepción de cada palabra une esa traducción y qué tipo de equivalencia es.

Acepciones de «{origen}»:
{acepciones_origen}

Acepciones de «{destino}»:
{acepciones_destino}

origen y destino: el número de la acepción elegida en cada lista.
categoria: directa = mismo sentido, aunque las definiciones estén redactadas distinto o una dé más detalles; lexica = sentido cercano, pero una palabra abarca claramente más casos que la otra (direccion: el destino es mas_amplia o mas_estrecha que el origen); cultural = no hay equivalente real, solo algo con una función análoga en la otra cultura; no_corresponde = ninguna acepción del destino tiene ese sentido (destino: 0).
direccion va solo con lexica; en las demás, ninguna.
