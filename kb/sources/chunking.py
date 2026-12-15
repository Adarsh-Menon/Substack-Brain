"""Split clean article text into overlapping, character-bounded chunks.

Chunks are cut on whitespace, never mid-word. Each chunk is at most
``chunk_size`` characters (unless a single word is longer than that), and
consecutive chunks share roughly ``chunk_overlap`` characters so that an idea
straddling a boundary is fully present in at least one chunk.
"""

import re

_WORD = re.compile(r"\S+")


def chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 150) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    words = [(m.start(), m.end()) for m in _WORD.finditer(text)]
    if not words:
        return []

    chunks: list[str] = []
    i = 0
    n = len(words)
    while i < n:
        start = words[i][0]
        j = i + 1  # always take at least one word
        while j < n and words[j][1] - start <= chunk_size:
            j += 1
        end = words[j - 1][1]
        chunks.append(text[start:end])
        if j >= n:
            break
        # Next chunk starts at the first word that begins inside the overlap
        # window, but always moves forward by at least one word.
        next_i = j
        for k in range(i + 1, j):
            if words[k][0] >= end - chunk_overlap:
                next_i = k
                break
        i = next_i
    return chunks
