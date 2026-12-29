"""Dependency-free lexical baseline: token overlap with IDF and Russian prefix matching."""
from collections import Counter
import math
import re

from .chunks import Chunk
from .scope import MENTION

TOKEN = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)
STOP = frozenset("и в во с со на по из от до для о об за к у не ли то это что как какой какая какие "
                 "какого какой сколько где когда почему ли же а но или назови покажи".split())


def terms(value: str) -> list[str]:
    value = MENTION.sub(" ", value).casefold().replace("ё", "е")
    # Prefix comparison is a deliberately simple lexical morphology heuristic.
    return [w[:5] if len(w) >= 6 and w.isalpha() else w
            for w in TOKEN.findall(value) if w not in STOP and len(w) >= 2]


def rank_lexical(chunks: tuple[Chunk, ...], query: str, k: int):
    q = set(terms(query))
    if not q or not chunks:
        return []
    counts = [Counter(terms(c.text)) for c in chunks]
    freq = Counter(t for counts_i in counts for t in counts_i)
    n = len(chunks)
    avg_len = sum(sum(x.values()) for x in counts) / n or 1.0
    scored = []
    for chunk, counts_i in zip(chunks, counts):
        length = sum(counts_i.values())
        score = 0.0
        for term in sorted(q & counts_i.keys()):
            tf = counts_i[term]
            idf = math.log(1 + (n - freq[term] + 0.5) / (freq[term] + 0.5))
            score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / avg_len))
        if score > 0:
            scored.append((chunk, score))
    return sorted(scored, key=lambda x: (-x[1], str(x[0].document_id), x[0].page, x[0].ordinal))[:k]
