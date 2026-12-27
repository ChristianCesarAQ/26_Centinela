"""Índice léxico TF-IDF implementado con NumPy.

Aporta a la búsqueda híbrida las coincidencias exactas de términos técnicos, como
``dst_ports_distinct``, SYN o nmap, que un modelo semántico puede pasar por alto.
Reproduce la línea base léxica de rag_eval/ para que sus resultados sean aplicables.
"""

from __future__ import annotations

import re
import unicodedata

import numpy as np

# Palabras vacías, sin tildes. Debe coincidir con la lista de rag_eval/comparar_embeddings.py.
STOPWORDS = set(
    [
        "a",
        "al",
        "algo",
        "algun",
        "alguna",
        "algunos",
        "ante",
        "antes",
        "asi",
        "aun",
        "como",
        "con",
        "contra",
        "cual",
        "cuando",
        "de",
        "del",
        "desde",
        "donde",
        "durante",
        "e",
        "el",
        "ella",
        "ellas",
        "ellos",
        "en",
        "entre",
        "era",
        "eran",
        "es",
        "esa",
        "esas",
        "ese",
        "eso",
        "esos",
        "esta",
        "estaba",
        "estan",
        "estas",
        "este",
        "esto",
        "estos",
        "fue",
        "fueron",
        "ha",
        "han",
        "hasta",
        "hay",
        "la",
        "las",
        "le",
        "les",
        "lo",
        "los",
        "mas",
        "me",
        "mi",
        "mientras",
        "muy",
        "ni",
        "no",
        "nos",
        "o",
        "otra",
        "otras",
        "otro",
        "otros",
        "para",
        "pero",
        "poco",
        "por",
        "porque",
        "que",
        "quien",
        "se",
        "sea",
        "ser",
        "si",
        "sido",
        "sin",
        "sobre",
        "solo",
        "su",
        "sus",
        "tambien",
        "tan",
        "tanto",
        "te",
        "tiene",
        "tienen",
        "todo",
        "todos",
        "tu",
        "un",
        "una",
        "uno",
        "unos",
        "y",
        "ya",
    ]
)


def tokenize(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))  # elimina los diacríticos
    return [w for w in re.findall(r"[a-z0-9_]+", t) if len(w) > 1 and w not in STOPWORDS]


class TfidfIndex:
    """Matriz TF-IDF con frecuencia logarítmica, idf suavizado y vectores normalizados."""

    def __init__(self, texts: list[str]) -> None:
        tokens = [tokenize(t) for t in texts]
        words = sorted({w for ts in tokens for w in ts})
        self.vocabulary = {w: i for i, w in enumerate(words)}
        df = np.zeros(len(words))
        for ts in tokens:
            for w in set(ts):
                df[self.vocabulary[w]] += 1
        self.idf = np.log((1 + len(texts)) / (1 + df)) + 1.0
        self.matrix = self._vectorize(tokens)

    def _vectorize(self, token_lists: list[list[str]]) -> np.ndarray:
        counts = np.zeros((len(token_lists), len(self.vocabulary)))
        for i, ts in enumerate(token_lists):
            for w in ts:
                j = self.vocabulary.get(w)  # los términos ajenos al corpus no puntúan
                if j is not None:
                    counts[i, j] += 1.0
        tf = np.zeros_like(counts)
        present = counts > 0
        tf[present] = 1.0 + np.log(counts[present])
        m = tf * self.idf
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(norms == 0, 1.0, norms)

    def scores(self, query: str) -> np.ndarray:
        """Similitud coseno con cada texto indexado; cero si no comparten términos."""
        q = self._vectorize([tokenize(query)])[0]
        return self.matrix @ q
