# -*- coding: utf-8 -*-
"""SC2 Animation Fuzzy Matching algorithm (Art Tools Appendix §49).

Rules from the official documentation:
1. The first token of the query is REQUIRED: candidates missing it never match.
2. Token order in a model's animation name does NOT matter.
3. Token order in the query defines strictly descending importance: matching an
   earlier query token ALWAYS beats matching any number of later query tokens.
4. Extra tokens present in the candidate animation name but absent from the query
   are penalized (fewer unmatched extra tokens wins).
5. Two-digit variation tokens (``00``..``99``) are variation indices (an animation
   without a variation token implicitly has ``00``); candidates with identical
   base token sets score identically and form a random-choice pool.
6. Animations containing ``IGNORE`` are excluded.
"""

import re

_VARIANT_RE = re.compile(r'^\d{2}$')


def tokenize(name):
    """Split an animation name into (ordered_tokens_lower, variant_str_or_None)."""
    raw = [t for t in str(name or '').strip().split() if t]
    tokens = []
    variant = None
    for tok in raw:
        if _VARIANT_RE.match(tok):
            variant = tok
        else:
            tokens.append(tok.casefold())
    return tokens, variant


def match(query, candidates):
    """Evaluate ``query`` against model animation names ``candidates``.

    Returns a dict:
        {
            'query': str,
            'winners': list[str],   # tied best matches (empty if none match)
            'ranked': list[dict],   # all matching candidates in descending score order
        }
    Each entry in ``ranked`` has ``{'name', 'matched', 'extra', 'variant', 'score'}``.
    """
    q_tokens, _q_var = tokenize(query)
    if not q_tokens:
        return {'query': str(query or ''), 'winners': [], 'ranked': []}
    required = q_tokens[0]
    q_set = set(q_tokens)

    scored = []
    for cand in candidates:
        c_tokens, c_var = tokenize(cand)
        if not c_tokens:
            continue
        c_set = set(c_tokens)
        if 'ignore' in c_set:
            continue
        if required not in c_set:
            continue
        # Earlier query token match beats any number of later query token matches.
        match_vector = tuple(1 if tok in c_set else 0 for tok in q_tokens)
        extra_tokens = sorted(c_set - q_set)
        # Fewer unmatched extra tokens is strictly preferred when match_vector ties.
        score = (match_vector, -len(extra_tokens))
        scored.append({
            'name': cand,
            'matched': [tok for tok in q_tokens if tok in c_set],
            'extra': extra_tokens,
            'variant': c_var or '00',
            'score': score,
        })

    if not scored:
        return {'query': str(query or ''), 'winners': [], 'ranked': []}

    scored.sort(key=lambda item: item['score'], reverse=True)
    best_score = scored[0]['score']
    winners = [item['name'] for item in scored if item['score'] == best_score]
    return {'query': str(query or ''), 'winners': winners, 'ranked': scored}
