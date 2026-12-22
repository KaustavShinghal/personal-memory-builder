"""Read-only views of eligible archive messages and the published memory layers."""

from collections import Counter, defaultdict
from datetime import date
from difflib import SequenceMatcher
from itertools import zip_longest
import json
import re

from memory import citation_details, digest
from screening import SECRET_PATTERNS, clean
from project_history import project_records, timeline_evidence
from task_context import (GENERIC, Task, WORDS, date_of, deadline, excerpt_range,
                          ledger_rows, ledger_sources, project_name, timestamp_of, use_profile, words)

# A few imported conversations store Unix milliseconds while most use seconds.
MESSAGE_TIME = '''(CASE WHEN m.created>0 AND m.created<4102444800 THEN m.created
    WHEN m.created>=1000000000000 AND m.created<4102444800000 THEN m.created/1000.0 END)'''
MESSAGE_FIELDS = f'm.chat_id, m.node, m.role, {MESSAGE_TIME} AS created, m.branch_position, m.text, c.title'
MESSAGE_DATES = f'(:start IS NULL OR {MESSAGE_TIME} >= :start) AND (:end IS NULL OR {MESSAGE_TIME} <= :end)'
ARCHIVE_SCOPE = 'Eligible active-branch conversation text, with original speaker attribution.'
THEME_PROMPT_WORDS = {'across', 'actual', 'archive', 'authored', 'chat', 'chats', 'different', 'distinct',
                      'evidence', 'example', 'examples', 'explicit', 'find', 'give', 'links', 'look', 'original',
                      'past', 'precedents', 'project', 'projects', 'scope', 'separate', 'source', 'sources',
                      'topic', 'user', 'words', 'step', 'new', 'related', 'set', 'asked', 'requested'}
THEME_RULE_WORDS = {'approval', 'approved', 'authority', 'authorized', 'budget', 'cap', 'caps', 'check',
                    'checkin', 'consent', 'cost', 'costs', 'gate', 'limit', 'limits', 'permission',
                    'pause', 'requirement', 'rule', 'spend', 'spending', 'threshold'}
THEME_CONDITION = re.compile(r'\b(?:before|unless|until|only|first|do not|don.t|without|must|require\w*|'
                             r'wait|once|if|after|limit\w*|caps?|approval|approved|permission|check.in)\b', re.I)
THEME_AMOUNT = re.compile(r'(?:(?:[$₹€£]|\b(?:USD|AUD|INR)\s*)\s*\d|'
                          r'\b\d[\d,.]*\s*(?:dollars|rupees|credits|calls|requests|messages|per cent|%))', re.I)
THEME_LIMIT = re.compile(r'\b(?:limit\w*|cap\w*|warn\w*|at most|up to|maximum|within|only|if)\b', re.I)
DECISION_TIMING = re.compile(
    r'\b(?:what changed|what did (?:i|we) (?:decide|change|agree)|'
    r'(?:latest|current|final|updated|revised)\s+(?:\w+\s+){0,3}'
    r'(?:decision|rule|plan|wording|policy|approval|deadline|schedule|requirement)s?)\b', re.I)
DIRECTION_PHRASES = ('actually', 'instead', 'rather than', 'no longer', 'from now on', 'going forward',
                     'change', 'changed', 'revise', 'rename', 'replace', 'switch', 'delay', 'postpone',
                     'we now', 'i now', 'i decided', 'we decided', 'i want', 'should have', 'should be',
                     'must', 'do not', 'i approve', 'i prefer')
DIRECTION = re.compile(r'\b(?:' + '|'.join(DIRECTION_PHRASES) + r')\b', re.I)
SENTENCE_END = re.compile(r'[.!?](?=\s|$)')
DECISION_QUERY_WORDS = {'as', 'asked', 'change', 'changed', 'compare', 'corrected', 'corrections',
                        'current', 'decide', 'decided', 'decision', 'decisions', 'final', 'first', 'latest',
                        'newer', 'old', 'planned', 'previous', 'relevant', 'revised', 'rule', 'rules',
                        'supersede', 'superseded', 'updated', 'version', 'wording'}
THEME_RULE_CUES = (
    (r'\b(?:permission|authori[sz]\w*|approval|approve|consent|pause|go.ahead|allowed)\b',
     ('without my approval', 'ask me', 'wait for', 'only if', 'do not', 'do not proceed', 'before you', 'then tell me')),
    (r'\b(?:spend\w*|costs?|budget\w*|charges?|paid|pay|credits?|cap)\b',
     ('spend limit', 'spending limit', 'warns me', 'only up to', 'within the budget', 'within that', 'do not spend',
      'free alternative', 'without my approval', 'no paid', 'over budget')),
    (r'\b(?:handoff|hand.over|readback|update|recap|briefing|report.back)\b',
     ('before you start', 'before we do anything', 'tell me what you understood', 'first response',
      'before proceeding', 'show me first', 'share your findings', 'then wait', 'report back', 'do not start')),
    (r'\b(?:small test|pilot|scale|scaling|validation|test first|sample before|proved)\b',
     ('if it works', 'if successful', 'before scaling', 'only after', 'before expanding', 'first batch',
      'test first', 'measure', 'pilot', 'before rolling')),
)


class Window:
    def __init__(self, since='', as_of=''):
        try:
            lower = date.fromisoformat(since).isoformat() + 'T00:00:00' if len(since) == 10 else since
            self.start = deadline(lower)
        except ValueError as error:
            raise ValueError('since must be an ISO date or timestamp.') from error
        self.end = deadline(as_of)
        if self.start is not None and self.end is not None and self.start > self.end:
            raise ValueError('since must be on or before as_of.')
        self.since = since or None
        self.as_of = as_of or None

    @property
    def parameters(self):
        return {'start': self.start, 'end': self.end}

    def includes(self, timestamp):
        if timestamp is None:
            return self.start is None and self.end is None
        return ((self.start is None or timestamp >= self.start) and
                (self.end is None or timestamp <= self.end))


