"""Correspondencia entre las categorías de wiktextract y UPOS.

wiktextract (el extractor que usa kaikki.org) normaliza el campo `pos` a
nombres en inglés para todas las ediciones de Wiktionary. Aquí se traducen a
las etiquetas universales de Universal Dependencies, más un tipo de entrada
para lo que UPOS no distingue.
"""

from __future__ import annotations

# pos de wiktextract -> (UPOS, tipo_entrada)
WIKTEXTRACT_A_UPOS: dict[str, tuple[str, str]] = {
    "noun": ("NOUN", "palabra"),
    "verb": ("VERB", "palabra"),
    "participle": ("VERB", "palabra"),
    "adj": ("ADJ", "palabra"),
    "adv": ("ADV", "palabra"),
    "pron": ("PRON", "palabra"),
    "det": ("DET", "palabra"),
    "article": ("DET", "palabra"),
    "prep": ("ADP", "palabra"),
    "postp": ("ADP", "palabra"),
    "conj": ("CCONJ", "palabra"),
    "num": ("NUM", "palabra"),
    "particle": ("PART", "palabra"),
    "intj": ("INTJ", "palabra"),
    "name": ("PROPN", "palabra"),
    "phrase": ("X", "locucion"),
    "prep_phrase": ("ADP", "locucion"),
    "proverb": ("X", "locucion"),
    "contraction": ("X", "abreviatura"),
    "abbrev": ("X", "abreviatura"),
    "prefix": ("X", "afijo"),
    "suffix": ("X", "afijo"),
    "infix": ("X", "afijo"),
    "interfix": ("X", "afijo"),
    "affix": ("X", "afijo"),
    "symbol": ("SYM", "simbolo"),
    "character": ("SYM", "simbolo"),
    "punct": ("PUNCT", "simbolo"),
}


def a_upos(pos_wiktextract: str) -> tuple[str, str]:
    """Devuelve (UPOS, tipo_entrada). Lo desconocido va como ('X', 'otro')."""
    return WIKTEXTRACT_A_UPOS.get((pos_wiktextract or "").strip().lower(), ("X", "otro"))
