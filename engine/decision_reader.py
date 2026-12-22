"""Select evidence in branch order. Do not infer agreement from sequence alone."""

import re

from task_context import GENERIC, excerpt_range, words

REVISION = re.compile(r"\b(?:actually|instead|no longer|changed? my mind|correction|replace|revise|"
                      r"scratch that|switch to|forget that|from now on|i meant|now use|undo|"
                      r"revert|roll back|cancel|withdraw|keep the rest)\b", re.I)
CONDITION = re.compile(r"\b(?:only|unless|until|before|after|except|as long as|if|do not|don['’]?t|never|"
                       r"without|hold off|wait for|pause|approval|not yet|must|provided|still|limit)\b", re.I)
REPLY = re.compile(r"^\s*(?:yes|no|ok(?:ay)?|sure|approved|go ahead|proceed|stop|hold on)\b", re.I)


def focused(db, records, question, anchor, center_offset, limit, size):
    from memory_inspection import (DECISION_QUERY_WORDS, THEME_PROMPT_WORDS, message_excerpt,
                                   passage_frame, safe_excerpt)

    def adjacent(left, right):
        return (0 <= left < right < len(records) and
                records[right]['branch_position'] == records[left]['branch_position'] + 1)

    main = set(words(question, include_numbers=True)) - DECISION_QUERY_WORDS - THEME_PROMPT_WORDS
    seed = records[anchor]['text'][max(0, center_offset - 120):center_offset + 500]
    nearby = set(words(seed)) - main - GENERIC
    weights = {**dict.fromkeys(nearby, .2), **dict.fromkeys(main, 1.)}
    scores, cues, offsets, related = {}, {}, {}, set()
    previous = None
    for pos, row in enumerate(records):
        text = row['text']
        start = center_offset if pos == anchor else excerpt_range(text, weights, weights, size)[0]
        offsets[pos] = start
        markers = cues[pos] = []
        if pos == anchor:
            markers.append('anchor')
        if row['created'] is not None:
            if previous is not None and row['created'] < previous:
                markers.append('clock_conflict')
            previous = row['created']
        if pos and not adjacent(pos-1, pos):
            markers.append('branch_gap')
        if row['role'] == 'assistant':
            markers.append('assistant')
        if frame := passage_frame(text, start + size):
            markers.append(frame[0])
        if REVISION.search(text):
            markers.append('revision')
        if CONDITION.search(text):
            markers.append('condition')
        if REPLY.match(text):
            markers.append('reply')
        tokens = set(words(text[start:start+size], include_numbers=True))
        overlap = len(main & tokens) + .2 * min(5, len(nearby & tokens))
        if overlap:
            related.add(pos)
        score = min(5, overlap) + 1.5 / (1 + abs(anchor-pos))
        if row['role'] == 'user':
            score += 1 + 1.6 * ('revision' in markers) + .8 * ('condition' in markers)
        if frame:
            score -= 1
        scores[pos] = score if overlap or abs(anchor-pos) == 1 else .25 * score

    chosen = {anchor}

    def add(pos):
        if 0 <= pos < len(records) and len(chosen) < limit:
            chosen.add(pos)

    def link(pos):
        add(pos)
        if 'reply' in cues[pos] and adjacent(pos-1, pos):
            add(pos-1)
        if ('revision' in cues[pos] and records[pos]['role'] == 'user'
                and adjacent(pos, pos+1) and records[pos+1]['role'] == 'assistant'):
            add(pos+1)

    link(anchor)
    later = [p for p in scores if p > anchor and records[p]['role'] == 'user']
    earlier = [p for p in related if p < anchor and records[p]['role'] == 'user']
    if later:
        link(max(later, key=lambda p: (scores[p], p)))
    if earlier:
        link(max(earlier, key=lambda p: (scores[p], p)))
    if records[anchor]['role'] == 'assistant' and adjacent(anchor-1, anchor):
        add(anchor-1)
    # A short answer to a proposal may precede a much later change.
    if adjacent(anchor, anchor+1):
        add(anchor+1)
    for pos in sorted(scores, key=lambda p: (scores[p], p), reverse=True):
        if len(chosen) >= limit:
            break
        link(pos)

    messages = []
    for pos in sorted(chosen):
        row, start, markers = records[pos], offsets[pos], cues[pos]
        item = message_excerpt(db, row, start, size)
        if 'reply' in markers and (pos-1 not in chosen or not adjacent(pos-1, pos)):
            markers.append('missing_predecessor')
        # Never join non-contiguous passages into a single quotation. Include
        # short, independently addressable spans for openings and clipped rules.
        text, end = row['text'], item['end']
        extra = []
        if start:
            extra.append((0, min(start, 200)))
        if end < len(text):
            marker = CONDITION.search(text, max(start, end-100)) or REVISION.search(text, end)
            if marker:
                first = max(end, marker.start()-60)
                extra.append((first, min(len(text), first+min(400, size))))
        if extra:
            item['additional_spans'] = [
                dict(offset=a, end=b, text=safe_excerpt(text, a, b),
                     next_offset=b if b < len(text) else None) for a, b in extra]
        messages.append(dict(item, position=pos, cues=markers))

    return dict(messages=messages, omitted=len(records)-len(messages), next_offset=None,
                interpretation='Selected positions may skip turns. Page gaps without question or center_node. '
                'Read clipped messages with get_source_message. Cues are hints only. Check which conditions '
                'a later user correction changed, and which survive. Verify any missing proposal before '
                'inferring consent. An assistant report alone does not establish an outcome.')