def available(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def next_offset(offset, limit, count):
    return offset + limit if offset + limit < count else None


def safe_excerpt(text, start, end):
    """Keep offsets in the original message and redact even across a page boundary."""
    spans = []
    for pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            first = match.end(1) if pattern.groups else match.start()
            last = match.end()
            if first < end and last > start:
                spans.append((max(start, first), min(end, last)))
    parts, position = [], start
    for first, last in sorted(spans):
        if last <= position:
            continue
        if first >= position:
            parts.extend((text[position:first], '[REDACTED]'))
        position = last
    return ''.join((*parts, text[position:end]))


def message_row(db, chat_id, node, window, include_alternate=False):
    return db.execute(f'''SELECT {MESSAGE_FIELDS} FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE c.private=0 AND m.chat_id=:chat AND m.node=:node
        AND (m.branch_position IS NOT NULL OR :alternate) AND {MESSAGE_DATES}''',
        dict(window.parameters, chat=chat_id, node=node,
             alternate=include_alternate or chat_id.startswith('codex:'))).fetchone()


_FRAME = re.compile(
    r'(?i)\b(?P<scenario>(?:assume|imagine|suppose|pretend)(?:\s+for\s+(?:now|a moment))?'
    r'\s+(?:that\s+)?(?:i|we|you)\b|role[ -]?play\b|hypothetical scenario\b)'
    r'|\b(?P<paste>(?:(?:video|podcast|youtube|interview|meeting)\s+)?transcript\s*[:：]'
    r'|(?:here is|here.s|below is)\s+(?:a|the)\s+(?:video\s+)?transcript\b)'
    r'|(?P<timecode>(?m:^\s*(?:\[|\()?\d{1,2}:\d{2}:\d{2}(?:\]|\))?\s+))')


def passage_frame(text, position):
    """Conservative hints about preceding context. A user message can quote another speaker."""
    last=None
    for found in _FRAME.finditer(text,0,min(len(text),position+1)):
        if found.lastgroup=='timecode' and last and last[0]=='pasted_transcript':
            continue
        kind='hypothetical' if found.lastgroup=='scenario' else 'pasted_transcript'
        last=(kind,found.start())
    return last


def message_excerpt(db, row, offset=0, characters=800):
    total = len(row['text'])
    end = min(total, offset + characters)
    chat_id, node = row['chat_id'], row['node']
    title = clean(row['title'])
    if chat_id.startswith('codex:'):
        title = ' '.join(title.split())[:170]
    return {'id': f'{chat_id}/{node}/{offset}', 'chat_id': chat_id, 'node': node, 'role': row['role'],
            'title': title, **citation_details(db, chat_id, node), 'created': row['created'],
            'date': date_of(row['created']), 'timestamp': timestamp_of(row['created']),
            'branch_position': row['branch_position'],
            'branch': 'transcript' if chat_id.startswith('codex:') else
                      'alternate' if row['branch_position'] is None else 'active',
            'offset': offset, 'end': end, 'characters': total, 'next_offset': end if end < total else None,
            'text': safe_excerpt(row['text'], offset, end)}


def get_source_message(db, chat_id, node, offset=0, characters=8000, as_of='', include_alternate=False):
    row = message_row(db, chat_id, node, Window(as_of=as_of), include_alternate)
    return message_excerpt(db, row, offset, characters) if row is not None else None


def similar_quote_offset(quote, body):
    wanted = WORDS.findall(quote.casefold())
    tokens = list(WORDS.finditer(body))
    match = SequenceMatcher(None, wanted, [token[0].casefold() for token in tokens],
                            autojunk=False).find_longest_match()
    return tokens[match.b].start() if match.size >= 3 else None


def verify_sources(db, references, as_of='', include_alternate=False):
    window = Window(as_of=as_of)
    results = []
    for reference in references:
        chat_id, node = reference['chat_id'], reference['node']
        row = message_row(db, chat_id, node, window, include_alternate)
        result = {'chat_id': chat_id, 'node': node, 'status': 'source_unavailable'}
        if row is not None:
            quote = reference.get('quote')
            result['status'] = 'source_found' if quote is None else 'quote_not_verified'
            offset = 0
            if quote is not None:
                position = row['text'].find(quote)
                while position >= 0:
                    if safe_excerpt(row['text'], position, position + len(quote)) == quote:
                        result['status'] = 'quote_verified'
                        offset = max(0, position - 100)
                        break
                    position = row['text'].find(quote, position + 1)
                if result['status'] == 'quote_not_verified':
                    similar = similar_quote_offset(quote, row['text'])
                    if similar is not None:
                        offset = max(0, similar - 100)
                        result['excerpt_kind'] = 'nearby_wording'
            size = min(1200, max(650, len(quote or '') + 200))
            if result['status']=='quote_verified' and row['role']=='user':
                frame=passage_frame(row['text'],position)
                if frame:
                    kind,start=frame
                    result['context_warning']=kind+' — wording alone does not establish an owner fact.'
                    if position+len(quote)-start<=size:
                        offset=min(offset,start)
                    else:
                        result['framing_offset']=start
            result['source'] = message_excerpt(db, row, offset, size)
        results.append(result)
    return {'checks': results, 'as_of': window.as_of,
            'interpretation': 'Verifies source identity and exact text. Check whether the source supports the claim.'}


def archive_overview(db, since='', as_of='', bucket='year', limit=24, offset=0):
    window = Window(since, as_of)
    where = f'c.private=0 AND m.branch_position IS NOT NULL AND {MESSAGE_DATES}'
    totals = db.execute(f'''SELECT count(DISTINCT m.chat_id) AS conversations, count(*) AS messages,
        count(*) FILTER (WHERE m.role='user') AS user_messages,
        count(*) FILTER (WHERE m.role='assistant') AS assistant_messages,
        count(*) FILTER (WHERE {MESSAGE_TIME} IS NULL) AS undated_messages,
        min({MESSAGE_TIME}) AS first_seen, max({MESSAGE_TIME}) AS last_seen
        FROM messages m JOIN chats c ON c.id=m.chat_id WHERE {where}''', window.parameters).fetchone()
    archive_through = db.execute(f'''SELECT max({MESSAGE_TIME}) FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE {where} AND m.role='user' ''', window.parameters).fetchone()[0]
    eligible_chats = totals['conversations']
    pattern = '%Y-%m' if bucket == 'month' else '%Y'
    periods = [dict(row) for row in db.execute(f'''SELECT strftime(:pattern,{MESSAGE_TIME},'unixepoch','+00:00') AS period,
        count(DISTINCT m.chat_id) AS conversations, count(*) AS messages,
        count(*) FILTER (WHERE m.role='user') AS user_messages
        FROM messages m JOIN chats c ON c.id=m.chat_id WHERE {where} AND {MESSAGE_TIME} IS NOT NULL
        GROUP BY period ORDER BY period DESC''', dict(window.parameters, pattern=pattern))]
    kinds = Counter(row['kind'] for row in ledger_rows(db, window.end) if window.includes(row['observed_at']))
    by_origin = {row['origin']: {'conversations': row['conversations'], 'messages': row['messages'],
                                'through': date_of(row['last_seen'])}
                 for row in db.execute(f'''SELECT CASE WHEN c.id LIKE 'codex:%' THEN 'codex'
                     WHEN c.id LIKE 'claude:%' THEN 'claude' WHEN c.id LIKE 'langflow:%' THEN 'langflow'
                     WHEN c.id LIKE 'gemini:%' THEN 'gemini' ELSE 'chatgpt' END AS origin,
                     count(DISTINCT c.id) AS conversations,count(*) AS messages,max({MESSAGE_TIME}) AS last_seen
                     FROM messages m JOIN chats c ON c.id=m.chat_id WHERE {where} GROUP BY origin''', window.parameters)}
    additions={}
    if available(db,'history_registry'):
        additions['collections']=[dict(r) for r in db.execute(f'''SELECT h.origin,h.source AS collection,
            count(distinct c.id) AS conversations,count(*) AS messages,
            date(max({MESSAGE_TIME}),'unixepoch','+00:00') AS through
            FROM messages m JOIN chats c ON m.chat_id=c.id JOIN history_registry h ON h.chat_id=c.id
            WHERE {where} GROUP BY h.origin,h.source ORDER BY h.origin,h.source''',window.parameters)]
        additions['coverage_note']='Only screened active text is present. Undated and alternate records are omitted.'
    return {'scope': ARCHIVE_SCOPE, 'archive_through': date_of(archive_through), **additions,
            'searchable_by_origin': by_origin,
            'eligible_chat_records_in_archive': eligible_chats,
            'since': window.since, 'as_of': window.as_of,
            'totals': {**{key: totals[key] for key in totals.keys() if not key.endswith('_seen')},
                       'first_date': date_of(totals['first_seen']), 'last_date': date_of(totals['last_seen'])},
            'ledger_records_by_kind': dict(sorted(kinds.items())),
            'project_catalog_available': available(db, 'context_project_catalog'),
             'working_profile_available': bool(db.execute("SELECT 1 FROM context_profiles WHERE name='working-profile'").fetchone()), 'bucket': bucket,
            'periods': periods[offset:offset + limit], 'next_offset': next_offset(offset, limit, len(periods)),
            'interpretation': 'Conversation totals count chats with matching text. A chat can occur in multiple periods. '
                              'Counts measure recorded activity.'}


def title_score(query, title):
    request, target = words(query, include_numbers=True), words(title, include_numbers=True)
    if query.casefold() == title.casefold() or (request and request == target):
        return 100
    if not request:
        return 0
    phrase = ' '.join(request)
    overlap = len(set(request) & set(target))
    if f' {phrase} ' in f" {' '.join(target)} ":
        return 30 + overlap
    return 10 * overlap / len(set(request)) if overlap >= min(2, len(set(request))) else 0


def project_catalog(db, window):
    if not available(db, 'context_project_catalog'):
        return []
    rows = db.execute('''SELECT p.id, p.name, count(*) AS records, count(DISTINCT l.chat_id) AS conversations,
        min(l.observed_at) AS first_seen, max(l.observed_at) AS last_seen
        FROM context_project_catalog p JOIN context_project_members j ON j.project=p.id
        JOIN ledger l ON l.id=j.ledger_id JOIN chats c ON c.id=l.chat_id
        WHERE c.private=0 AND l.status<>'dismissed'
        AND (:start IS NULL OR l.observed_at >= :start) AND (:end IS NULL OR l.observed_at <= :end)
        GROUP BY p.id''', window.parameters)
    return [dict(row) for row in rows]


def project_summary(row):
    return {'project_id': row['id'], 'name': clean(row['name']), 'ledger_records': row['records'],
            'conversations_with_records': row['conversations'], 'first_date': date_of(row['first_seen']),
            'last_date': date_of(row['last_seen'])}


def list_projects(db, query='', since='', as_of='', sort='activity', limit=12, offset=0):
    window = Window(since, as_of)
    ranked = []
    for row in project_catalog(db, window):
        score = 100 if query == row['id'] else title_score(query, row['name']) if query else 0
        if not query or score:
            ranked.append((score, row))
    if sort == 'name':
        ranked.sort(key=lambda pair: (-pair[0], pair[1]['name'].casefold(), pair[1]['id']))
    elif sort == 'recent':
        ranked.sort(key=lambda pair: (-pair[0], -(pair[1]['last_seen'] or 0), pair[1]['id']))
    else:
        ranked.sort(key=lambda pair: (-pair[0], -pair[1]['records'], pair[1]['name'].casefold(), pair[1]['id']))
    return {'projects': [project_summary(row) for _, row in ranked[offset:offset + limit]],
            'matches': len(ranked), 'next_offset': next_offset(offset, limit, len(ranked)),
            'since': window.since, 'as_of': window.as_of,
            'scope': 'Published projects and topics with eligible ledger links. Browse original titles with find_conversations.'}


def resolve_project(db, name, cutoff):
    rows = project_catalog(db, Window(as_of=cutoff))
    exact = [row for row in rows if name == row['id'] or name.strip().casefold() == row['name'].casefold()]
    if len(exact) == 1:
        return exact[0], []
    # A fully screened conversation can contain no derived claims. Accept a
    # supplied exact name or stable ID without adding new labels to discovery.
    if not exact and available(db, 'history_registry'):
        window = Window(as_of=cutoff)
        is_id = bool(re.fullmatch('[0-9a-f]{24}', name))
        candidates = db.execute(f"""SELECT h.project AS name, min({MESSAGE_TIME}) AS first_seen,
            max({MESSAGE_TIME}) AS last_seen FROM history_registry h JOIN chats c ON c.id=h.chat_id
            JOIN messages m ON m.chat_id=h.chat_id WHERE c.private=0 AND m.branch_position IS NOT NULL
            AND (:is_id OR h.project=:name COLLATE NOCASE) AND {MESSAGE_DATES} GROUP BY h.project""",
            dict(window.parameters, name=name.strip(), is_id=is_id))
        original = [dict(r, id=digest(r['name'])[:24], records=0, conversations=0) for r in candidates
                    if r['name'].casefold() == name.strip().casefold() or digest(r['name'])[:24] == name]
        if len(original) == 1:
            return original[0], []
    matches = sorted(((title_score(name, row['name']), row) for row in rows),
                     key=lambda pair: (-pair[0], -pair[1]['records'], pair[1]['name']))
    suggested = exact or [row for score, row in matches[:5] if score]
    # A partial label is a suggestion, never permission to search a different project.
    return None, [project_summary(row) for row in suggested[:5]]


def find_conversations(db, title='', since='', as_of='', limit=10, offset=0):
    window = Window(since, as_of)
    rows = db.execute(f'''SELECT c.id, c.title, count(*) AS messages, min({MESSAGE_TIME}) AS first_seen,
        max({MESSAGE_TIME}) AS last_seen FROM chats c JOIN messages m ON m.chat_id=c.id
        WHERE c.private=0 AND m.branch_position IS NOT NULL AND {MESSAGE_DATES} GROUP BY c.id''',
        window.parameters)
    ranked = []
    for row in rows:
        score = title_score(title, row['title']) if title else 0
        if not title or score:
            ranked.append((score, row))
    ranked.sort(key=lambda pair: (-pair[0], -(pair[1]['last_seen'] or 0), pair[1]['id']))
    return {'conversations': [{'chat_id': row['id'], 'title': clean(row['title']), **citation_details(db, row['id']),
                               'messages': row['messages'], 'first_date': date_of(row['first_seen']),
                               'last_date': date_of(row['last_seen'])}
                              for _, row in ranked[offset:offset + limit]],
            'matches': len(ranked), 'next_offset': next_offset(offset, limit, len(ranked)),
            'since': window.since, 'as_of': window.as_of}


def read_conversation(db, chat_id, center_node='', offset=0, limit=6, characters_per_message=950,
                      as_of='', center_offset=0, question='', since=''):
    window = Window(since, as_of)
    if (center_offset or question) and not center_node:
        raise ValueError('Provide center_node when using question or center_offset.')
    expressions = dict(window.parameters, chat=chat_id)
    chat = db.execute('SELECT title FROM chats WHERE private=0 AND id=?', (chat_id,)).fetchone()
    if chat is None:
        return None
    codex = chat_id.startswith('codex:') and available(db, 'codex_message_metadata')
    metadata = 'JOIN codex_message_metadata x ON x.chat_id=m.chat_id AND x.node=m.node' if codex else ''
    included = '1=1' if codex else 'm.branch_position IS NOT NULL'
    ordering = 'x.ordinal' if codex else 'm.branch_position'
    branch = f'''FROM messages m JOIN chats c ON c.id=m.chat_id {metadata} WHERE c.private=0 AND m.chat_id=:chat
        AND {included} AND {MESSAGE_DATES}'''
    if center_node:
        anchor = message_row(db, chat_id, center_node, window)
        if anchor is None:
            return None
        if center_offset and center_offset >= len(anchor['text']):
            raise ValueError('center_offset is outside this message.')
        center = anchor['branch_position']
        if codex:
            locator = db.execute('SELECT ordinal FROM codex_message_metadata WHERE chat_id=? AND node=?',
                                 (chat_id, center_node)).fetchone()
            if not locator:
                return None
            center = locator['ordinal']
        index = db.execute(f'SELECT count(*) {branch} AND {ordering}<:center',
                           dict(expressions, center=center)).fetchone()[0]
        offset = max(0, index - limit // 2)
    total = db.execute(f'SELECT count(*) {branch}', expressions).fetchone()[0]
    if not total:
        return None
    if question:
        from decision_reader import focused
        records = db.execute(f'SELECT {MESSAGE_FIELDS} {branch} ORDER BY {ordering},m.node', expressions).fetchall()
        return {'chat_id': chat_id, 'title': clean(chat['title']), **citation_details(db, chat_id),
                'since': window.since, 'as_of': window.as_of, 'total_messages': total,
                'center_node': center_node, 'center_position': index,
                **focused(db, records, question, index, center_offset, limit, characters_per_message)}
    rows = db.execute(f'''SELECT {MESSAGE_FIELDS} {branch} ORDER BY {ordering},m.node
        LIMIT :limit OFFSET :offset''', dict(expressions, limit=limit, offset=offset))
    return {'chat_id': chat_id, 'title': clean(chat['title']), **citation_details(db, chat_id),
            'since': window.since, 'as_of': window.as_of, 'total_messages': total, 'offset': offset,
            'next_offset': next_offset(offset, limit, total),
            'messages': [message_excerpt(db, row, center_offset if row['node'] == center_node else 0,
                                         characters_per_message) for row in rows]}


def search_terms(query):
    return list(dict.fromkeys(words(query, include_numbers=True)))[:16]


def term_forms(term):
    # Common plural forms should not turn a focused search into a miss.
    if len(term) <= 2 or term.isdecimal():
        return (term,)
    if term.endswith('s'):
        return term, term[:-1]
    return term, term + 's'


def term_matches(terms, *texts):
    tokens = {token for text in texts for token in words(text, include_numbers=True)}
    return [term for term in terms if any(form in tokens for form in term_forms(term))]


def history_filters(window, role, chat_id, project_name, origin):
    parameters = dict(window.parameters, chat=chat_id, role=role, project=project_name, origin=origin)
    membership = '''AND EXISTS (SELECT 1 FROM history_registry h
        WHERE h.chat_id=c.id AND h.project=:project)''' if project_name else ''
    origin_filter = """(:origin='' OR EXISTS (
        SELECT 1 FROM history_registry sr WHERE sr.chat_id=c.id AND sr.origin=:origin))"""
    eligible = f'''c.private=0 AND m.branch_position IS NOT NULL AND {MESSAGE_DATES}
        AND (:chat='' OR m.chat_id=:chat) AND (:role='' OR m.role=:role) AND {origin_filter} {membership}'''
    return parameters, membership, eligible, origin_filter


def history_phrase_hits(db, queries, window, *, role='', chat_id='', project_name='', origin='', limit=6, characters=1100,
                        include_alternate=False):
    if not queries or (project_name and not available(db, 'history_registry')):
        return [[] for _ in queries]
    parameters, _, eligible, _ = history_filters(window, role, chat_id, project_name, origin)
    if include_alternate:
        eligible=eligible.replace('m.branch_position IS NOT NULL',
                                  "(m.branch_position IS NOT NULL OR m.chat_id LIKE 'claude:%' OR m.chat_id NOT LIKE '%:%')")
    expressions = []
    for query in queries:
        phrase=' '.join(query.split())
        pattern=re.escape(phrase).replace(r'\ ',r'\s+')
        if re.fullmatch('[A-Z]{2,6}',phrase):
            pattern=r'(?<!\w)'+pattern+r'(?!\w)'
        expressions.append(re.compile(pattern,re.I))
    results = [[] for _ in queries]
    counts = [Counter() for _ in queries]
    pending = set(range(len(queries)))
    rows = db.execute(f'''SELECT {MESSAGE_FIELDS} FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE {eligible} ORDER BY coalesce({MESSAGE_TIME},0) DESC,m.chat_id,m.node''', parameters)
    for row in rows:
        found_results = []
        for index in pending:
            if not chat_id and counts[index][row['chat_id']] >= 3:
                continue
            found = expressions[index].search(row['text'])
            if found:
                start = max(0, found.start() - min(180, max(0, (characters - len(found[0])) // 2)))
                results[index].append(message_excerpt(db, row, start, characters))
                counts[index][row['chat_id']] += 1
                if len(results[index]) == limit:
                    found_results.append(index)
        pending.difference_update(found_results)
        if not pending:
            break
    return results


def history_hits(db, query, window, *, role='', chat_id='', project_name='', origin='', match='terms',
                 limit=6, characters=1100):
    if match == 'phrase':
        return history_phrase_hits(db, [query], window, role=role, chat_id=chat_id,
                                   project_name=project_name, origin=origin, limit=limit, characters=characters)[0]
    terms = search_terms(query) or list(dict.fromkeys(WORDS.findall(query.casefold())))[:16]
    if not terms or (project_name and not available(db, 'history_registry')):
        return []
    parameters, membership, eligible, origin_filter = history_filters(window, role, chat_id, project_name, origin)
    fts_terms = list(dict.fromkeys(word for term in terms for word in term_forms(term)))
    fts = ' OR '.join(f'"{term}"' for term in fts_terms)
    rows = db.execute(f'''WITH hits AS MATERIALIZED (
            SELECT p.chat_id,p.sources,bm25(passage_search,1,2.4) AS passage_rank
            FROM passage_search JOIN passages p ON p.id=passage_search.rowid JOIN chats c ON c.id=p.chat_id
            WHERE passage_search MATCH :fts AND c.private=0 AND (:chat='' OR p.chat_id=:chat) AND {origin_filter} {membership}
            AND EXISTS (SELECT 1 FROM json_each(p.sources) s JOIN messages m
                ON m.chat_id=p.chat_id AND m.node=json_extract(s.value,'$[0]')
                WHERE m.branch_position IS NOT NULL AND {MESSAGE_DATES} AND (:role='' OR m.role=:role))
            ORDER BY passage_rank,p.id LIMIT :probes
        ) SELECT {MESSAGE_FIELDS},h.passage_rank,json_extract(s.value,'$[1]') AS span_start,
            json_extract(s.value,'$[2]') AS span_end
            FROM hits h JOIN chats c ON c.id=h.chat_id JOIN json_each(h.sources) s
            JOIN messages m ON m.chat_id=h.chat_id AND m.node=json_extract(s.value,'$[0]')
            WHERE {eligible}''', dict(parameters, fts=fts, probes=max(220, limit * 26)))
    best = {}
    for row in rows:
        text = row['text']
        start, end = row['span_start'], row['span_end']
        span = text[start:end]
        matches = term_matches(terms, span)
        if not matches:
            continue
        relative, _ = excerpt_range(span, matches, {}, max_chars=characters)
        start += relative
        chat, node = row['chat_id'], row['node']
        score = (len(matches), -row['passage_rank'], row['created'] or 0)
        if (chat, node) not in best or score > best[chat, node][0]:
            best[chat, node] = (score, row, start)
    results, counts = [], Counter()
    for _, row, start in sorted(best.values(), key=lambda hit: (
            -hit[0][0], -hit[0][1], -hit[0][2], hit[1]['chat_id'], hit[1]['node'])):
        chat = row['chat_id']
        if not chat_id and counts[chat] >= 3:
            continue
        counts[chat] += 1
        results.append(message_excerpt(db, row, start, characters))
        if len(results) == limit:
            break
    return results


def recent_user_directions(db, topic, window, project, *, origin='', limit=3):
    """Surface recent topic-specific wording for comparison without recording a supersession."""
    if not available(db, 'context_user_search'):
        return []
    names = set(words(project['name']))
    terms = [term for term in search_terms(topic) if term not in names | DECISION_QUERY_WORDS]
    if not terms:
        return []
    cue_query = ' OR '.join(f'"{phrase}"' for phrase in DIRECTION_PHRASES)
    term_query = ' OR '.join(f'"{term}"' for term in terms)
    params, _, eligible, _ = history_filters(window, 'user', '', project['name'], origin)
    rows = db.execute(f'''SELECT {MESSAGE_FIELDS} FROM context_user_search f
        JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
        WHERE context_user_search MATCH :match AND {eligible} AND {MESSAGE_TIME} IS NOT NULL
        ORDER BY {MESSAGE_TIME} DESC,m.chat_id,m.node LIMIT 180''',
        dict(params, match=f'text : ({cue_query}) AND text : ({term_query})'))
    candidates = []
    for row in rows:
        text = row['text']
        # Wrapped answers also contain the assistant's question, which is not the user's wording.
        if text.lstrip().startswith('<send_user_message_question_reply>'):
            continue
        spans = []
        for paragraph in re.finditer(r'[^\r\n]+', text):
            passage = paragraph[0]
            for cue in DIRECTION.finditer(passage):
                boundary = SENTENCE_END.search(passage, cue.end())
                if boundary and boundary[0] == '?':
                    continue
                start = max(0, cue.start() - 185)
                end = min(len(passage), max(cue.end() + 240, boundary.end() if boundary else 0), start + 520)
                matches = term_matches(terms, passage[start:end])
                if len(matches) >= min(2, len(terms)):
                    spans.append((len(matches), paragraph.start() + start, paragraph.start() + end))
        if spans:
            coverage, start, end = max(spans, key=lambda span: (span[0], -span[1]))
            candidates.append((coverage, row, start, end))
    if not candidates:
        return []
    threshold = max(min(2, len(terms)), (max(item[0] for item in candidates) + 1) // 2)
    result, seen = [], set()
    for coverage, row, start, end in candidates:
        if coverage < threshold:
            continue
        ref = message_excerpt(db, row, start, end - start)
        text = ' '.join(ref['text'].casefold().split())
        if text not in seen:
            result.append(ref)
            seen.add(text)
        if len(result) == limit:
            break
    return result


def collapse_branch_hits(rows):
    """Collapse verified-looking ChatGPT branch copies only within already eligible hits."""
    branch=re.compile(r'^(?:Branch\s*·\s*)+',re.I)
    groups=defaultdict(list)
    for hit in rows:
        ref=hit['sources'][0]
        if ':' in ref['chat_id'] or not ref.get('created') or not ref.get('node'):
            continue
        key=(branch.sub('',ref['title']).casefold(),ref['node'],ref['created'],ref['role'],
             ref['offset'],ref['characters'],ref['text'])
        groups[key].append(hit)
    skip=set()
    for copies in groups.values():
        if len(copies)<2 or not any(branch.match(c['title']) for c in copies):
            continue
        if sum(not branch.match(c['title']) for c in copies)>1:
            continue
        if len({c['chat_id'] for c in copies})!=len(copies):
            continue
        copies[0]['branch_copies']=[
            {k:c['sources'][0][k] for k in ('chat_id','node','offset','title','url')}
            for c in copies[1:]]
        skip.update(id(c) for c in copies[1:])
    return [r for r in rows if id(r) not in skip]


def search_history(db, query, limit=6, since='', as_of='', role='', chat_id='', project='', match='terms',
                   alternatives=(), origin='', include_alternate=False, diagnostics=False):
    if include_alternate and match!='phrase':
        raise ValueError('Use match=phrase to include alternate branches.')
    window = Window(since, as_of)
    target, suggestions = resolve_project(db, project, as_of) if project else (None, [])
    if project and target is None:
        if diagnostics:
            return {'results': [], 'diagnostics': dict(
                status='project_not_resolved', match_requested=match, match_used=None, fallback_reason=None,
                since=window.since, as_of=window.as_of,
                follow_up='Use list_projects to confirm an exact name or ID within the same date range.')}
        raise ValueError(project_error(suggestions))
    queries = list(dict.fromkeys((query, *alternatives)))
    filters = dict(role=role, chat_id=chat_id, project_name=target['name'] if target else '', origin=origin)
    fallback = None
    if match == 'phrase':
        batches = history_phrase_hits(db, queries, window, **filters, limit=limit, include_alternate=include_alternate)
    elif match == 'hybrid':
        from memory_hybrid import history
        queries, batches, fallback = history(db, queries, window, filters, limit)
    else:
        batches = [history_hits(db, probe, window, **filters, limit=limit) for probe in queries]
    mode = 'terms' if fallback else match
    results, seen = [], set()
    for rank in zip_longest(*batches):
        for probe, ref in zip(queries, rank, strict=True):
            if ref is None:
                continue
            key = (ref['chat_id'], ref['node']) if match == 'hybrid' else ref['id']
            if key in seen:
                continue
            seen.add(key)
            updated = ref['created']
            if window.end is None:
                updated = db.execute('SELECT updated FROM chats WHERE id=?', (ref['chat_id'],)).fetchone()[0]
            end = ref['next_offset'] if ref['next_offset'] is not None else ref['characters']
            result = {'chat_id': ref['chat_id'], 'title': ref['title'], 'updated': updated,
                      'passage': ref['text'], 'source_spans': [[ref['node'], ref['offset'], end]],
                      'url': ref['url'], 'sources': [ref]}
            if 'citation' in ref:
                result['citation'] = ref['citation']
            result['match_used'] = mode
            if len(queries) > 1:
                result['matched_query'] = clean(probe)
            results.append(result)
            if len(results) == limit:
                break
        if len(results) == limit:
            break
    results = collapse_branch_hits(results)
    if not diagnostics:
        return results
    if results:
        status = 'matches_found'
    else:
        params, _, eligible, _ = history_filters(window, **filters)
        available_row = db.execute('SELECT 1 FROM messages m JOIN chats c ON c.id=m.chat_id WHERE '
                                   + eligible + ' LIMIT 1', params).fetchone()
        status = 'no_matching_text' if available_row else 'empty_scope'
    details = dict(status=status, match_requested=match, match_used=mode,
                   fallback_reason=fallback, since=window.since, as_of=window.as_of)
    if len(queries) > 1:
        details['probes'] = [dict(query=clean(probe), candidates=len(batch))
                             for probe, batch in zip(queries, batches, strict=True)]
        details['follow_up'] = ('Check each side against an original. For gaps, search just that side '
                                'with distinctive terms and the same filters.')
    return {'results': results, 'diagnostics': details}


def bounded_refs(db, refs, cutoff, limit=2, characters=560):
    window = Window(as_of=cutoff)
    outputs = []
    seen = set()
    for ref in refs:
        key = (ref['chat_id'], ref['node'])
        if key in seen:
            continue
        row = message_row(db, *key, window)
        if row is not None:
            seen.add(key)
            excerpt = message_excerpt(db, row, ref['offset'], min(characters, len(ref['text'])))
            outputs.append(excerpt)
        if len(outputs) == limit:
            break
    return outputs


def working_profile(db, topic='', as_of='', limit=8, offset=0):
    cutoff = Window(as_of=as_of).end
    records = {row['id']: row for row in ledger_rows(db, cutoff)}
    terms = search_terms(topic)
    ranked = use_profile(db, records, Task(topic or 'What working preferences recur?', as_of=as_of),
                         {}, terms, include_all=True)
    cards = []
    for _, card, refs in ranked:
        hits = term_matches(terms, card['scope'], card['statement'], *(ref['text'] for ref in refs))
        if not topic or hits:
            cards.append((len(hits), card, refs))
    cards.sort(key=lambda item: -item[0])
    output = [{**card, 'sources': bounded_refs(db, refs, as_of)} for _, card, refs in cards[offset:offset + limit]]
    return {'cards': output, 'matches': len(cards), 'next_offset': next_offset(offset, limit, len(cards)),
            'as_of': as_of or None, 'interpretation': 'Inferred patterns with independent user evidence. Apply within scope.'}


def ranked_claims(db, query, window, project_id='', kinds=(), status=''):
    terms = search_terms(query)
    members = project_records(db, project_id, window.end) if project_id else None
    results = []
    for row in ledger_rows(db, window.end):
        if not window.includes(row['observed_at']) or (members is not None and row['id'] not in members):
            continue
        if (kinds and row['kind'] not in kinds) or (status and row['status'] != status):
            continue
        headline = term_matches(terms, row['scope'], row['statement'])
        evidence = ' '.join(ref['quote'] for ref in json.loads(row['evidence'])) if query else ''
        hits = term_matches(terms, row['scope'], row['statement'], evidence)
        if query and not hits:
            continue
        score = (len(hits), len(headline), row['status'] == 'confirmed', row['observed_at'] or 0)
        results.append((score, row))
    return sorted(results, key=lambda item: (-item[0][0], -item[0][1], -item[0][2], -item[0][3], item[1]['id']))


def supported_claims(db, ranked, window):
    for _, row in ranked:
        refs = bounded_refs(db, ledger_sources(db, row, window.end), window.as_of)
        if refs:
            yield row, refs


def claim_payload(row, refs, supersedes=None):
    return {'id': row['id'], 'kind': row['kind'], 'scope': clean(row['scope']),
            'statement': clean(row['statement']), 'status': row['status'], 'observed_at': row['observed_at'],
            'timestamp': timestamp_of(row['observed_at']), 'supersedes': supersedes,
            'evidence': [{**ref, 'quote': ref['text']} for ref in refs]}


def linked_predecessor(db, row, window):
    key = row['supersedes']
    if key is None:
        return None
    previous = db.execute('''SELECT l.* FROM ledger l JOIN chats c ON c.id=l.chat_id
        WHERE l.id=? AND c.private=0 AND l.status<>'dismissed' ''', (key,)).fetchone()
    if previous is None or not window.includes(previous['observed_at']):
        return None
    refs = bounded_refs(db, ledger_sources(db, previous, window.end), window.as_of)
    return (previous, refs) if refs else None


def project_error(suggestions):
    message = 'Use an eligible project name or ID from list_projects.'
    if suggestions:
        message += ' Matching entries: ' + ', '.join(item['name'] for item in suggestions)
    return message


def search_working_memory(db, query, limit=8, project='', kind='', status='', since='', as_of=''):
    window = Window(since, as_of)
    target, suggestions = resolve_project(db, project, as_of) if project else (None, [])
    if project and target is None:
        raise ValueError(project_error(suggestions))
    ranked = ranked_claims(db, query, window, target['id'] if target else '', (kind,) if kind else (), status)
    results = []
    for row, refs in supported_claims(db, ranked, window):
        previous = linked_predecessor(db, row, window)
        results.append(claim_payload(row, refs, previous[0]['id'] if previous else None))
        if len(results) == limit:
            break
    return results


def timeline_page(db, target, window, topic, kind, limit, offset, source_limit=3, characters=540):
    terms = search_terms(topic)
    events = []
    represented = set()
    # The automatic brief keeps its established ranking. This view browses all eligible
    # synthesized events and can continue into attributed ledger observations.
    for event, refs in timeline_evidence(db, target, window.end, limit=None, include_ledger=False):
        if not window.includes(deadline(event['observed_at'])) or (kind and kind != event['kind']):
            continue
        hits = term_matches(terms, event['statement'], *(ref['text'] for ref in refs))
        if not topic or hits:
            events.append((len(hits), event, refs))
            represented.update((ref['chat_id'], ref['node']) for ref in refs[:2])
    events.sort(key=lambda item: (-item[0], -(deadline(item[1]['observed_at']) or 0), item[1]['statement']))
    # A named milestone and an extracted ledger record have different meanings. Add
    # ledger coverage when the date or topic leaves too few synthesized events.
    if len(events) <= offset + limit:
        ranked = ranked_claims(db, topic, window, target['id'])
        for row, refs in supported_claims(db, ranked, window):
            if kind and row['kind'] != kind:
                continue
            if all((ref['chat_id'], ref['node']) in represented for ref in refs):
                continue
            hits = term_matches(terms, row['statement'], *(ref['text'] for ref in refs))
            if topic and not hits:
                continue
            item = {'project': clean(target['name']), 'kind': row['kind'], 'statement': clean(row['statement']),
                    'date': date_of(row['observed_at']), 'observed_at': timestamp_of(row['observed_at']),
                    'status': row['status'], 'previous': False}
            events.append((len(hits), item, refs))
            represented.update((ref['chat_id'], ref['node']) for ref in refs)
            if len(events) > offset + limit:
                break
    output, sources = [], {}
    for _, event, refs in events[offset:offset + limit]:
        selected = bounded_refs(db, refs, window.as_of, limit=source_limit, characters=characters)
        if selected:
            sources.update({ref['id']: ref for ref in selected})
            output.append({**event, 'project': clean(event['project']), 'evidence': [ref['id'] for ref in selected]})
    return {'events': sorted(output, key=lambda event: event['observed_at'] or ''),
            'sources': list(sources.values()), 'next_offset': next_offset(offset, limit, len(events))}


def project_timeline(db, project, as_of='', limit=12, since='', topic='', kind='', offset=0):
    window = Window(since, as_of)
    target, suggestions = resolve_project(db, project, as_of)
    base = {'project': clean(project), 'since': window.since, 'as_of': window.as_of}
    if target is None:
        return {**base, 'events': [], 'sources': [], 'suggested_projects': suggestions,
                'status': 'project_not_resolved'}
    return {**base, 'project': clean(target['name']), 'project_id': target['id'], 'candidates': target['records'],
            **timeline_page(db, target, window, topic, kind, limit, offset)}


def compare_projects(db, projects, topic, since='', as_of='', per_project=2):
    window = Window(since, as_of)
    if len({name.strip().casefold() for name in projects}) != len(projects):
        raise ValueError('Use distinct projects for a comparison.')
    lanes, seen = [], set()
    for name in projects:
        target, suggestions = resolve_project(db, name, as_of)
        if target is None:
            lanes.append({'requested_project': clean(name), 'status': 'project_not_resolved', 'suggestions': suggestions})
            continue
        if target['id'] in seen:
            raise ValueError('Two project names resolved to the same catalog entry.')
        seen.add(target['id'])
        lane = timeline_page(db, target, window, topic, '', per_project, 0, source_limit=2, characters=380)
        originals = history_hits(db, topic, window, role='user', project_name=target['name'],
                                 limit=per_project, characters=700)
        lanes.append({**project_summary(target), 'events': lane['events'], 'sources': lane['sources'],
                      'original_user_messages': originals,
                      'status': 'evidence_found' if lane['events'] or originals else 'no_matching_evidence'})
    return {'topic': clean(topic), 'since': window.since, 'as_of': window.as_of, 'projects': lanes,
            'interpretation': 'Compare the same question across project lanes. Evidence may differ in date and strength.'}


def theme_terms(text):
    return [term for term in search_terms(text) if term not in GENERIC and term not in THEME_PROMPT_WORDS]


def theme_rule_hits(db, window, query, terms, anchors=()):
    if not terms or not available(db, 'context_user_search'):
        return []
    cues = tuple(dict.fromkeys(cue for pattern, options in THEME_RULE_CUES if re.search(pattern, query, re.I)
                              for cue in options))
    if not cues:
        return []
    variants = [form for term in (anchors or terms[:12]) for form in term_forms(term)]
    body_query = 'text : ((' + ' OR '.join(f'"{term}"' for term in variants) + ') AND ('
    body_query += ' OR '.join(f'"{cue}"' for cue in cues) + '))'
    expression = re.compile(r'\b(?:' + '|'.join(re.escape(cue).replace(r'\ ', r'\s+')
                                                for cue in sorted(cues, key=len, reverse=True)) + r')\b', re.I)
    rows = db.execute(f'''SELECT {MESSAGE_FIELDS} FROM context_user_search f
        JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
        WHERE context_user_search MATCH :query AND c.private=0 AND m.role='user'
        AND m.branch_position IS NOT NULL AND {MESSAGE_DATES}
        ORDER BY bm25(context_user_search,1,0),m.rowid LIMIT :pool''',
        dict(window.parameters, query=body_query, pool=28 if anchors else 65))
    candidates = []
    for rank, row in enumerate(rows):
        body = row['text']
        # Center on each condition so words in distant sections cannot supply its support.
        windows = []
        for match in expression.finditer(body):
            # In short messages the user can state the action at the beginning and
            # put the condition at the end of the same turn.
            start = 0 if len(body) <= 1150 else max(0, match.start() - 490)
            end = len(body) if len(body) <= 1150 else min(len(body), match.end() + 520)
            clip = body[start:end]
            nearby = term_matches(terms, clip)
            if nearby and (not anchors or term_matches(anchors, clip)):
                strength = 0.25 + 0.22 / (1 + rank / 10) + min(3, len(nearby)) * 0.035
                strength += min(4, len(match[0].split())) * 0.036
                windows.append((strength, row, start, end))
        if windows:
            candidates.append(max(windows, key=lambda item: item[0]))
    candidates.sort(key=lambda item: -item[0])
    return [(message_excerpt(db, row, start, end - start), score)
            for score, row, start, end in candidates[:12 if anchors else 30]]


def theme_semantic_hits(db, queries, window):
    from local_semantic import search

    try:
        results = search(db, queries, window.end, limit=88)
    except (ImportError, OSError, ValueError, RuntimeError):
        return [[] for _ in queries]
    if results is None:
        return [[] for _ in queries]
    ids = sorted({rowid for hits in results for rowid, *_ in hits})
    if not ids:
        return [[] for _ in queries]
    marks = ','.join(f':key{index}' for index in range(len(ids)))
    parameters = dict(window.parameters, **{f'key{index}': rowid for index, rowid in enumerate(ids)})
    rows = {row['rowid']: row for row in db.execute(f'''SELECT m.rowid,{MESSAGE_FIELDS}
        FROM messages m JOIN chats c ON c.id=m.chat_id WHERE m.rowid IN ({marks})
        AND c.private=0 AND m.role='user' AND m.branch_position IS NOT NULL AND {MESSAGE_DATES}''', parameters)}
    return [[(rows[rowid], start, end, score, rank) for rank, (rowid, start, end, score) in enumerate(hits)
             if rowid in rows] for hits in results]


def theme_source_groups(db, refs, cutoff):
    chats = sorted({ref['chat_id'] for ref in refs})
    if not chats or not available(db, 'context_project_catalog'):
        return {}
    placeholders = ','.join('?' for _ in chats)
    groups = defaultdict(dict)
    for row in db.execute(f'''SELECT DISTINCT l.chat_id,p.id,p.name FROM context_project_catalog p
        JOIN context_project_members j ON j.project=p.id JOIN ledger l ON l.id=j.ledger_id
        JOIN chats c ON c.id=l.chat_id AND c.private=0
        WHERE l.chat_id IN ({placeholders}) AND l.status<>'dismissed'
        AND (? IS NULL OR l.observed_at<=?)''', (*chats, cutoff, cutoff)):
        groups[row['chat_id']][row['id']] = clean(row['name'])
    return groups


def theme_originals(db, topic, facets, phrases, window, limit):
    """Rank original user excerpts for the theme and reserve space for distinct aspects."""
    queries = [topic, *facets]
    terms = [theme_terms(query) for query in queries]
    anchors = [term for term in terms[0] if term not in THEME_RULE_WORDS][:4]
    term_pairs = []
    for query, query_terms in zip(queries, terms, strict=True):
        content = WORDS.findall(query.casefold())
        term_pairs.append({(left, right) for left, right in zip(content, content[1:])
                           if left in query_terms and right in query_terms})
    wants_condition = [bool(THEME_CONDITION.search(query)) for query in queries]
    wants_amount = [bool(re.search(r'\b(?:spend\w*|cap\w*|budget\w*|costs?|threshold|how many|how much|sample size)\b',
                                  query, re.I)) for query in queries]
    phrases = list(dict.fromkeys(phrase.strip() for phrase in phrases))
    phrase_patterns = [re.compile(re.escape(phrase).replace(r'\ ', r'\s+'), re.I) for phrase in phrases]
    ranked = {}

    def add(ref, view, strength):
        identity = (ref['chat_id'], ref['node'], ref['offset'])
        item = ranked.setdefault(identity, {'ref': ref, 'retrieval': {}})
        retrieval = item['retrieval']
        retrieval[view] = max(strength, retrieval.get(view, 0.0))

    for view, query in enumerate(queries):
        lexical = ' '.join(terms[view]) or query
        for rank, ref in enumerate(history_hits(db, lexical, window, role='user', limit=18, characters=880)):
            add(ref, view, 0.26 / (1 + rank / 9))
        for ref, strength in theme_rule_hits(db, window, query, terms[view]):
            add(ref, view, strength)
    for anchor in anchors[:3]:
        for ref, strength in theme_rule_hits(db, window, topic, terms[0], anchors=(anchor,)):
            add(ref, 0, strength)
    # A broad topic can contain two different objects. Search the main terms separately
    # so the more common object cannot crowd its counterpart out of the candidate pool.
    for term in terms[0][:3 if facets else 5]:
        for rank, ref in enumerate(history_hits(db, term, window, role='user', limit=12, characters=880)):
            add(ref, 0, 0.22 / (1 + rank / 8))
    phrase_checks = []
    phrase_results = history_phrase_hits(db, phrases, window, role='user', limit=14, characters=880)
    for phrase, hits in zip(phrases, phrase_results, strict=True):
        phrase_checks.append({'phrase': clean(phrase), 'has_eligible_match': bool(hits)})
        for rank, ref in enumerate(hits):
            add(ref, 0, 0.17 / (1 + rank / 10))
    for view, hits in enumerate(theme_semantic_hits(db, queries, window)):
        for row, start, end, similarity, rank in hits:
            # Keep the retrieved passage and some context on both sides of its boundary.
            offset = max(0, start - 75)
            ref = message_excerpt(db, row, offset, max(880, end - offset + 90))
            strength = 0.20 * similarity + 0.32 / (1 + rank / 9)
            add(ref, view, strength)

    candidates = list(ranked.values())
    published = theme_source_groups(db, (item['ref'] for item in candidates), window.end)
    for item in candidates:
        ref = item['ref']
        body = ref['text']
        openings = [phrase for phrase, pattern in zip(phrases, phrase_patterns, strict=True) if pattern.search(body)]
        content = WORDS.findall(body.casefold())
        excerpt_pairs = set(zip(content, content[1:]))
        matches = [term_matches(query_terms, body) for query_terms in terms]
        scoped = bool(THEME_CONDITION.search(body))
        bounded_amount = any(THEME_LIMIT.search(body[max(0, number.start() - 75):number.end() + 75])
                             for number in THEME_AMOUNT.finditer(body))
        item.update(terms=matches[0], phrases=openings, scores={})
        for view, matched in enumerate(matches):
            direct = item['retrieval'].get(view)
            if direct is None and not matched:
                continue
            precision = min(len(matched), 4) * 0.105
            phrase_match = min(len(term_pairs[view] & excerpt_pairs), 2) * 0.22
            scoped_match = 0.18 if wants_condition[view] and scoped else 0.0
            amount_match = 0.19 if wants_amount[view] and bounded_amount and matched else 0.0
            distinct_wording = min(len(openings), 2) * (0.085 if matched or scoped_match else 0.025)
            passing_mention = 0.22 if len(body) < 100 and len(matched) < 2 and not scoped_match else 0.0
            item['scores'][view] = ((direct if direct is not None else 0.055) + precision + phrase_match
                                     + scoped_match + amount_match + distinct_wording - passing_mention)
        membership = published.get(ref['chat_id'], {})
        title = project_name(ref['title'])
        exact = [project_id for project_id, name in membership.items() if name.casefold() == title.casefold()]
        project_id = exact[0] if exact else next(iter(membership)) if len(membership) == 1 else None
        item['group'] = project_id or title.casefold() or ref['chat_id']
        if project_id:
            ref['catalog_project'] = {'id': project_id, 'name': membership[project_id]}

    selected = []
    used_groups, used_nodes, used_text = set(), set(), set()
    new_terms = set(anchors or terms[0][:5])

    def pick(view=None):
        eligible = (item for item in candidates if (view is None or view in item['scores'])
                    and item['group'] not in used_groups and item['ref']['node'] not in used_nodes
                    and item['ref']['text'] not in used_text)
        def priority(item):
            score = max(item['scores'].values()) if view is None else item['scores'][view]
            novelty = min(2, len(new_terms.intersection(item['terms']))) * 0.17
            return score + novelty, item['ref']['created'] or 0
        winner = max(eligible, key=priority, default=None)
        if winner:
            selected.append(winner)
            used_groups.add(winner['group'])
            used_nodes.add(winner['ref']['node'])
            used_text.add(winner['ref']['text'])
            new_terms.difference_update(winner['terms'])
        return winner

    coverage = []
    for view, facet in enumerate(facets, 1):
        supporting = pick(view) if len(selected) < limit else None
        coverage.append({'facet': clean(facet), 'source_id': supporting['ref']['id'] if supporting else None})
    while len(selected) < limit and pick():
        pass
    refs = []
    for index, item in enumerate(selected):
        ref = {**item['ref'], 'matched_topic_terms': item['terms'], 'matched_phrases': item['phrases']}
        if index < 3:
            nearby = (other for other in candidates if other['ref']['chat_id'] == ref['chat_id']
                      and other['ref']['node'] != ref['node']
                      and set(other['terms']) - set(item['terms']) and other['scores'].get(0, 0.0) >= 0.32)
            supporting = max(nearby, key=lambda other: other['scores'][0], default=None)
            if supporting:
                ref['related_user_excerpt'] = supporting['ref']
        refs.append(ref)
    return refs, coverage, phrase_checks


def explore_topic(db, topic, since='', as_of='', kind='', limit=6, phrases=(), facets=()):
    window = Window(since, as_of)
    originals, coverage, phrase_checks = theme_originals(db, topic, facets, phrases, window, limit)
    ranked = ranked_claims(db, topic, window, kinds=(kind,) if kind else ())
    memberships = defaultdict(list)
    if available(db, 'context_project_catalog'):
        for row in db.execute('''SELECT j.ledger_id,p.id,p.name FROM context_project_catalog p
            JOIN context_project_members j ON j.project=p.id ORDER BY p.item_count DESC,p.id'''):
            memberships[row['ledger_id']].append((row['id'], row['name']))
    groups, used_chats = {}, set()
    original_chats = {ref['chat_id'] for ref in originals}
    # Give derived claims tied to the returned originals room before adding theme leads.
    on_topic = [entry for entry in ranked[:420] if entry[0][0] >= 2]
    on_topic.sort(key=lambda entry: entry[1]['chat_id'] not in original_chats)
    for row, refs in supported_claims(db, on_topic, window):
        key, name = next(iter(memberships[row['id']]), (None, row['scope']))
        identity = key or name.casefold()
        if identity in groups or row['chat_id'] in used_chats:
            continue
        groups[identity] = {'name': clean(name), 'project_id': key, 'example': claim_payload(row, refs)}
        used_chats.add(row['chat_id'])
        if len(groups) == min(limit, 4):
            break
    return {'topic': clean(topic), 'since': window.since, 'as_of': window.as_of,
            'original_user_messages': originals, 'facet_candidates': coverage, 'phrase_checks': phrase_checks,
            'examples': list(groups.values()),
            'interpretation': 'Read the ranked original user excerpts first. Facet candidates are leads and still '
                              'need interpretation. Use a focused follow-up when a specific missing detail matters.'}


def trace_decision(db, topic, project='', since='', as_of='', limit=8):
    window = Window(since, as_of)
    target, suggestions = resolve_project(db, project, as_of) if project else (None, [])
    if project and target is None:
        return {'topic': clean(topic), 'status': 'project_not_resolved', 'suggestions': suggestions}
    project_id = target['id'] if target else ''
    ranked = ranked_claims(db, topic, window, project_id, ('decision', 'correction', 'preference'))
    top = ranked[:max(28, limit * 4)]
    if top:
        # Preserve the oldest and newest comparably relevant observations before filling with top matches.
        strong = [item for item in ranked if item[0][:2] == top[0][0][:2]]
        earliest = min(strong, key=lambda item: item[0][3])
        latest = max(strong, key=lambda item: item[0][3])
        ordered = {item[1]['id']: item for item in (latest, earliest, *top)}
        top = list(ordered.values())
    selected = {}
    for row, refs in supported_claims(db, top, window):
        selected.setdefault(row['id'], (row, refs))
        if len(selected) >= limit:
            break
        previous = linked_predecessor(db, row, window)
        if previous is not None:
            selected.setdefault(previous[0]['id'], previous)
        if len(selected) >= limit:
            break
    observations = [claim_payload(row, refs, row['supersedes'] if row['supersedes'] in selected else None)
                    for row, refs in sorted(selected.values(),
                                            key=lambda item: (item[0]['observed_at'] or 0, item[0]['id']))]
    originals = history_hits(db, topic, window, role='user', project_name=target['name'] if target else '',
                             limit=min(limit, 5))
    directions = recent_user_directions(db, topic, window, target, limit=min(limit, 3)) if target else []
    return {'topic': clean(topic), 'project': clean(target['name']) if target else None,
            'since': window.since, 'as_of': window.as_of, 'observations': observations,
            'original_user_messages': sorted(originals, key=lambda ref: ref['created'] or 0),
            'recent_user_directions': directions,
            'interpretation': 'Recent directions are original user messages, newest first. Prefer a later explicit '
                              'instruction when it changes the same issue under the same conditions. Preserve older '
                              'decisions for their dates and keep separate scopes separate. Only supersedes identifies '
                              'an explicit ledger link. If the wording leaves the relationship unclear, show both sources.'}
