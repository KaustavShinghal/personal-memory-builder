"""Source-checked relationships for cross-chat evidence, as a read-only retrieval layer."""

import re

from memory_inspection import resolve_project
from screening import clean
from task_context import deadline, source, topic_words

SCHEMA = '''
CREATE TABLE IF NOT EXISTS evidence_links (
    id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    kind TEXT NOT NULL,
    note TEXT NOT NULL,
    left_chat TEXT NOT NULL,
    left_node TEXT NOT NULL,
    left_quote TEXT NOT NULL,
    right_chat TEXT NOT NULL,
    right_node TEXT NOT NULL,
    right_quote TEXT NOT NULL,
    FOREIGN KEY(left_chat,left_node) REFERENCES messages(chat_id,node) ON DELETE CASCADE,
    FOREIGN KEY(right_chat,right_node) REFERENCES messages(chat_id,node) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS evidence_links_project ON evidence_links(project);
'''
KINDS = ('requirement', 'revision', 'reported_check', 'open_at_source', 'related')
REQUIRE = re.compile(r"\b(?:must|require|only|approval|approve|before|should|do not|don't|need|want|ensure)\b", re.I)
CHANGE = re.compile(r'\b(?:instead|actually|replace|correction|no longer|we now|changed?|rather than|update)\b', re.I)
CHECK = re.compile(r'\b(?:verified|tested|passed|confirmed|observed|found|reported|reran|checked)\b', re.I)
OPEN = re.compile(r"\b(?:unverified|not yet|not verified|not run|pending|still needs?|only local|"
                  r"did not (?:test|run|verify)|couldn.t verify)\b", re.I)


def verified_pair(db, kind, left, right, cutoff=None):
    if kind not in KINDS or (left[0], left[1]) == (right[0], right[1]):
        return None
    refs = [source(db, a, b, cutoff, quote=q) for a, b, q in (left, right)]
    if not all(refs):
        return None
    a, b = refs
    if a['text'].casefold() == b['text'].casefold():
        return None
    later = a['timestamp'] and b['timestamp'] and a['timestamp'] >= b['timestamp']
    if kind == 'revision' and (a['role'] != 'user' or b['role'] != 'user' or not later or not CHANGE.search(a['text'])):
        return None
    if kind == 'requirement' and (a['role'] != 'user' or not REQUIRE.search(a['text'])):
        return None
    if kind == 'reported_check' and (a['role'] != 'assistant' or b['role'] != 'user' or not later or not CHECK.search(a['text'])):
        return None
    if kind == 'open_at_source' and (b['role'] != 'user' or not later or not OPEN.search(a['text'])):
        return None
    return refs


def get_evidence_links(db, topic, project='', as_of='', limit=6, source_scope='all'):
    """Follow a short evidence trail while preserving original speaker and time scope."""
    cutoff = deadline(as_of)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_links'").fetchone():
        return {'links': [], 'status': 'index_unavailable'}
    requested = topic_words(topic)
    if not requested:
        return {'links': [], 'status': 'no_matches'}
    rows = db.execute("""SELECT e.* FROM evidence_links e
        JOIN messages a ON a.chat_id=e.left_chat AND a.node=e.left_node
        JOIN messages b ON b.chat_id=e.right_chat AND b.node=e.right_node
        JOIN history_registry r ON r.chat_id=e.left_chat JOIN history_registry s ON s.chat_id=e.right_chat
        WHERE (? IS NULL OR (a.created<=? AND b.created<=?)) AND (? IN ('auto','all') OR (r.origin=? AND s.origin=?))
        ORDER BY e.id""",(cutoff,cutoff,cutoff,source_scope,source_scope,source_scope)).fetchall()
    if project:
        match, _ = resolve_project(db, project, as_of)
        if not match:
            return {'links': [], 'status': 'project_not_indexed',
                    'guidance': 'Use list_projects to select an exact label or ID with the same date limit.'}
    candidates = []
    for row in rows:
        if project and row['project'] != match['name']:
            continue
        left = (row['left_chat'], row['left_node'], row['left_quote'])
        right = (row['right_chat'], row['right_node'], row['right_quote'])
        if source_scope not in ('auto','all'):
            if any((item[0].split(':')[0] if ':' in item[0] else 'chatgpt') != source_scope for item in (left, right)):
                continue
        terms = topic_words(row['note'] + ' ' + left[2] + ' ' + right[2])
        overlap = len(terms & requested)
        if not overlap:
            continue
        project_bonus = len(topic_words(row['project']) & requested)
        candidates.append((overlap + project_bonus, row, left, right))
    links = []
    endpoints = set()
    used = set()
    while candidates and len(links) < limit:
        def priority(item):
            score, row, left, right = item
            connected = any((row['project'], *ref[:2]) in endpoints for ref in (left, right))
            return score + (0.35 if connected else 0), score
        best = max(candidates, key=priority)
        candidates.remove(best)
        score, row, left, right = best
        physical = (row['kind'], *sorted((left[:2], right[:2])))
        if physical in used or (score < 2 and len(requested) > 2):
            continue
        refs = verified_pair(db, row['kind'], left, right, cutoff)
        if refs is None:
            continue
        used.add(physical)
        endpoints.update((row['project'], *ref[:2]) for ref in (left, right))
        links.append({'relationship': row['kind'], 'project': row['project'], 'interpretation': clean(row['note']),
                      'status': 'source_checked_candidate', 'sources': refs})
    return {'links': links, 'status': 'ok' if links else 'no_matches',
            'guidance': 'Use these links as dated evidence. Check both originals and keep assistant-reported results attributed. '
                        'Use the original requirement or checklist for approval steps and conditions that a link may omit. '
                        'These links carry no authority to act or revise a user decision.'}
