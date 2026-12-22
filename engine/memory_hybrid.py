"""Combine ranked original text matches and optional local neighbors."""

from collections import Counter
import json
import re

from local_semantic import retrieve
from task_context import words


def comparison_parts(query):
    """Split only two explicit sides. Ordinary conjunctions can be conditions."""
    prompt = query.split('?', 1)[0].strip()
    action = re.match(r'(?i)^(?:please\s+)?(?:compare|contrast)\s+', prompt)
    if action:
        prompt = prompt[action.end():]
    parts = re.split(r'\s+(?:versus|vs\.?|compared (?:with|to))\s+', prompt, flags=re.I)
    if len(parts) == 1 and action:
        parts = re.split(r'\s+(?:with|against|and)\s+', prompt, flags=re.I)
    if len(parts) != 2:
        return ()
    left, right = (set(words(p, include_numbers=True)) for p in parts)
    return tuple(parts) if left - right and right - left else ()


def _combine(db, query, lexical, dense, window, filters, limit):
    import memory_inspection as inspect

    # The numeric index proposes row IDs. Only current eligible originals can supply excerpts.
    wanted = {rid for rid, *_ in dense}
    params, _, eligible, _ = inspect.history_filters(window, **filters)
    rows = {row['rid']: row for row in db.execute(f"""
        SELECT m.rowid AS rid,{inspect.MESSAGE_FIELDS} FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE {eligible} AND m.rowid IN (SELECT value FROM json_each(:ids))""",
        dict(params, ids=json.dumps(sorted(wanted))))}
    terms = inspect.search_terms(query)
    scores, refs, seen = Counter(), {}, set()
    for rank, ref in enumerate(lexical):
        key = ref['chat_id'], ref['node']
        refs[key] = ref
        scores[key] += 1/(20 + rank)
    for rank, (rid, start, end, similarity) in enumerate(dense):
        if rid in seen or rid not in rows:
            continue
        row = rows[rid]
        key = row['chat_id'], row['node']
        if key not in refs and similarity < .56:
            continue
        seen.add(rid)
        if key not in refs:
            refs[key] = inspect.message_excerpt(db, row, start, 1100)
        scores[key] += 1/(20 + rank)
    for key, ref in refs.items():
        overlap = len(inspect.term_matches(terms, ref['text']))/max(1, len(terms))
        scores[key] += .035*overlap + .002*(ref['role'] == 'user')
    output, counts = [], Counter()
    for key, _ in scores.most_common():
        if not filters['chat_id'] and counts[key[0]] >= 3:
            continue
        counts[key[0]] += 1
        output.append(refs[key])
        if len(output) >= limit:
            break
    return output


def history(db, queries, window, filters, limit):
    import memory_inspection as inspect

    if len(queries) == 1 and limit >= 2:
        parts = comparison_parts(queries[0])
        if parts:
            # Reserve the first round for both sides, even on lexical fallback.
            queries = [*parts, *queries]
    neighbors, reason = retrieve(db, queries, window, **filters, limit=max(80, limit*15))
    batches = []
    for i, query in enumerate(queries):
        hits = inspect.history_hits(db, query, window, **filters,
                                    limit=limit if neighbors is None else max(limit, 24))
        if neighbors is not None:
            hits = _combine(db, query, hits, neighbors[i], window, filters, limit)
        batches.append(hits)
    return queries, batches, reason
