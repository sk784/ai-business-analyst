"""Bounded rank fusion; lexical relevance plus semantic similarity, not legal proof."""
import re

from .lexical import rank_lexical

# These are intentionally generic domain synonyms, not document IDs or golden facts.
PAYMENT = re.compile(r"оплат|плат[её]ж|перечисл|перевод|погаш|расч[её]т", re.I)
TIMING = re.compile(r"срок|когда|дат[аыуе]|дн(?:ей|я)|день|времен|отсроч", re.I)
PENALTY = re.compile(r"\b(?:штраф|неустой|пен[ияе])", re.I)
FUSION_K = 20
CANDIDATES = 20


def expand_term_query(query):
    # Preserve the literal query and scope. Do not expand penalties into terms.
    if PAYMENT.search(query) and TIMING.search(query) and not PENALTY.search(query):
        return query + " срок оплаты подтвержденного счета"
    return query


def rank_hybrid(chunks, query, semantic, k):
    lexical = rank_lexical(chunks, query, CANDIDATES)
    # Expansion is a bounded aid for paraphrases with no lexical signal.
    # Do not dilute an existing exact match with generic frequent terms.
    if not lexical:
        expanded = expand_term_query(query)
        if expanded != query:
            lexical = rank_lexical(chunks, expanded, CANDIDATES)
    ranks = {}
    by_id = {c.id: c for c in chunks}
    lex_order = {}
    # Equal RRF weights; when exactly tied, favor actual lexical matches.
    for rank,(chunk,_) in enumerate(lexical,1):
        lex_order[chunk.id] = rank
        ranks[chunk.id] = ranks.get(chunk.id,0.0) + 1/(FUSION_K+rank)
    for rank,(cid,_) in enumerate(semantic,1):
        if cid not in by_id:
            raise ValueError("out of scope candidate")
        ranks[cid] = ranks.get(cid,0.0) + 1/(FUSION_K+rank)
    # Stable tie break independent of database row iteration.
    ordered = sorted(ranks, key=lambda cid:(-ranks[cid],lex_order.get(cid,CANDIDATES+1),str(cid)))
    return [(by_id[cid],ranks[cid]) for cid in ordered[:k]]
