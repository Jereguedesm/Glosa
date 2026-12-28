---
esquema: {"type":"object","properties":{"o":{"type":"integer"},"d":{"type":"integer"},"r":{"enum":["directa","mas_amplia","mas_estrecha","cultural","no_corresponde"]}},"required":["o","d","r"]}
---
Un diccionario bilingüe une dos palabras, A y B. Elegí la acepción de cada una que comparte la traducción (o: número en la lista de A; d: número en la lista de B) y decí qué relación tienen (r):
directa: mismo sentido, aunque las definiciones estén redactadas distinto o una dé más detalles.
mas_amplia: B abarca claramente más casos que A.
mas_estrecha: B abarca claramente menos casos que A.
cultural: no hay equivalente real; B cumple una función parecida en la otra cultura.
no_corresponde: ninguna acepción de B tiene el sentido de A. Fijate bien: a veces falta la acepción correcta y las que hay hablan de otra cosa. Entonces d es 0.

Ejemplos:
A «coaster»: 1. A ship that trades along a coast. 2. A small mat placed under a glass. B «posavasos»: 1. Objeto que se pone debajo de los vasos. → {"o":2,"d":1,"r":"directa"}
A «lemon squeezer»: 1. A device for extracting juice from lemons. B «exprimidor»: 1. Aparato para sacar el jugo de las frutas. → {"o":1,"d":1,"r":"mas_amplia"}
A «Florence»: 1. A city in Italy. B «Florencia»: 1. Nombre de pila de mujer. → {"o":1,"d":0,"r":"no_corresponde"}
A «mouse»: 1. A device for moving the pointer on a screen. B «ratón»: 1. Mamífero roedor pequeño. 2. Persona tímida. → {"o":1,"d":0,"r":"no_corresponde"}

A «{origen}»{sentido}:
{acepciones_origen}
B «{destino}»:
{acepciones_destino}
