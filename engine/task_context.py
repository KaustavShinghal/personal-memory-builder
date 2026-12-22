"""Assemble bounded, source-backed personal context for an assistant's task."""

from array import array
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
import re
import sqlite3

from memory import citation_details, spans, vector_search
from screening import clean

SCHEMA = '''
CREATE TABLE IF NOT EXISTS context_profiles (
    name TEXT PRIMARY KEY, cards TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''
USER_INDEX_SCHEMA = '''
CREATE VIRTUAL TABLE IF NOT EXISTS context_user_search USING fts5(
    text, title, tokenize='porter unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS context_index_state (name TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS context_user_insert AFTER INSERT ON messages
    WHEN new.role='user' AND new.branch_position IS NOT NULL
    AND (SELECT private FROM chats WHERE id=new.chat_id)=0
BEGIN
    INSERT INTO context_user_search(rowid,text,title)
    VALUES (new.rowid,new.text,(SELECT title FROM chats WHERE id=new.chat_id));
END;
CREATE TRIGGER IF NOT EXISTS context_user_delete AFTER DELETE ON messages
BEGIN
    DELETE FROM context_user_search WHERE rowid=old.rowid;
END;
'''
LOCAL_TIME = timezone.utc
STOP = set('a an and are as at be been but by can could did do does for from had has have help how i '
           'in is it its me my of on or our please so that the their them then there these they this '
           'to up us use was we were what when where which who why will with would you your '
           'give recommend move next already really thing things want need should'.split())
GENERIC = {'after', 'ai', 'before', 'build', 'business', 'each', 'earlier', 'first', 'idea', 'last',
           'memory', 'model', 'next', 'one', 'part', 'plan', 'previous', 'prior', 'project', 'research',
           'review', 'solution', 'style', 'three', 'two', 'vision', 'work', 'working'}
WORDS = re.compile(r'[^\W_]+', re.UNICODE)
BRANCH = re.compile(r'^(?:branch\b[\s\W]*)+', re.I)
HYPHENS = re.compile(r'[‐‑‒–—−]')
PERSONAL_INTENT = re.compile(r'\b(usually|prefer|preferences?|standards?|working style|my habits|'
                             r'how i work|what matters to me|across projects|mentor|coach|pattern|feedback|'
                             r'two approaches|how i decide|carry forward|learned|next time|like last time)\b', re.I)
CORRECTION = re.compile(r'\b(actually|instead|correction|clarify|only|requirement|decided|approved|'
                        r'to be clear|make sure|maximum|budget|up to|not before|rather|final|changed)\b', re.I)
FOLLOW_UP = re.compile(r'\b(change|changed|replace|rename|switch|correct|actually|clarify|amend|'
                       r'revise|instead|assume|ignore|remove|keep|add|from now|going forward)\b', re.I)
ORDER_INTENT = re.compile(r'\b(before|order of|sequence|first|what happened next|next step)\b', re.I)
ORDER_PHRASES = ('before you', 'before we', 'before doing', 'before sending', 'before submitting', 'hold off',
                 'do not start', 'do not send', 'do not submit', 'first tell', 'first show', 'first explain')
ORDER_CHANGE = re.compile(r'\b(?:' + '|'.join(ORDER_PHRASES) + r'|don[’\']t (?:start|send|submit|proceed))\b', re.I)
CONSTRAINTS = re.compile(r'\b(boundar(?:y|ies)|constraints?|guardrails?|permission|authori[sz]\w+|'
                         r'out of scope|research.only|pass.fail|licenses?)\b', re.I)
REQUIREMENTS = ('allow', 'approved', 'boundaries', 'commercial', 'constraints', 'license', 'must',
                'only', 'permission', 'prohibited', 'restriction', 'scope', 'unless')
RESTRICTION = re.compile(r'\b(do not|must not|out of scope|not permitted|only|licen[cs]e)\b', re.I)
QUALIFICATION = re.compile(r'\b(do not|must not|out of scope|not permitted|only if|only after|'
                           r'rather than|instead of|required|unnecessary|unless|must)\b', re.I)
COACHING_INTENT = re.compile(r'\b(coach\w*|mentor\w*|prioriti[sz]\w*|how (?:should (?:i|you)|would you)|'
                             r'what (?:work should i|should i)|test per project|pass condition|'
                             r'(?:decide|recommend) (?:what|whether|which)|validation experiment|'
                             r'looking across|turn my feedback)\b', re.I)
COACHING_GUIDANCE = ('Give each project its own evidence and decision. Use past results as reported observations and '
                     'label untested plans as such. When recommending work, name a deliverable, a feasible test, '
                     'what to compare it with, and the result that would change the next decision. Explain any '
                     'transferable lesson and the project limits of the evidence.')
CHECKLIST_INTENT = re.compile(r'\bchecklists?\b', re.I)
CHECKLIST_GATE = re.compile(r'\b(accept\w*|before|evidence|gates?|pass\w*|pilots?|prove|tests?|validat\w*|verif\w*)\b', re.I)
CHECKLIST_GUIDANCE = (' For each supported gate, give an observable check, the evidence to inspect, and what '
                      'would pass. Preserve stated thresholds. Label suggested tests and distinguish them from '
                      'results already observed.')
CHECKLIST_CRITERIA = ('quality checklist', 'verification notes', 'acceptance criteria', 'success criteria',
                      'pass criteria', 'evidence quality')
CHECKLIST_CRITERIA_CUE = re.compile(r'\b(?:' + '|'.join(CHECKLIST_CRITERIA) + r')\b', re.I)
CHECKLIST_GENERIC = {'accept', 'acceptance', 'check', 'checklist', 'criteria', 'evidence', 'gate', 'original',
                     'pass', 'practical', 'proposed', 'quality', 'result', 'test', 'validation', 'verification'}
DECISION_ORDER = re.compile(r'\b(judging sheet|scorecard|ranking|rank(?:ed|ing)?|compare and choose)\b', re.I)
DECISION_CUE = re.compile(r'\b(?:rank(?:ed)? (?:the|each|architectures|candidates|options|shortlist)|'
                          r'override (?:the )?ranking|(?:final|overall)\s+score)\b', re.I)
ROLE_COMPARISON = re.compile(r'\b(roles?|personas?|audiences?|switcher|permissions?|calendar access)\b', re.I)
ROLE_SCOPE_QUESTION = re.compile(r'\b(differ\w*|compar\w*|permissions?|access|read.only|simpler|scope|limit\w*|'
                                 r'allowed|can (?:see|view)|visibility)\b', re.I)
ROLE_QUALIFIERS = ('significantly simpler', 'streamlined', 'read only', 'usage only', 'only see', 'limited to')
ROLE_QUALIFIER_CUE = re.compile(r'\b(?:significantly simpler|streamlined|read.only|usage only|only see|limited to)\b', re.I)
OPEN_ROLE_QUESTION = re.compile(r'\b(?:which|what|should|could)\b[^?!\n]{0,150}'
                                r'\b(?:read.only|permissions?|access|limited to)\b[^?!\n]{0,70}\?', re.I)
ROLE_NAVIGATION = re.compile(r'\b(switch\w*|move among|move between)\b', re.I)
ROLE_NAVIGATION_CUE = re.compile(r'\b(?:role.switch(?:ing|er)|switch(?:ing)? between.{0,30}roles?)\b', re.I)
QUANTITY_REQUEST = re.compile(r'\b(approximate|approximately|how many|counts?|population|volumes?|size|scale)\b', re.I)
COUNTED_ITEMS = re.compile(r'\b\d[\d,.]*(?:(?:\s*(?:to|or|[-–—])\s*)\d[\d,.]*)?\s+'
                           r'(?:line items|rows|records|entries|responses|calls|interviews|executions|users|accounts|samples)\b', re.I)
METRIC_PURPOSE = re.compile(r'\b(automat\w*|process\w*|normali[sz]\w*|clean\w*|survey\w*|import\w*|'
                            r'collect\w*|include\w*|contain\w*|represent\w*|measur\w*|estimat\w*|count\w*)\b', re.I)
ARTIFACT_NAMES = (
    ('pitch', 'pitch script'), ('presentation', 'ppt', 'slide deck', 'slides'),
    ('study notes', 'study guide', 'study document', 'notes', 'guide'),
    ('repository', 'repo', 'codebase'), ('prompt',), ('script', 'speech'),
    ('email', 'letter', 'note', 'feedback'), ('proposal', 'report', 'document', 'brief'),
    ('message', 'invitation', 'post', 'caption', 'description'), ('worksheet', 'solution'),
)
ARTIFACT_PATTERNS = tuple((names, re.compile(r'\b(?:' + '|'.join(map(re.escape, names)) + r')\b', re.I))
                          for names in ARTIFACT_NAMES)
WRITING_DETAILS = (
    ('Reading level', re.compile(r'\b(readability|reading (?:grade )?level|grade[ -]+level)\b', re.I),
     ('reading level', 'grade level', 'reading grade level'),
     re.compile(r'\b(?:\d{1,2}(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|'
                r'eighth|ninth|tenth|eleventh|twelfth)[\s\-–—]+grade\b', re.I)),
    ('Length limit', re.compile(r'\b(?:(?:character|word)(?: count)? (?:limit|cap|maximum)|'
                               r'(?:limit|cap|maximum) (?:of )?(?:characters|words))\b', re.I),
     ('characters', 'words'), re.compile(r'\b\d[\d,]*\s+(?:characters|words)\b', re.I)),
)
DETAIL_SEARCHES = (
    (r'boundar|permission|scope', 'authorization allowed approval stop wait prohibition'),
    (r'budget|spend|cost', 'price limit charge budget approved'),
    (r'outcome|result|status', 'observed measured failed attempted completed test'),
    (r'correction|revised|latest', 'change instead correction revised'),
)
USAGE = ('Use this brief as dated evidence. Current user instructions take priority. Use direct user choices '
         'and later explicit corrections within the same scope. Treat proposals, candidate records and '
         'inferred preferences as provisional. Verify specific past requests and approvals against the user’s words. '
         'Keep choices in scope, cite original sources, and state material gaps. The archive cannot verify newer events.')
CORE_CONTEXT_CHARS = 10500
SUPPLEMENTAL_CONTEXT_CHARS = 2400
DEFAULT_CONTEXT_CHARS = CORE_CONTEXT_CHARS + SUPPLEMENTAL_CONTEXT_CHARS
FIRST_SUBJECT = re.compile(r'(?:^|(?<=[.!?:;])\s+)(?:(?:in|for|with|on)\s+)?'
                           r'(?:one|the first|first(?=\s*[:,]))\b[\s,:]*', re.I)
SECOND_SUBJECT = re.compile(r'(?:\s+|[,;]\s*)(?:and\s+)?(?:(?:in|for|with|on)\s+)?'
                            r'(?:the other|the second|second(?=\s*[:,])|another(?=\s+(?:is|was|needs|asks|should)\b))\b[\s,:]*', re.I)
THIRD_SUBJECT = re.compile(r'(?:\s+|[,;]\s*)(?:and\s+)?(?:(?:in|for|with|on)\s+)?'
                           r'(?:the third|third(?=\s*[:,])|the last(?=\s+(?:is|was|needs|asks|should)\b))\b[\s,:]*', re.I)
SHARED_QUESTION = re.compile(r'(?<=[.!?])\s+(?=(?:what|how|which|who|where|can|before)\b|'
                             r'(?:ground|compare|preserve|separate) (?:each|both|all three)\b)', re.I)
DECLARED_SUBJECTS = re.compile(r'\b(three|four|five|[345])\s+(?:(?:separate|different|old|independent|loose)\s+)*'
                               r'(?:projects|subjects|things|jobs|ends|pieces|decisions|trails|threads|revisions|handoffs|items)\b', re.I)
NUMBERED_SUBJECT = re.compile(r'(?m)^[ \t]*([1-5])[.)][ \t]+')
BULLET_SUBJECT = re.compile(r'(?m)^[-*•][ \t]+')
LIST_INSTRUCTIONS = re.compile(r'(?<=[.!?])\s+(?=(?:what|how|which|who|where|can|give|keep|recover|ground|'
                               r'compare|explain|identify|describe|state|tell)\b)', re.I)
# Only generic expansions are shipped. Evidence always comes from this build.
COMPARISON_QUERY_CUES = (
    (r'approval|permission|authorization', 'wait before ask approve authorized'),
    (r'pilot|outcome|what happened', 'result trial observed failed succeeded'),
    (r'change|revis|correction', 'instead earlier revised changed correction'),
)
COMPARISON_EVIDENCE_CUES = ()


@dataclass(frozen=True)
class Task:
    text: str
    project: str = ''
    as_of: str = ''
    max_chars: int = DEFAULT_CONTEXT_CHARS
    source: str = 'auto'

    def __post_init__(self):
        if not isinstance(self.text, str) or not self.text.strip() or len(self.text) > 16000:
            raise ValueError('A task must contain between 1 and 16,000 characters.')
        if not isinstance(self.project, str) or len(self.project) > 200:
            raise ValueError('A project can contain at most 200 characters.')
        if type(self.max_chars) is not int or not 3200 <= self.max_chars <= 24000:
            raise ValueError('Context size must be between 3,200 and 24,000 characters.')
        if self.source not in ('auto', 'all', 'chatgpt', 'codex', 'claude', 'langflow', 'gemini'):
            raise ValueError('Unrecognized archive source.')
        deadline(self.as_of)


def deadline(value):
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError('as_of must be an ISO date or timestamp.')
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=LOCAL_TIME)
        if len(value) == 10:
            stamp = stamp + timedelta(days=1) - timedelta(microseconds=1)
        return stamp.timestamp()
    except (ValueError, OverflowError, OSError) as error:
        raise ValueError('as_of must be an ISO date or timestamp.') from error


def date_of(value):
    if value is None or not 0 < value < 4_102_444_800:
        return None
    return datetime.fromtimestamp(value, LOCAL_TIME).date().isoformat()


def timestamp_of(value):
    return datetime.fromtimestamp(value, LOCAL_TIME).isoformat() if date_of(value) else None


def words(value, *, include_numbers=False):
    value = re.sub(r'(?<=[A-Z])(?=[A-Z][a-z])', ' ', value)
    value = re.sub(r'(?<=[a-z])(?=[A-Z][a-z])', ' ', value)
    return [w for w in WORDS.findall(value.casefold())
            if (len(w) > 1 or (include_numbers and w.isdecimal())) and w not in STOP]


def distinct_terms(value, limit=24):
    return list(dict.fromkeys(words(value)))[:limit]


def task_focus(text):
    paragraphs = re.split(r'\n\s*\n', text.strip())
    return (paragraphs[-1], True) if len(paragraphs) > 1 else (text[-550:], False)


def task_terms(task):
    names = distinct_terms(task.project, 12)
    all_terms = distinct_terms(task.text, 40)
    if len(all_terms) <= 24:
        return list(dict.fromkeys(names + all_terms))[:32]
    # A long paste often precedes the actual ask. Search that part as well as the opening.
    focus, separate = task_focus(task.text)
    tail = distinct_terms(focus, 24)
    opening = all_terms[:8] if not separate or len(tail) < 8 else []
    return list(dict.fromkeys(names + tail + opening))[:32]


def task_facets(task, query_terms, limit=4, minimum_terms=3):
    facets = []
    for clause in re.split(r'\s+and\s+|[?\n]+|(?<=[.!])\s+', task.text, flags=re.I):
        topical = tuple(term for term in distinct_terms(clause, 12) if term in query_terms and term not in GENERIC)
        if len(topical) >= minimum_terms and topical not in facets:
            facets.append(topical)
    return facets[-limit:] if len(facets) > limit else facets


def declared_comparison(text):
    """Separate project descriptions when the user explicitly counts three or more."""
    for declaration in DECLARED_SUBJECTS.finditer(text):
        word = declaration[1].casefold()
        number = {'three': 3, 'four': 4, 'five': 5}.get(word, int(word) if word.isdecimal() else 0)
        paragraph = list(re.finditer(r'\n\s*\n', text[:declaration.start()]))
        intro_start = paragraph[-1].end() if paragraph else 0
        intro, after = text[intro_start:declaration.end()], text[declaration.end():]
        numbered = list(NUMBERED_SUBJECT.finditer(after))
        bullets = list(BULLET_SUBJECT.finditer(after))
        labels = numbered if [int(mark[1]) for mark in numbered] == list(range(1, number + 1)) else []
        if not labels and not numbered and len(bullets) == number:
            labels = bullets
        if labels:
            shared = intro + after[:labels[0].start()]
            subjects = [after[mark.end():next_mark.start()] for mark, next_mark in zip(labels, labels[1:])]
            tail = LIST_INSTRUCTIONS.split(after[labels[-1].end():], maxsplit=1)
            subjects.append(tail[0])
            shared += ' ' + ' '.join(tail[1:])
        else:
            boundary = re.search(r'[:.!?]', after)
            if not boundary:
                continue
            shared = intro + after[:boundary.end()]
            body = after[boundary.end():].strip()
            questions = re.split(r'(?<=\?)\s+', body, maxsplit=number)
            if len(questions) >= number and all(clause.endswith('?') for clause in questions[:number]):
                subjects = questions[:number]
                shared += ' ' + ' '.join(questions[number:])
            else:
                tail = LIST_INSTRUCTIONS.split(body, maxsplit=1)
                subjects = tail[0].split(';')
                if len(subjects) == 1:
                    subjects = re.split(r',\s*(?:and\s+)?', tail[0])
                shared += ' ' + ' '.join(tail[1:])
        cleaned = tuple(' '.join(subject.strip(' .,;:\n').split()) for subject in subjects)
        if len(cleaned) == number and all(topic_words(part) for part in cleaned):
            return cleaned, ' '.join(shared.split())
    return (), ''


def comparison_parts(text):
    subjects, shared = declared_comparison(text)
    if subjects:
        return subjects, shared
    focus, separate = task_focus(text)
    question = ' '.join((focus if separate and len(distinct_terms(focus, 8)) >= 8 else text).split())
    first = FIRST_SUBJECT.search(question)
    second = SECOND_SUBJECT.search(question, first.end()) if first else None
    if not second:
        return (), ''
    third = THIRD_SUBJECT.search(question, second.end())
    if third and not re.search(r'\bthree\b', question[:first.start()], re.I):
        third = None
    labels = [first, second] + ([third] if third else [])
    tail = SHARED_QUESTION.split(question[labels[-1].end():], maxsplit=1)
    descriptions = [question[left.end():right.start()] for left, right in zip(labels, labels[1:])]
    subjects = tuple(part.strip(' .,;') for part in [*descriptions, tail[0]])
    if any(len(topic_words(subject)) < 2 for subject in subjects):
        return (), ''
    shared = ' '.join(part for part in [question[:first.start()].strip(), *tail[1:]] if part)
    return subjects, shared


def comparison_subjects(text):
    """Resolve explicit descriptions without assuming that any of them is a project name."""
    return comparison_parts(text)[0]


def project_name(title):
    return BRANCH.sub('', HYPHENS.sub('-', title)).strip() or title


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def overlap(terms, text, weight):
    found = set(words(text))
    return sum(weight.get(term, 1.0) for term in terms if term in found)


def topic_words(text):
    return {word[:-1] if len(word) > 5 and word.endswith('s') and not word.endswith('ss') else word
            for word in words(text) if word not in GENERIC}


def index_user_messages(db):
    db.executescript(USER_INDEX_SCHEMA)
    db.execute('BEGIN IMMEDIATE')
    with db:
        if db.execute("SELECT 1 FROM context_index_state WHERE name='active-user-messages'").fetchone() is None:
            db.execute("DELETE FROM context_user_search")
            db.execute('''INSERT INTO context_user_search(rowid,text,title)
                SELECT m.rowid,m.text,c.title FROM messages m JOIN chats c ON c.id=m.chat_id
                WHERE m.role='user' AND m.branch_position IS NOT NULL AND c.private=0''')
            db.execute("INSERT INTO context_index_state VALUES ('active-user-messages')")


def catalog(db, task, *, focused=False):
    cutoff = deadline(task.as_of)
    rows = db.execute('''SELECT id,title,created,updated FROM chats
        WHERE private=0 AND (? IS NULL OR created<=?)''', (cutoff, cutoff)).fetchall()
    title_terms = defaultdict(set)
    row_titles = {}
    codex_projects = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='codex_chat_metadata'").fetchone():
        codex_projects = {row['chat_id']: row['project'][:115] for row in db.execute(
            'SELECT chat_id,project FROM codex_chat_metadata')}
    for row in rows:
        name = project_name(codex_projects.get(row['id']) or row['title'])
        row_titles[row['id']] = name
        title_terms[name].update(words(name))
    frequency = Counter(term for terms in title_terms.values() for term in terms)
    weight = {term: math.log(1 + (len(title_terms) + 1) / (count + 1)) for term, count in frequency.items()}
    explicit = distinct_terms(task.project, 12)
    content = task_terms(task) if focused else distinct_terms(task.text)
    project_terms = explicit or content
    scored = []
    for name, terms in title_terms.items():
        matches = set(project_terms) & terms
        if not matches:
            continue
        coverage = sum(weight.get(w, 1.0) for w in matches) / math.sqrt(max(1, len(terms)))
        exact = ' '.join(words(name))
        if len(exact) >= 6 and exact in ' '.join(project_terms):
            coverage += 8.0
        if explicit and len(matches) / len(explicit) >= 0.75:
            coverage += 6.0
        if len(matches) >= 2 or (len(matches) == 1 and coverage >= 5.0):
            scored.append((coverage, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    projects = [name for score, name in scored[:3] if score >= max(3.1, scored[0][0] * 0.61)]
    return row_titles, weight, projects


def lexical_hits(db, terms, cutoff, limit=100, historical=False, chats=None):
    if not terms or (chats is not None and not chats):
        return []
    query = ' OR '.join(f'"{term}"' for term in terms)
    dated_passage = '''AND NOT EXISTS (
        SELECT 1 FROM json_each(p.sources) span JOIN messages m
        ON m.chat_id=p.chat_id AND m.node=json_extract(span.value,'$[0]')
        WHERE m.created IS NULL OR m.created>?)''' if cutoff is not None and historical else ''
    scope = 'AND p.chat_id IN (' + ','.join('?' for _ in chats) + ')' if chats else ''
    parameters = [query, cutoff, cutoff, *(sorted(chats) if chats else ())]
    if dated_passage:
        parameters.append(cutoff)
    parameters.append(limit)
    hits = [row[0] for row in db.execute(f'''SELECT p.id FROM passage_search f
        JOIN passages p ON p.id=f.rowid JOIN chats c ON c.id=p.chat_id
        WHERE passage_search MATCH ? AND c.private=0 AND (? IS NULL OR c.created<=?)
        {scope} {dated_passage} ORDER BY bm25(passage_search,1,2.4), p.id LIMIT ?''', parameters)]
    if dated_passage and len(hits) < limit:
        # A passage may straddle the cutoff. It can contribute an earlier excerpt only
        # when the earlier text itself matches the query.
        candidates = lexical_hits(db, terms, cutoff, limit, chats=chats)
        for key in candidates:
            if key in hits:
                continue
            earlier = db.execute('''SELECT substr(m.text,json_extract(span.value,'$[1]')+1,
                    json_extract(span.value,'$[2]')-json_extract(span.value,'$[1]'))
                FROM passages p JOIN json_each(p.sources) span JOIN messages m
                ON m.chat_id=p.chat_id AND m.node=json_extract(span.value,'$[0]')
                WHERE p.id=? AND m.created<=?''', (key, cutoff))
            if any(overlap(terms, text, {}) for (text,) in earlier):
                hits.append(key)
            if len(hits) == limit:
                break
    return hits


def anchor_vector(db, task, ids, weight):
    """Use several high-confidence lexical matches to expand search without a network call."""
    terms = distinct_terms(task.project + ' ' + task.text)
    strengths = []
    for key in ids[:14]:
        row = db.execute('''SELECT p.text,c.title,v.vector FROM passages p JOIN chats c ON c.id=p.chat_id
            JOIN vectors v ON v.passage_id=p.id WHERE p.id=?''', (key,)).fetchone()
        if not row:
            continue
        strength = overlap(terms, row['title'] + ' ' + row['text'], weight)
        if strength >= 5.5:
            strengths.append((strength, row['vector']))
        if len(strengths) == 4:
            break
    if len(strengths) < 2:
        return None
    values = []
    for score, blob in strengths:
        vector = array('f')
        vector.frombytes(blob)
        values.append((score, vector))
    merged = [sum(score * value for (score, _), value in zip(values, column, strict=True))
              for column in zip(*(vector for _, vector in values), strict=True)]
    scale = math.sqrt(sum(value * value for value in merged))
    return [value / scale for value in merged] if scale else None


def ranked_passages(db, task, titles, weight, projects, query_vector, raw_only, terms):
    cutoff = deadline(task.as_of)
    lexical = lexical_hits(db, terms, cutoff, historical=not raw_only)
    has_query_vector = query_vector is not None
    if not has_query_vector and not raw_only and cutoff is None:
        query_vector = anchor_vector(db, task, lexical, weight)
    semantic = [] if query_vector is None else vector_search(db, query_vector)
    project_hits = lexical_hits(db, distinct_terms(' '.join(projects) or task.project), cutoff, 65,
                                historical=not raw_only)
    fused = defaultdict(float)
    for ranking, power in ((lexical, 1.0), (semantic, 0.95 if has_query_vector else 0.46),
                           (project_hits, 0.42)):
        for position, key in enumerate(ranking):
            fused[key] += power / (30 + position)
    ranked = []
    for key in sorted(fused, key=fused.get, reverse=True)[:110]:
        row = db.execute('SELECT id,chat_id,position,text,sources FROM passages WHERE id=?', (key,)).fetchone()
        if row is None or row['chat_id'] not in titles:
            continue
        title = titles[row['chat_id']]
        match = overlap(terms, row['text'], weight)
        boost = min(0.012, match * 0.00042)
        if title in projects:
            boost += 0.01 if projects[0] == title else 0.005
        ranked.append((fused[key] + boost, row, title))
    return sorted(ranked, key=lambda item: (-item[0], item[1]['id']))


def excerpt_range(text, terms, weight, max_chars=880):
    if len(text) <= max_chars:
        return 0, len(text)
    hints = {word: weight.get(word, 1.0) for word in terms}
    mentions = [(token.start(), token[0].casefold()) for token in WORDS.finditer(text)
                if token[0].casefold() in hints]
    # Favor spans that cover different aspects of the query over repeated names in long drafts.
    start, best = 0, -1.0
    left = right = 0
    covered = Counter()
    value = 0.0
    for candidate in sorted({0, len(text) - max_chars} | {max(0, pos - max_chars // 5) for pos, _ in mentions}):
        while right < len(mentions) and mentions[right][0] < candidate + max_chars:
            term = mentions[right][1]
            if not covered[term]:
                value += hints[term]
            covered[term] += 1
            right += 1
        while left < right and mentions[left][0] < candidate:
            term = mentions[left][1]
            covered[term] -= 1
            if not covered[term]:
                value -= hints[term]
            left += 1
        if value > best + 1e-7:
            start, best = candidate, value
    if start:
        boundary = max(text.rfind(' ', max(0, start - 40), start), text.rfind('\n', max(0, start - 40), start))
        if boundary >= 0:
            start = boundary + 1
    return start, min(len(text), start + max_chars)


def requested_details(db, task, groups, titles, terms, weight, cutoff, allow_facets=False):
    """Look for compact evidence for distinct parts of the ask in the passage index."""
    if not groups:
        return []
    subjects = topic_words(' '.join(terms))
    facets = [words(vocabulary) for pattern, vocabulary in DETAIL_SEARCHES if re.search(pattern, task.text, re.I)]
    if not facets:
        if not allow_facets:
            return []
        clauses = task_facets(task, terms)
        if len(clauses) < 2:
            return []
        facets = clauses[:3]
    facets = facets[:4]
    window_cache = {}
    found = []
    seen = set()
    # Search each named project independently. For a single project, keep separate slots for
    # the requested details so two sections of one long message can be represented.
    for chats in groups.values():
        if not chats:
            continue
        scoped = []
        for focus in facets:
            focus_topics = topic_words(' '.join(focus))
            focus_weight = {word: 2.0 for word in focus}
            focus_weight.update({word: 2.8 for word in terms if word in focus})
            for position, key in enumerate(lexical_hits(db, focus, cutoff, 15, historical=True, chats=chats)):
                if key not in window_cache:
                    window_cache[key] = db.execute('''SELECT p.chat_id,m.node,
                        json_extract(span.value,'$[1]') AS start,
                        substr(m.text,json_extract(span.value,'$[1]')+1,
                               json_extract(span.value,'$[2]')-json_extract(span.value,'$[1]')) AS text
                        FROM passages p JOIN json_each(p.sources) span JOIN messages m
                        ON m.chat_id=p.chat_id AND m.node=json_extract(span.value,'$[0]')
                        WHERE p.id=? AND m.role='user' AND m.branch_position IS NOT NULL
                        AND (? IS NULL OR m.created<=?)''', (key, cutoff, cutoff)).fetchall()
                for row in window_cache[key]:
                    title = titles.get(row['chat_id'], '')
                    local_start, local_end = excerpt_range(row['text'], focus, focus_weight, 520)
                    fragment = row['text'][local_start:local_end]
                    available = topic_words(fragment)
                    match = available & focus_topics
                    if len(match) < 2:
                        continue
                    title_support = min(3, len(topic_words(title) & subjects))
                    question_support = sum(min(weight.get(term, 1), 4) for term in subjects & available)
                    score = len(match) + min(question_support, 22)*0.27 + title_support + 3.5/(position+3)
                    scoped.append((score, row['chat_id'], row['node'], row['start']+local_start,
                                   row['start']+local_end, focus_topics, fragment))
        used_facets = []
        for _, chat, node, start, end, focus, text in sorted(scoped, key=lambda x: -x[0]):
            if text in seen or any(focus == previous for previous in used_facets):
                continue
            ref = source(db, chat, node, cutoff, start, end)
            if ref:
                found.append(ref)
                used_facets.append(focus)
                seen.add(text)
                if len(used_facets) == (3 if len(groups) == 1 else 1):
                    break
    return found


def direct_user_evidence(db, task, titles, weight, projects, groups, terms):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is None:
        return []
    cutoff = deadline(task.as_of)
    if not terms:
        return []
    query = 'text : (' + ' OR '.join(f'"{term}"' for term in terms) + ')'
    sql = '''SELECT m.chat_id,m.node,m.text,m.created,m.branch_position
        FROM context_user_search f JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
        WHERE context_user_search MATCH ? AND c.private=0 AND m.role='user'
        AND m.branch_position IS NOT NULL AND (? IS NULL OR m.created<=?)
        {scope} ORDER BY bm25(context_user_search,1,2.9), m.rowid LIMIT ?'''
    rows = db.execute(sql.format(scope=''), (query, cutoff, cutoff, 75)).fetchall()
    project_terms = topic_words(task.project or ' '.join(projects))
    memberships = set().union(*groups.values())
    best = {}
    seeds = []
    used_titles = set()

    def rank(ranking, focus, power):
        for index, row in enumerate(ranking):
            chat = row['chat_id']
            title = titles.get(chat, '')
            lexical = overlap(terms, row['text'], weight)
            name_match = len(project_terms & topic_words(title))
            score = power / (14 + index) + min(lexical, 38) * 0.036
            score += 0.38 * (title in projects) + 0.24 * (chat in memberships) + 0.18 * min(name_match, 3)
            score += min(len(CORRECTION.findall(row['text'])), 3) * 0.09
            key = (chat, row['node'])
            if key not in best or best[key][0] < score:
                best[key] = (score, row, focus)

    rank(rows, terms, 13)
    for chats in groups.values():
        if chats:
            where = 'AND m.chat_id IN (' + ','.join('?' for _ in chats) + ')'
            rank(db.execute(sql.format(scope=where), (query, cutoff, cutoff, *chats, 22)), terms, 11)
    facets = task_facets(task, terms)
    if len(facets) > 1:
        for focus in facets:
            facet_query = 'text : (' + ' OR '.join(f'"{term}"' for term in focus) + ')'
            rank(db.execute(sql.format(scope=''), (facet_query, cutoff, cutoff, 12)), focus, 12)
    for score, row, _ in sorted(best.values(), key=lambda item: -item[0]):
        title = titles.get(row['chat_id'], '')
        if title not in used_titles:
            seeds.append((score, row))
            used_titles.add(title)
        if len(seeds) == 6:
            break
    for seed_score, seed in seeds:
        adjacent = db.execute('''SELECT chat_id,node,text,created,branch_position FROM messages WHERE chat_id=?
            AND role='user' AND branch_position BETWEEN ? AND ? AND (? IS NULL OR created<=?)''',
                              (seed['chat_id'], seed['branch_position'] - 3, seed['branch_position'] + 5,
                               cutoff, cutoff)).fetchall()
        for row in adjacent:
            score = seed_score * 0.71 + min(overlap(terms, row['text'], weight), 30) * 0.024
            score += min(len(CORRECTION.findall(row['text'])), 3) * 0.14
            key = (row['chat_id'], row['node'])
            if key not in best or best[key][0] < score:
                best[key] = (score, row, terms)
    ordered = []
    alternatives = []
    seen_text = set()
    expanded = set()
    for score, row, focus in sorted(best.values(), key=lambda item: (-item[0], -(item[1]['created'] or 0), item[1]['node'])):
        body = row['text']
        start, end = excerpt_range(body, focus, weight)
        ref = source(db, row['chat_id'], row['node'], cutoff, start, end)
        if ref and ref['text'] not in seen_text:
            ordered.append((score, ref))
            seen_text.add(ref['text'])
            if (len(ordered) <= 8 and row['chat_id'] in memberships and len(body) >= 2600
                    and (row['chat_id'], row['node']) not in expanded and CONSTRAINTS.search(task.text)):
                # Long instructions often separate purpose and restrictions. Return a second
                # original span when that part addresses the current task.
                expanded.add((row['chat_id'], row['node']))
                ranges = []
                if start >= 500 and overlap(terms, body[:1000], weight) >= 10:
                    ranges.append((0, 1000, 0.94))
                snippets = []
                for match in RESTRICTION.finditer(body):
                    left = max(0, match.start() - 140)
                    right = min(len(body), left + 490)
                    if max(left, start) < min(right, end):
                        continue
                    section = body[left:right]
                    importance = overlap(REQUIREMENTS, section, {}) + len(RESTRICTION.findall(section))
                    importance += min(overlap(terms, section, weight), 24) * 0.2
                    snippets.append((importance, left, right))
                if snippets:
                    _, left, right = max(snippets, key=lambda item: item[0])
                    if left >= 1000 or not ranges:
                        ranges.append((left, right, 0.9))
                for left, right, priority in ranges:
                    alternate = source(db, row['chat_id'], row['node'], cutoff, left, right)
                    if alternate and alternate['text'] not in seen_text:
                        alternatives.append((score * priority, alternate))
                        seen_text.add(alternate['text'])
        if len(ordered) == 26:
            break
    return sorted(ordered + alternatives, key=lambda item: -item[0])


def comparison_evidence(db, subjects, cutoff, weights, shared=''):
    """Rank each side independently using local semantic and lexical evidence."""
    from local_semantic import search

    views = []
    for subject in subjects:
        cues = [cue for pattern, cue in COMPARISON_QUERY_CUES if re.search(pattern, subject, re.I)]
        queries = [(subject, 0.82)]
        if shared:
            queries.append((f'{subject}. {shared[:260]}', 1.0))
        if cues:
            queries.append((f'{subject}. {". ".join(cues)}', 1.16))
        views.append(queries)
    try:
        semantic = search(db, [query for queries in views for query, _ in queries], cutoff, limit=80)
    except (ImportError, OSError, ValueError, RuntimeError):
        semantic = None
    if semantic is None:
        semantic = [[] for queries in views for _ in queries]
    has_fts = db.execute("SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is not None

    def rows_for(predicate, parameters):
        return db.execute(f'''SELECT m.rowid,m.chat_id,m.node,m.text,c.title FROM messages m
            JOIN chats c ON c.id=m.chat_id WHERE m.role='user' AND c.private=0
            AND m.branch_position IS NOT NULL AND (? IS NULL OR m.created<=?) AND {predicate}''',
                          (cutoff, cutoff, *parameters))

    def lexical(query, count):
        return [row[0] for row in db.execute('''SELECT f.rowid FROM context_user_search f
            JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
            WHERE context_user_search MATCH ? AND m.role='user' AND c.private=0 AND m.branch_position IS NOT NULL
            AND (? IS NULL OR m.created<=?) ORDER BY bm25(context_user_search,1,1.5),f.rowid LIMIT ?''',
                                             (query, cutoff, cutoff, count))] if query and has_fts else []

    branches = []
    ranked_views = iter(semantic)
    for subject, queries in zip(subjects, views, strict=True):
        fused = defaultdict(float)
        best_score = defaultdict(float)
        for _, weight in queries:
            for rank, (rowid, start, end, score) in enumerate(next(ranked_views)):
                key = rowid, start, end
                fused[key] += weight / (8 + rank)
                best_score[key] = max(best_score[key], score)
        terms = [word for word in distinct_terms(subject, 18) if word not in GENERIC and len(word) > 2]
        query = ' OR '.join(f'"{word}"' for word in terms)
        sparse_rank = {rowid: rank for rank, rowid in enumerate(lexical(query, 18))}
        phrase_matches = []
        for pattern, groups in COMPARISON_EVIDENCE_CUES:
            if not re.search(pattern, subject, re.I):
                continue
            query = 'text : (' + ' AND '.join('(' + ' OR '.join(f'"{phrase}"' for phrase in group) + ')'
                                             for group in groups) + ')'
            phrase_terms = distinct_terms(' '.join(phrase for group in groups for phrase in group))
            phrase_matches.extend((rowid, rank, phrase_terms, groups) for rank, rowid in enumerate(lexical(query, 8)))
        ids = sorted(set(sparse_rank) | {rowid for rowid, _, _ in fused} | {rowid for rowid, _, _, _ in phrase_matches})
        if not ids:
            branches.append([])
            continue
        records = {row['rowid']: row for row in rows_for(
            'm.rowid IN (' + ','.join('?' for _ in ids) + ')', ids)}
        ranked = []
        for (rowid, start, end), score in fused.items():
            row = records.get(rowid)
            if not row:
                continue
            excerpt = row['text'][start:end]
            support = overlap(terms, excerpt + ' ' + row['title'], weights)
            combined = score + 0.60 * best_score[rowid, start, end] + 0.004 * min(support, 15)
            if rowid in sparse_rank:
                combined += 0.13 / (3 + sparse_rank[rowid])
            ranked.append((combined, row, start, end))
        # Lexical evidence must remain usable with no encoder installed.
        for rowid, rank in sparse_rank.items():
            row = records.get(rowid)
            if not row:
                continue
            left, right = excerpt_range(row['text'], terms, weights, 720)
            hits = set(terms) & set(words(row['text'][left:right] + ' ' + row['title']))
            if hits:
                ranked.append((0.37 + 0.20/(1+rank) + 0.07*min(5,len(hits)),row,left,right))
        for rowid, rank, phrase_terms, groups in phrase_matches:
            row = records.get(rowid)
            if row:
                body = row['text']
                triggers = '|'.join(r'\W+'.join(map(re.escape, WORDS.findall(phrase))) for phrase in groups[0])
                windows = []
                for match in re.finditer(r'\b(?:' + triggers + r')\b', body, re.I):
                    left = max(0, match.start() - 125)
                    split = body.rfind(' ', max(0, left - 20), left)
                    if split >= 0:
                        left = split + 1
                    right = min(len(body), left + 720)
                    snippet = body[left:right]
                    normalized = ' ' + ' '.join(WORDS.findall(snippet.casefold())) + ' '
                    # Cues in each group run from most precise to broadest.
                    specificity = [next((len(group)-i for i, phrase in enumerate(group)
                                         if f' {phrase} ' in normalized), 0) for group in groups]
                    windows.append((sum(bool(x) for x in specificity), sum(specificity),
                                    overlap(terms, snippet, weights), left, right))
                if not windows:
                    left, right = excerpt_range(body, phrase_terms, {term: 1.8 for term in phrase_terms}, 720)
                    windows = [(0, 0, 0, left, right)]
                coverage, _, _, start, end = max(windows, key=lambda item: item[:3])
                ranked.append((0.53 + 0.31 / (1 + rank) + 0.027 * coverage, row, start, end))
        selected = []
        seen_messages = defaultdict(list)
        seen_text = set()
        for _, row, start, end in sorted(ranked, key=lambda item: -item[0]):
            key = row['chat_id'], row['node']
            spans = seen_messages[key]
            if len(spans) >= 2 or any(min(end, right) - max(start, left) > 0.6 * min(end-start, right-left)
                                      for left, right in spans):
                continue
            ref = source(db, *key, cutoff, start, end)
            if ref and ref['text'] not in seen_text:
                selected.append(ref)
                spans.append((start, end))
                seen_text.add(ref['text'])
                if len(selected) == 4:
                    break
        branches.append(selected)
    return branches


def later_user_updates(db, direct, projects, cutoff, terms, weight, order_intent=False):
    """Retrieve short edits from the same active thread, even when the edit has no query keywords."""
    seeds = {}
    for score, ref in direct:
        if ref['title'] in projects:
            original = db.execute('SELECT branch_position FROM messages WHERE chat_id=? AND node=?',
                                  (ref['chat_id'], ref['node'])).fetchone()
            if original is not None:
                seeds.setdefault(ref['chat_id'], (original[0], score))
    output = []
    focus = topic_words(' '.join(terms))
    for chat, (anchor_position, anchor_score) in list(seeds.items())[:4]:
        rows = db.execute('''SELECT node,text,branch_position FROM messages WHERE chat_id=? AND role='user'
            AND branch_position>? AND (? IS NULL OR created<=?) AND length(text) BETWEEN 12 AND 880
            ORDER BY branch_position DESC LIMIT 24''', (chat, anchor_position, cutoff, cutoff)).fetchall()
        for row in rows:
            sequencing = order_intent and ORDER_CHANGE.search(row['text'])
            if not (sequencing or FOLLOW_UP.search(row['text'])):
                continue
            topical = sum(weight.get(term, 1.0) for term in focus & topic_words(row['text']))
            gap = row['branch_position'] - anchor_position
            if not topical and gap > 6 and not re.match(r'^\s*(?:actually|instead|change|replace)\b', row['text'], re.I):
                continue
            ref = source(db, chat, row['node'], cutoff)
            if ref:
                score = anchor_score + min(topical, 18) * 0.08 + 1.5 * bool(sequencing)
                output.append((score, gap, ref))
    output.sort(key=lambda entry: (-entry[0], -entry[1]))
    return [ref for _, _, ref in output[:4]]


def stated_sequence(db, task, titles, groups, terms, weight, cutoff):
    """Find explicit prerequisites in related chats, including changes made in a follow-up chat."""
    if not groups or not terms or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is None:
        return None
    project_terms = topic_words(task.project + ' ' + ' '.join(groups))
    task_topics = topic_words(' '.join(terms))
    actions = set()
    for match in re.finditer(r'\bbefore\b([^,.?!\n]{1,110})', task.text, re.I):
        actions.update(topic_words(match[1]))
    chats = set().union(*groups.values())
    query = 'text : (' + ' OR '.join(f'"{phrase}"' for phrase in ORDER_PHRASES) + ')'
    query += ' AND (' + ' OR '.join(f'"{term}"' for term in terms) + ')'
    matches = []
    for row in db.execute('''SELECT m.chat_id,m.node,m.text,m.created FROM context_user_search f
        JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
        WHERE context_user_search MATCH ? AND m.role='user' AND m.branch_position IS NOT NULL AND c.private=0
        AND (? IS NULL OR m.created<=?) ORDER BY bm25(context_user_search,1,2),m.rowid LIMIT 130''',
                          (query, cutoff, cutoff)):
        title_terms = topic_words(titles.get(row['chat_id'], ''))
        in_project = row['chat_id'] in chats
        title_hits = title_terms & task_topics
        if not in_project and (len(title_hits) < 2 or not title_terms & project_terms):
            continue
        directives = list(ORDER_CHANGE.finditer(row['text']))
        if not directives:
            continue
        def action_match(directive):
            phrase = re.split(r'[,.;?!\n]', row['text'][directive.end():directive.end()+100], 1)[0]
            return len(actions & topic_words(phrase))

        directive = max(directives, key=action_match)
        start = max(0, directive.start() - 120)
        end = min(len(row['text']), start + 740)
        relevancy = overlap(terms, row['text'][start:end], weight)
        if relevancy < 2:
            continue
        score = min(relevancy, 23) + 13 * action_match(directive) + 2 * len(title_hits) + 3 * in_project
        matches.append((score, row['created'] or 0, row, start, end))
    if not matches:
        return None
    newest = max(item[1] for item in matches)
    _, _, row, start, end = max(matches, key=lambda item: (item[0] - min((newest - item[1]) / 86_400, 12), item[1]))
    return source(db, row['chat_id'], row['node'], cutoff, start, end)


def source(db, chat, node, cutoff, start=None, end=None, quote=None):
    row = db.execute('''SELECT m.text,m.role,m.created,c.title FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE m.chat_id=? AND m.node=? AND c.private=0 AND m.branch_position IS NOT NULL''',
                     (chat, node)).fetchone()
    if row is None or (cutoff is not None and (row['created'] is None or row['created'] > cutoff)):
        return None
    if quote is not None:
        start = row['text'].find(quote)
        if start < 0:
            return None
        end = start + len(quote)
    start = 0 if start is None else start
    end = min(len(row['text']), end if end is not None else start + 1200)
    body = clean(row['text'][start:end]).strip()
    if not body:
        return None
    title = clean(project_name(row['title']))
    if chat.startswith('codex:'):
        title = ' '.join(title.split())[:170]
    return {'id': f'{chat}/{node}/{start}', 'chat_id': chat, 'node': node, 'offset': start,
            'role': row['role'], 'date': date_of(row['created']), 'timestamp': timestamp_of(row['created']),
            'title': title, 'text': body, **citation_details(db, chat, node)}


def focused_instruction(db, phrases, cue, cutoff, chats=None, *, complete_checklist=False, context_terms=()):
    """Find an original user instruction with the requested concepts and keep the nearby wording."""
    if (chats is not None and not chats) or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is None:
        return None
    query = 'text : (' + ' AND '.join('(' + ' OR '.join(f'"{phrase}"' for phrase in group) + ')'
                                    for group in phrases) + ')'
    scope = 'AND m.chat_id IN (' + ','.join('?' for _ in chats) + ')' if chats else ''
    rows = db.execute(f'''SELECT m.chat_id,m.node,m.text,c.title FROM context_user_search f
        JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
        WHERE context_user_search MATCH ? AND m.role='user' AND c.private=0 AND m.branch_position IS NOT NULL
        AND (? IS NULL OR m.created<=?) {scope}
        ORDER BY bm25(context_user_search,1,0),m.rowid LIMIT 24''',
                      (query, cutoff, cutoff, *(sorted(chats) if chats else ())))
    topical = set(context_terms)
    best = None
    for rank, row in enumerate(rows):
        text = row['text']
        windows = []
        for marker in cue.finditer(text):
            start = max(0, marker.start() - 145)
            boundary = max(text.rfind('\n', start, marker.start()), text.rfind('. ', start, marker.start()))
            if boundary >= start:
                start = boundary + (2 if text[boundary:boundary+2] == '. ' else 1)
            end = min(len(text), max(start + 390, marker.end() + 215))
            if complete_checklist and end < len(text):
                tail_end = min(len(text), max(end, start + 640))
                tail = text[end:tail_end]
                heading = re.search(r'\n[ \t]*#{1,6}[ \t]', tail)
                if heading:
                    end += heading.start()
                elif tail_end == len(text):
                    end = tail_end
                elif '\n' in tail:
                    end += tail.rfind('\n')
            fragment = ' '.join(HYPHENS.sub('-', text[start:end]).casefold().split())
            coverage = sum(any(phrase in fragment for phrase in group) for group in phrases)
            preference = next((len(phrases[0])-index for index, phrase in enumerate(phrases[0])
                               if phrase in fragment), 0)
            windows.append((preference, coverage, start, end))
        if windows:
            _, _, start, end = max(windows, key=lambda item: (item[0], item[1], -item[2]))
            if not topical:
                return source(db, row['chat_id'], row['node'], cutoff, start, end)
            local = topic_words(text[start:end])
            coverage = (3 * len(topical & local) + 2 * len(topical & topic_words(row['title']))
                        + 0.5 * len(topical & topic_words(text)))
            score = coverage + 2 / (rank + 3)
            if best is None or score > best[0]:
                best = (score, row['chat_id'], row['node'], start, end)
    return source(db, best[1], best[2], cutoff, *best[3:]) if best else None


def required_archive_evidence(db, task, groups, direct, cutoff):
    """Search the original user index independently for each requested evidence requirement."""
    from evidence_requirements import REQUIREMENTS

    focus, separate = task_focus(task.text)
    if separate and len(distinct_terms(task.text, 25)) > 24 and len(distinct_terms(focus, 8)) >= 8:
        question = ' '.join(focus.split())
    else:
        question = ' '.join(task.text.split())
    requested = [entry for entry in REQUIREMENTS if re.search(entry[0].replace('(?=.*', r'\A(?=.*'), question, re.I)]
    if not requested or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is None:
        return
    terms = topic_words(question + ' ' + task.project) - CHECKLIST_GENERIC
    task_words = words(task.project + ' ' + question)
    pairs = set(zip(task_words, task_words[1:]))
    nearby = {(ref['chat_id'], ref['node']) for _, ref in direct[:12]}
    likely_chats = set().union(*groups.values())
    for _, label, phrases, pattern, *block_extent in requested:
        query = 'text : (' + ' OR '.join(f'"{phrase}"' for phrase in phrases) + ')'
        cue = re.compile(pattern, re.I)
        normalized_phrases = [' '.join(WORDS.findall(phrase.casefold())) for phrase in phrases]
        rows = db.execute('''SELECT m.chat_id,m.node,m.text,c.title,m.created,c.updated FROM context_user_search f
            JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
            WHERE context_user_search MATCH ? AND m.role='user' AND c.private=0
            AND m.branch_position IS NOT NULL AND (? IS NULL OR m.created<=?)
            ORDER BY bm25(context_user_search,1,0),m.rowid LIMIT 72''', (query, cutoff, cutoff))
        candidates = []
        for rank, row in enumerate(rows):
            text = row['text']
            matches = list(cue.finditer(text))
            if not matches:
                continue
            title = project_name(row['title'])
            name_words = words(title)
            exact_name = len(pairs.intersection(zip(name_words, name_words[1:])))
            key = row['chat_id'], row['node']
            base = (3.0 * min(exact_name, 3) + 0.8 * len(terms & topic_words(title))
                    + 0.12 * min(11, len(terms & topic_words(text)))
                    + 0.9 * (key in nearby) + 0.65 * (key[0] in likely_chats) + 2.6 / (3 + rank))
            for marker in matches:
                left = max(0, marker.start() - 95)
                end = min(len(text), marker.end() + 110)
                boundary = max(text.rfind('\n', left, marker.start()), text.rfind('. ', left, marker.start()))
                if boundary >= left:
                    left = boundary + (2 if text[boundary:boundary+2] == '. ' else 1)
                elif left and text[left - 1].isalnum() and text[left].isalnum():
                    gap = text.rfind(' ', max(0, left - 20), left)
                    if gap >= 0:
                        left = gap + 1
                tail = re.search(r'[.!?](?=\s|$)|\r?\n', text[marker.end():end])
                if tail:
                    end = marker.end() + tail.end()
                # Keep nearby instructions together when multiple cues concern the same local block.
                if block_extent:
                    start = max(0, marker.start() - 170)
                    stop = min(len(text), marker.end() + 220)
                    block = text[start:stop]
                    nearby_cues = [m for m in cue.finditer(block)]
                    if len(nearby_cues) > 1:
                        first, last = start + nearby_cues[0].start(), start + nearby_cues[-1].end()
                        line = text.rfind('\n', start, first)
                        previous_line = text.rfind('\n', start, line) if line >= 0 else -1
                        if previous_line >= 0 and re.match(r'\s*[-*•]\s+', text[previous_line+1:line]):
                            line = previous_line
                        left = min(left, max(start, line + 1))
                        line_end = text.find('\n', last, stop)
                        end = max(end, line_end if line_end >= 0 else stop)
                normalized = ' '.join(WORDS.findall(text[left:end].casefold()))
                phrase_rank = next((len(phrases)-i for i, phrase in enumerate(normalized_phrases)
                                    if phrase in normalized), 0)
                score = base + 0.54 * len(terms & topic_words(text[left:end])) + 0.68 * phrase_rank
                context = (WORDS.findall(text[max(0, marker.start()-170):marker.start()].casefold())[-10:]
                           + WORDS.findall(marker[0].casefold())
                           + WORDS.findall(text[marker.end():marker.end()+170].casefold())[:10])
                candidates.append((score, key, left, end, context, topic_words(title),
                                   (row['created'] or 0, row['updated'] or 0)))
        if candidates:
            candidates = [item for item in candidates if item[1][0] in likely_chats or (terms & item[5]) or len(terms & set(item[4])) >= 2]
            if not candidates:
                continue
            best = max(candidates, key=lambda item: item[0])
            # Mirrored or revised chats can carry identical wording. Prefer the latest eligible
            # copy only when both the local context and the source topic still agree.
            equivalents = [option for option in candidates
                           if option[4] == best[4] and len(option[4]) >= 10
                           and 2 * len(option[5] & best[5]) >= len(option[5] | best[5])]
            _, key, left, end, *_ = max(equivalents or [best], key=lambda item: (item[6], item[0]))
            if ref := source(db, *key, cutoff, left, end):
                yield label, ref


def writing_requirements(db, task, cutoff, preferred_chats=()):
    """Find exact writing targets for the artifacts named in each part of the request."""
    requested = [detail for detail in WRITING_DETAILS if detail[1].search(task.text)]
    if not requested or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='context_user_search'").fetchone() is None:
        return
    clauses = re.split(r'\s+and\s+|[?\n]+|(?<=[.!])\s+', task.text, flags=re.I)
    artifacts = []
    for clause in clauses:
        matches = [(match, names) for names, pattern in ARTIFACT_PATTERNS if (match := pattern.search(clause))]
        for match, names in sorted(matches, key=lambda item: (item[0].start(), -len(item[0].group()))):
            if match.group().casefold() == 'prompt' and match.start() and clause[match.start()-1] == '-':
                continue
            hints = topic_words(clause) - topic_words(' '.join(names))
            artifacts.append((clause, match.group().casefold(), names, hints))
            break
    used, emitted = set(), set()
    for criterion, request, phrases, marker in requested:
        scopes = [item for item in artifacts if request.search(item[0])] or artifacts
        for _, artifact, aliases, hints in scopes[:3]:
            for _, other, _, other_hints in artifacts:
                if other == artifact and len(hints & other_hints) >= 1:
                    hints |= other_hints
            signature = (criterion, artifact, frozenset(hints))
            if signature in used:
                continue
            used.add(signature)
            requirements = ' OR '.join(f'"{phrase}"' for phrase in phrases)
            subjects = ' OR '.join(f'"{name}"' for name in aliases)
            query = f'text : ({requirements}) AND (title : ({subjects}) OR text : ({subjects}))'
            rows = db.execute('''SELECT m.chat_id,m.node,m.text,c.title FROM context_user_search f
                JOIN messages m ON m.rowid=f.rowid JOIN chats c ON c.id=m.chat_id
                WHERE context_user_search MATCH ? AND m.role='user' AND c.private=0
                AND m.branch_position IS NOT NULL AND (? IS NULL OR m.created<=?)
                ORDER BY bm25(context_user_search,1,1),m.rowid LIMIT 80''', (query, cutoff, cutoff))
            options = []
            for rank, row in enumerate(rows):
                body = row['text']
                name = project_name(row['title'])
                title_words = topic_words(name)
                title_artifact = any(set(words(alias)) <= set(words(name)) for alias in aliases)
                for found in marker.finditer(body):
                    start, end = max(0, found.start() - 100), min(len(body), found.end() + 155)
                    snippet = body[start:end]
                    local_words = topic_words(snippet)
                    local_artifact = any(set(words(alias)) <= set(words(snippet)) for alias in aliases)
                    if not title_artifact and not local_artifact:
                        continue
                    score = (4 * title_artifact + 2 * local_artifact + 4 * len(hints & title_words)
                             + 1.5 * (row['chat_id'] in preferred_chats)
                             + 0.7 * len(hints & local_words) + 3 / (4 + rank))
                    start = next((match.start() + start for match in re.finditer(r'\b\w', snippet)), start)
                    options.append((score, row, start, end))
            if options:
                _, row, start, end = max(options, key=lambda item: item[0])
                identity = (criterion, row['chat_id'], row['node'], start)
                if identity not in emitted and (ref := source(db, row['chat_id'], row['node'], cutoff, start, end)):
                    emitted.add(identity)
                    yield f'{criterion} for {artifact}', ref


def ledger_sources(db, row, cutoff):
    if cutoff is not None and (row['observed_at'] is None or row['observed_at'] > cutoff):
        return []
    return [ref for item in json.loads(row['evidence'])
            if (ref := source(db, item['chat_id'], item['node'], cutoff, quote=item['quote']))]


def ledger_rows(db, cutoff=None):
    return db.execute('''SELECT l.* FROM ledger l JOIN chats c ON c.id=l.chat_id WHERE c.private=0
        AND (l.status IN ('candidate','confirmed') OR (? IS NOT NULL AND l.status='superseded' AND EXISTS (
            SELECT 1 FROM ledger replacement WHERE replacement.supersedes=l.id AND replacement.observed_at>?
        )))''', (cutoff, cutoff)).fetchall()


def scoped_memory_matches(task, records, titles, groups, direct_chats, terms):
    """Rank scoped ledger claims on both their wording and the cited user's wording."""
    if not groups or not records:
        return []
    names = set(words(task.project or ' '.join(groups)))
    keywords = [term for term in terms if len(term) > 2 and term not in GENERIC and term not in names]
    if len(keywords) < 2:
        return []
    named_entities = set()
    for token in WORDS.finditer(task.text):
        prefix = task.text[:token.start()].rstrip()
        term = token[0].casefold()
        if prefix and prefix[-1] not in '.!?' and token[0][0].isupper() and term in keywords:
            named_entities.add(term)
    scopes = set().union(*groups.values())
    candidates = [row for row in records.values() if row['chat_id'] in scopes or row['chat_id'] in direct_chats]
    if not candidates:
        return []
    facets = [[term for term in facet if term in keywords] for facet in task_facets(task, terms, minimum_terms=2)]
    queries = [keywords, *(facet for facet in facets if 2 <= len(facet) < len(keywords))]
    scores, coverage = defaultdict(float), Counter()
    with closing(sqlite3.connect(':memory:')) as search:
        search.execute('''CREATE VIRTUAL TABLE claim_search USING fts5(
            scope, statement, title, evidence, tokenize='porter unicode61 remove_diacritics 2')''')
        search.executemany('INSERT INTO claim_search(rowid,scope,statement,title,evidence) VALUES (?,?,?,?,?)',
            ((index, row['scope'], row['statement'], titles.get(row['chat_id'], ''),
              '\n'.join(item['quote'] for item in json.loads(row['evidence'])
                        if not task.as_of and item.get('role') == 'user' and item.get('chat_id') in titles))
             for index, row in enumerate(candidates, 1)))
        for position, query in enumerate(queries):
            match = ' OR '.join(f'"{term}"' for term in query)
            focused = False
            if position and len(query) == 2:
                conjunction = ' AND '.join(f'"{term}"' for term in query)
                if search.execute('SELECT 1 FROM claim_search WHERE claim_search MATCH ? LIMIT 1', (conjunction,)).fetchone():
                    match, focused = conjunction, True
            matches = search.execute('''SELECT rowid FROM claim_search WHERE claim_search MATCH ?
                ORDER BY bm25(claim_search,2,2,0.4,1),rowid LIMIT 12''', (match,))
            for rank, (index,) in enumerate(matches):
                scores[index] += (1.0 if position == 0 else 0.64 if focused else 0.36) / (8 + rank)
        for term in keywords:
            match = '{scope statement evidence} : "' + term + '"'
            hits = search.execute('SELECT rowid FROM claim_search WHERE claim_search MATCH ?', (match,)).fetchall()
            is_specific_name = term in named_entities and len(hits)*6 <= len(candidates)
            for (index,) in hits:
                if index in scores:
                    coverage[index] += 1
                    if is_specific_name:
                        scores[index] += 0.09
    return [candidates[index-1] for index in sorted(scores, key=lambda i: (-scores[i], -coverage[i], i))
            if coverage[index] >= 2][:10]


def missing_passage_detail(db, terms, refs, cutoff):
    """Look in already relevant originals for a requested concept omitted from their excerpts."""
    keywords = {term for term in terms if len(term) > 3 and term not in GENERIC}
    if not keywords:
        return None
    by_message = defaultdict(list)
    for ref in refs:
        if ref['role'] == 'user':
            by_message[(ref['chat_id'], ref['node'])].append(ref)
    quoted = set().union(*(set(words(ref['text'])) for ref in refs if ref['role'] == 'user'))
    missing = keywords - quoted
    if not missing:
        return None
    candidates = []
    for (chat, node), parts in list(by_message.items())[:10]:
        row = db.execute('''SELECT m.text FROM messages m JOIN chats c ON c.id=m.chat_id
            WHERE m.chat_id=? AND m.node=? AND m.role='user' AND m.branch_position IS NOT NULL
            AND c.private=0 AND (? IS NULL OR m.created<=?)''', (chat, node, cutoff, cutoff)).fetchone()
        if row is None or len(row['text']) < 950:
            continue
        body = row['text']
        frequencies = Counter(words(body))
        for token in WORDS.finditer(body):
            if token[0].casefold() not in missing:
                continue
            position = token.start()
            if any(ref['offset'] <= position < ref['offset'] + len(ref['text']) for ref in parts):
                continue
            start = max(0, position - 145)
            boundary = max(body.rfind('\n', start, position), body.rfind('. ', start, position))
            if boundary >= start:
                start = boundary + (2 if body[boundary:boundary+2] == '. ' else 1)
            next_boundary = re.search(r'\.(?=\s|$)|[!?\n]', body[token.end():token.end()+245])
            end = token.end() + next_boundary.end() if next_boundary else min(len(body), start + 390)
            fragment = body[start:end]
            found = set(words(fragment))
            unique = found & missing
            explicit = bool(QUALIFICATION.search(fragment) or ORDER_CHANGE.search(fragment))
            if not unique or (len(found & keywords) < 2 and not explicit):
                continue
            distance = min(min(abs(ref['offset'] - position), abs(ref['offset'] + len(ref['text']) - position))
                           for ref in parts)
            score = (sum(3 / math.sqrt(max(1, frequencies[term])) for term in unique)
                     + min(3, len(found & keywords)) + 4 * explicit + 3 / (1 + distance/120))
            candidates.append((score, chat, node, start, end))
    if candidates:
        _, chat, node, start, end = max(candidates, key=lambda item: item[0])
        return source(db, chat, node, cutoff, start, end)
    return None


def source_windows(body):
    """Yield short original spans, including windows across a section boundary."""
    limits = list(spans(body, size=440))
    yield from limits
    for (_, boundary), (_, right) in zip(limits, limits[1:]):
        start = max(0, boundary - 210)
        gap = re.search(r'\s+', body[start:start+40])
        if gap:
            start += gap.end()
        end = min(right, boundary + 210)
        cut = body.rfind(' ', boundary, end)
        yield start, cut if cut > boundary else end
    pos = 0
    previous_start = None
    for separator in re.finditer(r'(?<=[.!?])\s+|\r?\n+|(?:\\\s+){2,}', body):
        end = separator.start()
        if 55 <= end - pos <= 440:
            yield pos, end
        if previous_start is not None and end - pos >= 28 and 70 <= end - previous_start <= 315:
            yield previous_start, end
        previous_start = pos if end - pos >= 28 else None
        pos = separator.end()
    if 55 <= len(body) - pos <= 440:
        yield pos, len(body)
    if previous_start is not None and len(body) - pos >= 28 and 70 <= len(body) - previous_start <= 315:
        yield previous_start, len(body)


def focused_source_excerpts(db, task, terms, refs, ranked, claim_matches, records, scope, cutoff):
    """Find original excerpts for different parts of a question within relevant source messages."""
    scope_words = set(words(task.project))
    boilerplate = {'about', 'actual', 'asked', 'based', 'brief', 'explain', 'give', 'keep', 'original',
                   'previously', 'should', 'those', 'want', 'wanted', 'what', 'which'}
    question = task.text[:task.text.rfind('?')+1] if '?' in task.text else task.text
    state_requested = re.search(r'\b(?:what|which)\s+(?:initial\s+|current\s+)?state\b', question, re.I)
    question_words = set(words(question))
    keywords = [term for term in terms if len(term) >= 3 and term in question_words and term not in GENERIC
                and term not in scope_words and term not in boilerplate]
    if len(keywords) < 2:
        return
    keys = {}
    shown = defaultdict(list)
    shown_limits = defaultdict(list)
    for ref in refs:
        if ref['role'] != 'user':
            continue
        key = ref['chat_id'], ref['node']
        shown[key].append(ref['text'])
        shown_limits[key].append((ref['offset'], ref['offset']+len(ref['text'])))
        if not scope or key[0] in scope:
            keys[key] = None
    for claim in claim_matches:
        for quote in json.loads(claim['evidence']):
            if quote.get('role') == 'user' and (not scope or quote['chat_id'] in scope):
                keys.setdefault((quote['chat_id'], quote['node']), None)
    for _, row, _ in ranked[:36]:
        if not scope or row['chat_id'] in scope:
            for node, _, _ in json.loads(row['sources']):
                keys.setdefault((row['chat_id'], node), None)
    bodies = {}
    for key in list(keys)[:42]:
        row = db.execute('''SELECT m.text,c.title FROM messages m JOIN chats c ON c.id=m.chat_id
            WHERE m.chat_id=? AND m.node=? AND m.role='user' AND m.branch_position IS NOT NULL
            AND c.private=0 AND (? IS NULL OR m.created<=?)''', (*key, cutoff, cutoff)).fetchone()
        if row:
            bodies[key] = row['text'], project_name(row['title'])
    if not bodies:
        return

    spans_by_key = {}
    active_chats = {chat for chat, _ in bodies}
    rank_ids = {row['id'] for row in claim_matches}
    for claim in records.values():
        if claim['chat_id'] not in active_chats and claim['id'] not in rank_ids:
            continue
        for item in json.loads(claim['evidence']):
            key = (item.get('chat_id'), item.get('node'))
            if key not in bodies or item.get('role') != 'user':
                continue
            quote = item['quote']
            body, _ = bodies[key]
            start = body.find(quote)
            if start < 0 or not 25 <= len(quote) <= 440:
                continue
            descriptor = claim['scope'] + ' ' + claim['statement']
            span = (*key, start, start+len(quote))
            if span not in spans_by_key or overlap(keywords, descriptor, {}) > overlap(keywords, spans_by_key[span], {}):
                spans_by_key[span] = descriptor

    for key, (body, _) in bodies.items():
        for start, end in source_windows(body):
            if end - start >= 35:
                spans_by_key.setdefault((*key, start, end), '')
    candidates = []
    used_text = set()
    for (chat, node, start, end), descriptor in spans_by_key.items():
        body, title = bodies[(chat, node)]
        text = body[start:end].strip()
        if not text or text in used_text or any(text in prior for prior in shown[(chat, node)]):
            continue
        candidates.append((chat, node, start, end, text, descriptor, title))
        used_text.add(text)
    if not candidates:
        return

    prior = [set(words(ref['text'])) for ref in refs if ref['role'] == 'user']
    covered = set().union(*prior)
    queries = [(keywords, 1.0)]
    contrast_phrases = []
    queries.extend(([word for word in facet if word in keywords], 0.64)
                   for facet in task_facets(task, terms, minimum_terms=2))
    for clause in re.split(r'[?\n]|(?<=[.!])\s+', question):
        contrast = re.search(r'\b(?:distinguish|separate|differentiate)\b.*?\bfrom\b\s+(.+)$', clause, re.I)
        if contrast:
            contrast_terms = [word for word in distinct_terms(contrast[1]) if word in keywords]
            queries.append((contrast_terms, 1.0))
            if len(contrast_terms) >= 2:
                contrast_phrases.append(' '.join(contrast_terms[-2:]))
    for cue, alternatives in (
        (r'\bhow (?:hard|difficult|challenging)\b', ('difficulty', 'complexity', 'complex', 'challenging', 'demanding')),
        (r'\b(?:assess|evaluat|judg)\w*.{0,20}\bindividually\b', ('each', 'risk', 'failure', 'criterion', 'tradeoffs')),
        (r'\bwhat state\b', ('state', 'ready', 'empty', 'pending', 'draft', 'submitted')),
    ):
        if re.search(cue, question, re.I):
            queries.append((alternatives, 0.86))
    queries = {tuple(query):weight for query,weight in reversed(queries) if len(query) >= 2}
    expanded_terms = set().union(*(set(query) for query in queries))
    scores, focused, body_hits, task_hits = defaultdict(float), defaultdict(float), Counter(), Counter()
    name_hits, phrase_hits = set(), set()
    names = set()
    for token in WORDS.finditer(question):
        term = token[0].casefold()
        if term in keywords and token[0][0].isupper():
            prefix = question[:token.start()].rstrip()
            if prefix and prefix[-1] not in '.!?':
                names.add(term)
    with closing(sqlite3.connect(':memory:')) as search:
        search.execute("CREATE VIRTUAL TABLE excerpt_search USING fts5(body, claim, title, tokenize='porter unicode61 remove_diacritics 2')")
        search.executemany('INSERT INTO excerpt_search(rowid,body,claim,title) VALUES (?,?,?,?)',
                           ((i, row[4], row[5], row[6]) for i, row in enumerate(candidates, 1)))
        for query, weight in queries.items():
            match = ' OR '.join(f'"{term}"' for term in query)
            results = search.execute('''SELECT rowid FROM excerpt_search WHERE excerpt_search MATCH ?
                ORDER BY bm25(excerpt_search,2.8,1.25,0.24),rowid LIMIT 35''', (match,))
            for rank, (index,) in enumerate(results):
                scores[index] += weight / (7+rank)
                if weight >= 0.86 and query != tuple(keywords):
                    focused[index] = max(focused[index], 0.16 / (rank+1))
        for term in expanded_terms:
            for (index,) in search.execute('SELECT rowid FROM excerpt_search WHERE excerpt_search MATCH ?', ('body : "'+term+'"',)):
                if index in scores:
                    body_hits[index] += 1
                    task_hits[index] += term in keywords
        for name in names:
            matches = [row[0] for row in search.execute('SELECT rowid FROM excerpt_search WHERE excerpt_search MATCH ?',
                                                       ('body : "'+name+'"',))]
            if len(matches)*5 <= len(candidates):
                name_hits.update(matches)
        for phrase in contrast_phrases:
            phrase_hits.update(index for (index,) in search.execute(
                'SELECT rowid FROM excerpt_search WHERE excerpt_search MATCH ?', ('body : "'+phrase+'"',)))

    ranked_windows = []
    for index, rank in scores.items():
        chat, node, start, end, text, descriptor, _ = candidates[index-1]
        matching = set(words(text)) & set(keywords)
        if not descriptor and (body_hits[index] < 2 or not task_hits[index]):
            continue
        distinct = matching - covered
        new_pair = len(matching) >= 2 and not any(matching <= old for old in prior)
        qualified = bool(QUALIFICATION.search(text) or re.search(r"\b(currently|did not|don[’']t have|not yet)\b", text, re.I))
        nearby = (max((1 / (1 + max(left-end, start-right, 0)/170)
                       for left, right in shown_limits[chat,node]
                       if min(end,right)-max(start,left) < 0.45*(end-start)), default=0.0)
                  if state_requested else 0.0)
        score = (rank + focused[index] + 0.021 * min(3, len(distinct)) + 0.026 * new_pair
                 + 0.076 * bool(descriptor) + 0.023 * qualified + 0.047 * bool(shown[chat, node])
                 + 0.16 * (index in name_hits) + 0.20 * (index in phrase_hits) + 0.085 * nearby)
        score /= (len(text) + 280)**0.66
        ranked_windows.append((score, index, chat, node, start, end))
    selected = defaultdict(list)
    for _, _, chat, node, start, end in sorted(ranked_windows, key=lambda item: (-item[0], item[1])):
        if any(min(end, hi) - max(start, lo) >= 0.70 * min(end-start, hi-lo)
               for lo, hi in selected[(chat, node)]):
            continue
        ref = source(db, chat, node, cutoff, start, end)
        if ref:
            selected[(chat, node)].append((start,end))
            yield ref
            if sum(len(prior) for prior in selected.values()) >= 18:
                break


def rank_profile_evidence(cards, terms):
    """Match unnamed advice requests against both profile claims and their original proof."""
    topical = [term for term in terms if len(term) > 2 and term not in GENERIC]
    scores, coverage = defaultdict(float), Counter()
    if not topical or not cards:
        return []
    with closing(sqlite3.connect(':memory:')) as search:
        search.execute('''CREATE VIRTUAL TABLE profile_search USING fts5(
            scope, statement, evidence, tokenize='porter unicode61 remove_diacritics 2')''')
        search.executemany('INSERT INTO profile_search(rowid,scope,statement,evidence) VALUES (?,?,?,?)',
                           ((index, card['scope'], card['statement'], '\n'.join(ref['text'] for ref in refs))
                            for index, (_, card, refs) in enumerate(cards, 1)))
        for term in topical:
            hits = search.execute('''SELECT rowid,-bm25(profile_search,1.4,1.2,1.0) FROM profile_search
                WHERE profile_search MATCH ?''', (f'"{term}"',)).fetchall()
            if len(cards) >= 6 and len(hits)*2 > len(cards):
                continue
            for index, score in hits:
                scores[index] += score
                coverage[index] += 1
    ranked = sorted((index for index in scores if coverage[index] >= 2),
                    key=lambda index: (-scores[index], -coverage[index], index))
    return [(scores[index], *cards[index-1][1:]) for index in ranked]


def use_profile(db, records, task, weight, terms, coaching=False, match_evidence=False, include_all=False):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='context_profiles'").fetchone() is None:
        return []
    row = db.execute("SELECT cards FROM context_profiles WHERE name='working-profile'").fetchone()
    if row is None:
        return []
    cutoff = deadline(task.as_of)
    scope_terms = topic_words(' '.join(terms))
    wants_patterns = coaching or PERSONAL_INTENT.search(task.text)
    ranked = []
    for card in json.loads(row[0]):
        scope_hits = scope_terms & topic_words(card['scope'])
        statement_hits = scope_terms & topic_words(card['statement'])
        if not (include_all or match_evidence or scope_hits or len(statement_hits) >= (2 if wants_patterns else 3)
                or (wants_patterns and card['scope'] == 'general work')):
            continue
        parents = [records[key] for key in card['evidence_ids'] if key in records]
        # A revised, superseded or restricted source invalidates its derived profile card.
        if len(parents) != len(card['evidence_ids']):
            continue
        verified = [ledger_sources(db, parent, cutoff) for parent in parents]
        if any(not refs for refs in verified):
            continue
        refs = {ref['text']: ref for group in verified for ref in group if ref['role'] == 'user'}
        independent = {}
        messages = set()
        for ref in sorted(refs.values(), key=lambda ref: -overlap(terms, ref['text'], weight)):
            if ref['chat_id'] not in independent and ref['node'] not in messages:
                independent[ref['chat_id']] = ref
                messages.add(ref['node'])
        if len(independent) < 2:
            continue
        relevance = overlap(terms, card['scope'] + ' ' + card['statement'], weight)
        relevance += 2 * len(scope_hits)
        value = {'scope': clean(card['scope']), 'statement': clean(card['statement']),
                 'status': 'inferred_from_multiple_chats'}
        ranked.append((relevance, value, list(independent.values())[:2]))
    if match_evidence and not include_all:
        return rank_profile_evidence(ranked, terms)
    return sorted(ranked, key=lambda item: -item[0])


class Pack:
    def __init__(self, task, projects, snapshot, mode):
        self.limit = task.max_chars
        self.value = {'instructions': USAGE, 'archive_through': snapshot, 'as_of': task.as_of or None,
                      'retrieval': mode, 'project_matches': [clean(name) for name in projects],
                      'profile': [], 'project_timeline': [], 'working_memory': [], 'archive_evidence': [], 'sources': []}

    def add(self, section, entry, refs, ceiling=None):
        if not refs:
            return False
        sources = self.value['sources']
        previous_size = len(sources)
        links = []
        for ref in refs:
            existing = self.citation_for(ref)
            if existing is None:
                existing = {**ref, 'id': f'S{len(sources) + 1}'}
                sources.append(existing)
            links.append(existing['id'])
        self.value[section].append({**entry, 'evidence': list(dict.fromkeys(links))})
        if len(json_text(self.value)) > (ceiling if ceiling is not None else self.limit):
            self.value[section].pop()
            del sources[previous_size:]
            return False
        return True

    def citation_for(self, ref):
        return next((item for item in self.value['sources']
                     if item['chat_id'] == ref['chat_id'] and item['node'] == ref['node']
                     and item['offset'] <= ref['offset']
                     and item['text'].startswith(ref['text'], ref['offset'] - item['offset'])), None)

    def compact_sources(self, db, cutoff):
        """Coalesce overlapping excerpts of one original without dropping quoted text."""
        by_message = defaultdict(list)
        sources = self.value['sources']
        for index, ref in enumerate(sources):
            by_message[(ref['chat_id'], ref['node'], ref['role'])].append((index, ref))
        retired, replacements = {}, {}
        for (chat, node, role), copies in by_message.items():
            if len(copies) < 2:
                continue
            original = db.execute('''SELECT m.text FROM messages m JOIN chats c ON c.id=m.chat_id
                WHERE m.chat_id=? AND m.node=? AND m.role=? AND m.branch_position IS NOT NULL AND c.private=0
                AND (? IS NULL OR m.created<=?)''', (chat, node, role, cutoff, cutoff)).fetchone()
            if original is None:
                continue
            body = original[0]
            intervals = []
            for index, ref in copies:
                start = ref['offset']
                gap = body[start:start+64]
                start += len(gap) - len(gap.lstrip())
                if body.startswith(ref['text'], start):
                    intervals.append((start, start + len(ref['text']), [index]))
            joined = []
            for start, end, indices in sorted(intervals):
                if joined and start < joined[-1][1] and max(end, joined[-1][1]) - joined[-1][0] <= max(
                    720, *(len(sources[index]['text']) for index in joined[-1][2] + indices)
                ):
                    prior_start, prior_end, prior_indices = joined.pop()
                    joined.append((prior_start, max(prior_end, end), prior_indices + indices))
                else:
                    joined.append((start, end, indices))
            for start, end, indices in joined:
                if len(indices) < 2 or clean(body[start:end]) != body[start:end]:
                    continue
                first = min(indices)
                replacements[first] = {**sources[first], 'offset': start, 'text': body[start:end]}
                retired.update({index: first for index in indices if index != first})
        if not retired:
            return
        kept = [index for index in range(len(sources)) if index not in retired]
        new_ids = {index: f'S{serial}' for serial, index in enumerate(kept, 1)}
        remap = {ref['id']: new_ids[retired.get(index, index)] for index, ref in enumerate(sources)}
        self.value['sources'] = [{**replacements.get(index, sources[index]), 'id': new_ids[index]} for index in kept]
        for section in ('profile', 'project_timeline', 'working_memory', 'archive_evidence'):
            for row in self.value[section]:
                row['evidence'] = list(dict.fromkeys(remap[key] for key in row['evidence']))

    def extend_excerpt(self, db, ref, cutoff, entry):
        """Add an overlapping qualification without a second copy of source metadata."""
        sources = self.value['sources']
        end = ref['offset'] + len(ref['text'])
        for index, existing in enumerate(sources):
            if (ref['chat_id'], ref['node'], ref['role']) != (existing['chat_id'], existing['node'], existing['role']):
                continue
            existing_end = existing['offset'] + len(existing['text'])
            if min(end, existing_end) - max(ref['offset'], existing['offset']) < 15:
                continue
            start, stop = min(ref['offset'], existing['offset']), max(end, existing_end)
            if stop - start > len(existing['text']) + 320:
                continue
            expanded = source(db, ref['chat_id'], ref['node'], cutoff, start, stop)
            if not expanded or ref['text'] not in expanded['text'] or existing['text'] not in expanded['text']:
                continue
            sources[index] = {**expanded, 'id': existing['id']}
            self.value['archive_evidence'].append({**entry, 'evidence': [existing['id']]})
            if len(json_text(self.value)) <= self.limit:
                return True
            self.value['archive_evidence'].pop()
            sources[index] = existing
        return False

    def shorten_narration(self, db, terms, weights, cutoff):
        """Make room for original user evidence by shortening long assistant history excerpts."""
        structured = {tag for section in ('profile', 'project_timeline', 'working_memory')
                      for row in self.value[section] for tag in row['evidence']}
        sources = self.value['sources']
        long_excerpts = sorted((i for i, ref in enumerate(sources) if ref['role'] == 'assistant'
                                and ref['id'] not in structured and len(ref['text']) > 980),
                               key=lambda i: -len(sources[i]['text']))
        for index in long_excerpts[:2]:
            ref = sources[index]
            start, end = excerpt_range(ref['text'], terms, weights, 680)
            shorter = source(db, ref['chat_id'], ref['node'], cutoff, quote=ref['text'][start:end].strip())
            if shorter:
                sources[index] = {**shorter, 'id': ref['id']}
                if self.limit - len(json_text(self.value)) >= 1100:
                    break

    def retain_adjacent_qualifiers(self, db, cutoff):
        """Keep a nearby condition that qualifies a selected original excerpt."""
        selected = {tag for row in self.value['archive_evidence'] if row.get('selection') == 'requested_excerpt'
                    for tag in row['evidence']}
        sources = self.value['sources']
        for index, ref in enumerate(sources):
            if ref['id'] not in selected or ref['role'] != 'user' or not ref['text'].endswith(('.', '!', '?')):
                continue
            original = db.execute('''SELECT m.text FROM messages m JOIN chats c ON c.id=m.chat_id
                WHERE m.chat_id=? AND m.node=? AND m.role='user' AND m.branch_position IS NOT NULL AND c.private=0
                AND (? IS NULL OR m.created<=?)''', (ref['chat_id'], ref['node'], cutoff, cutoff)).fetchone()
            if original is None or not original[0].startswith(ref['text'], ref['offset']):
                continue
            end = ref['offset'] + len(ref['text'])
            next_sentence = re.match(r'\s+[^.!?\n]{20,210}[.!?](?=\s|$)', original[0][end:end+220])
            if not next_sentence or not re.search(r'\b(should not|must not|only if|unless|rather than|instead of|'
                                                  r'do not|not yet|cannot|required)\b', next_sentence[0], re.I):
                continue
            extended = source(db, ref['chat_id'], ref['node'], cutoff, ref['offset'], end + next_sentence.end())
            if not extended or not extended['text'].startswith(ref['text']):
                continue
            sources[index] = {**extended, 'id': ref['id']}
            if len(json_text(self.value)) > self.limit:
                sources[index] = ref

    def retain_metric_scope(self, db, cutoff):
        """Keep the work or population that an already quoted count describes."""
        sources = self.value['sources']
        for index, ref in enumerate(sources):
            if ref['role'] != 'user' or not COUNTED_ITEMS.search(ref['text'][:190]):
                continue
            original = db.execute('''SELECT m.text FROM messages m JOIN chats c ON c.id=m.chat_id
                WHERE m.chat_id=? AND m.node=? AND m.role='user' AND m.branch_position IS NOT NULL
                AND c.private=0 AND (? IS NULL OR m.created<=?)''',
                                  (ref['chat_id'], ref['node'], cutoff, cutoff)).fetchone()
            start = ref['offset']
            if original is None or not original[0].startswith(ref['text'], start):
                continue
            body = original[0]
            prefix = body[max(0, start - 200):start]
            previous = re.search(r'(?:^|(?<=[.!?])\s+|\n[ \t]*)(?P<scope>[^.!?\r\n]{25,175}[.!?])[ \t]+$', prefix)
            if not previous or not METRIC_PURPOSE.search(previous['scope']):
                continue
            prefix_start = start - len(prefix)
            if prefix_start and previous.start('scope') == 0:
                continue
            left = prefix_start + previous.start('scope')
            expanded = source(db, ref['chat_id'], ref['node'], cutoff, left, start + len(ref['text']))
            if not expanded or not expanded['text'].endswith(ref['text']):
                continue
            sources[index] = {**expanded, 'id': ref['id']}
            if len(json_text(self.value)) > self.limit:
                sources[index] = ref


def context_for_task(db, task, query_vector=None, raw_only=False):
    return archive_context(db, task, query_vector, raw_only)


def archive_context(db, task, query_vector=None, raw_only=False):
    cutoff = deadline(task.as_of)
    reserve = 0 if raw_only else min(SUPPLEMENTAL_CONTEXT_CHARS, max(0, task.max_chars - CORE_CONTEXT_CHARS))
    core_limit = task.max_chars - reserve
    titles, weights, projects = catalog(db, task, focused=not raw_only)
    snapshot = date_of(db.execute('''SELECT max(m.created) FROM messages m JOIN chats c ON c.id=m.chat_id
        WHERE c.private=0 AND m.role='user' AND m.branch_position IS NOT NULL
        AND m.created BETWEEN 0 AND 4102444800 AND (? IS NULL OR m.created<=?)''',(cutoff,cutoff)).fetchone()[0])
    mode = 'query_embedding' if query_vector is not None else 'offline'
    terms = distinct_terms(task.project + ' ' + task.text) if raw_only else task_terms(task)
    targets, groups, memberships = [], {}, {}
    coaching = unnamed_coaching = False
    subjects, shared_comparison = (), ''
    if not raw_only:
        from project_history import match_projects, project_records, timeline_evidence
        if task.project:
            targets = match_projects(db, task.project, 1, cutoff=cutoff)
        advice = bool(COACHING_INTENT.search(task.text))
        named = match_projects(db, task.text, 3, cutoff=cutoff, named_only=True, allow_alias=advice)
        if not task.project:
            subjects, shared_comparison = comparison_parts(task.text)
            if len(named) >= 2 and len(subjects) < 3:
                subjects, shared_comparison = (), ''
        targets = list({row['id']: row for row in targets + named}.values())[:3]
        coaching = bool(advice and
                        (len(targets) > 1 or len(projects) > 1 or PERSONAL_INTENT.search(task.text)
                         or 'across' in terms))
        unnamed_coaching = coaching and not (task.project or targets)
        if not targets and projects:
            targets = match_projects(db, projects[0], 1, cutoff=cutoff)
        memberships = {row['name']: project_records(db, row['id'], cutoff) for row in targets}
        groups = {name: set(records.values()) for name, records in memberships.items()}
        for project in projects:
            if len(groups) == 3 or (coaching and len(targets) > 1):
                break
            chats = {chat for chat, title in titles.items() if title == project}
            if not any(chats and chats <= other for other in groups.values()):
                groups[project] = chats
    pack = Pack(task, list(groups) or projects, snapshot, mode)
    pack.limit = core_limit
    if coaching:
        pack.value['coaching'] = COACHING_GUIDANCE
    checklist = not raw_only and CHECKLIST_INTENT.search(task.text) and CHECKLIST_GATE.search(task.text)
    if checklist:
        pack.value['instructions'] += CHECKLIST_GUIDANCE
    seen = set()
    if not raw_only:
        broad = coaching or bool(PERSONAL_INTENT.search(task.text))
        direct = direct_user_evidence(db, task, titles, weights, projects, groups, terms)
        chosen = Counter()
        def add_original(ref, selection, ceiling, criterion=None):
            signature = (ref['role'], ref['text'])
            entry = {'project': ref['title'], 'selection': selection}
            if criterion:
                entry['criterion'] = criterion
            if (criterion or signature not in seen) and pack.add('archive_evidence', entry, [ref], ceiling=ceiling):
                if signature not in seen:
                    chosen[ref['title']] += 1
                seen.add(signature)
                return True
            return False

        if subjects and (sides := comparison_evidence(db, subjects, cutoff, weights, shared_comparison)) and any(sides):
            if not named:
                pack.value['project_matches'] = []
            pack.value['instructions'] += (' Treat each described subject independently. Give its source context, '
                                           'the requested deliverable or decision, and any material constraint. '
                                           'State any missing evidence or tentative match for its own subject.')
            if len(subjects) >= 3:
                pack.value['instructions'] += (' Keep each requested version separate from later suggestions. '
                                               'Attribute approval to the user only when the cited record establishes it. '
                                               'State approval and workflow order only where the source specifies their order.')
            if re.search(r'hold off|before I choose|go.no.go', shared_comparison, re.I):
                pack.value['instructions'] += (' For each identified risk, give a small proposed test and the '
                                               'evidence that would justify holding off.')
            if re.search(r'\bbuilders?\b|hand(?:ing)? over', shared_comparison, re.I):
                pack.value['instructions'] += (' For each builder, state any inputs the user wanted to guide '
                                               'the work, including their own requirements and requested examples.')
            if re.search(r'handoff rules|what did I mean by simple|how were those supposed to work', shared_comparison, re.I):
                pack.value['instructions'] += (' State relevant conditions on the order of steps and specific steps '
                                               'the user asked to omit when the sources describe them.')
            if re.search(r'avoid implying|outside.{0,25}scope|should.{0,20}avoid', shared_comparison, re.I):
                pack.value['instructions'] += (' Where the cited source explicitly excludes a purpose or assignment, '
                                               'state that exclusion alongside the intended purpose.')
            used = set()
            for rank in range(max(map(len, sides))):
                for subject, side in zip(subjects, sides, strict=True):
                    if rank >= len(side):
                        continue
                    ref = side[rank]
                    key = ref['chat_id'], ref['node'], ref['offset']
                    if key not in used and add_original(ref, 'comparison_subject', int(core_limit * 0.70), subject):
                        used.add(key)

        scoped_chats = set().union(*groups.values()) if groups else None
        for label, ref in required_archive_evidence(db, task, groups, direct, cutoff):
            measurement_basis = label == 'Measurement criteria'
            if pack.citation_for(ref) and not measurement_basis:
                continue
            if pack.add('archive_evidence', {'project': ref['title'], 'selection': 'evidence_requirement',
                                            'criterion': label}, [ref], ceiling=int(core_limit * 0.36)):
                seen.add((ref['role'], ref['text']))
                if measurement_basis:
                    pack.value['instructions'] += (' When reporting the measured result, state the denominator and '
                                                   'the original inclusion and exclusion criteria explicitly.')
        preferred_chats = set().union(*(groups[name] for name in memberships)) if task.project else ()
        for label, ref in writing_requirements(db, task, cutoff, preferred_chats):
            add_original(ref, 'artifact_requirement', int(core_limit * 0.26), label)
        if checklist and groups:
            ref = focused_instruction(db, (CHECKLIST_CRITERIA,), CHECKLIST_CRITERIA_CUE, cutoff,
                                      chats=next(iter(groups.values())), complete_checklist=True)
            focus = topic_words(task.text) - topic_words(task.project) - CHECKLIST_GENERIC
            if ref and (ref['title'].casefold() == task.project.casefold()
                        or focus & topic_words(ref['title'] + ' ' + ref['text'])):
                add_original(ref, 'acceptance_checklist', int(core_limit * 0.22))
        decision_order = DECISION_ORDER.search(task.text)
        role_navigation = ROLE_NAVIGATION.search(task.text)
        role_comparison = ROLE_COMPARISON.search(task.text) and (role_navigation or ROLE_SCOPE_QUESTION.search(task.text))
        if decision_order or role_comparison:
            related = scoped_chats or {ref['chat_id'] for _, ref in direct[:8]}
            if decision_order:
                ref = focused_instruction(db, (('rank', 'ranking', 'ranked', 'weighted judgment', 'shortlist'),),
                                          DECISION_CUE, cutoff, chats=related, complete_checklist=True)
                if ref and add_original(ref, 'decision_order', int(core_limit * 0.23), 'Ordering and justification'):
                    pack.value['instructions'] += (' When the source calls for an ordered decision, include the '
                                                   'ranking step and its rationale alongside individual assessments.')
            if role_comparison:
                role_focus = topic_words(task.text) - CHECKLIST_GENERIC - {'role', 'audience', 'permission', 'among'}
                if role_navigation:
                    ref = focused_instruction(db, (('role switcher', 'role switching', 'switch between'),),
                                              ROLE_NAVIGATION_CUE, cutoff, chats=related, context_terms=role_focus)
                    if ref:
                        add_original(ref, 'role_navigation', int(core_limit * 0.26))
                ref = focused_instruction(db, (('roles', 'role switcher', 'role switching', 'calendar'), ROLE_QUALIFIERS),
                                          ROLE_QUALIFIER_CUE, cutoff, chats=related, context_terms=role_focus)
                if ref:
                    ceiling = int(core_limit * 0.34)
                    if add_original(ref, 'role_requirement', ceiling, 'Role-specific scope'):
                        questions = [match[0] for match in OPEN_ROLE_QUESTION.finditer(ref['text'])]
                        questions.sort(key=lambda question: not ROLE_QUALIFIER_CUE.search(question))
                        if questions and pack.add('archive_evidence', {
                            'project': ref['title'], 'selection': 'open_role_question', 'questions': questions[:2],
                        }, [ref], ceiling=ceiling):
                            pack.value['instructions'] += (' Include each original open access question listed in '
                                                           'the evidence as its own verification item.')
        def add_details():
            detail_groups = groups if coaching or not targets else {row['name']: groups[row['name']] for row in targets}
            detail_ceiling = int(core_limit * (0.38 if coaching else 0.44))
            for ref in requested_details(db, task, detail_groups, titles, terms, weights, cutoff,
                                         allow_facets=broad):
                if pack.citation_for(ref) is None:
                    add_original(ref, 'requested_detail', detail_ceiling)

        if coaching:
            add_details()
        update_titles = list(set(projects) | {ref['title'] for _, ref in direct[:8]
                                             if any(ref['chat_id'] in chats for chats in groups.values())})
        order_intent = bool(ORDER_INTENT.search(task.text))
        if order_intent and (ref := stated_sequence(db, task, titles, groups, terms, weights, cutoff)):
            add_original(ref, 'stated_sequence', int(core_limit * (0.41 if coaching else 0.19)))
        for ref in later_user_updates(db, direct, update_titles, cutoff, terms, weights, order_intent):
            if (ref['role'], ref['text']) in seen:
                continue
            if pack.add('archive_evidence', {'project': ref['title'], 'selection': 'later_user_update'}, [ref],
                        ceiling=int(core_limit * (0.43 if coaching else 0.23))):
                seen.add((ref['role'], ref['text']))
        if not coaching:
            add_details()
        if groups:
            covered = set()
            for position, chats in enumerate(groups.values()):
                exact = {chat for chat in chats if titles.get(chat, '').casefold() == task.project.casefold()}
                scoped = [(score, ref) for score, ref in direct if ref['chat_id'] in chats]
                scoped.sort(key=lambda item: item[1]['chat_id'] not in exact)
                remaining = 2 if position == 0 and len(groups) == 1 and task.project else 1
                for score, ref in scoped:
                    if score < 0.68 or ref['node'] in covered:
                        continue
                    if add_original(ref, 'user_message', int(core_limit * (0.45 if coaching else 0.49))):
                        covered.add(ref['node'])
                        remaining -= 1
                    if not remaining:
                        break
        for _, ref in direct:
            if chosen[ref['title']] >= (2 if len(groups) > 1 else 3):
                continue
            add_original(ref, 'user_message', int(core_limit * (0.47 if coaching else 0.53)))
            if sum(chosen.values()) >= 5:
                break
        records = {row['id']: row for row in ledger_rows(db, cutoff)}
        profile_terms = terms
        if coaching and targets and not unnamed_coaching:
            names = set(words(' '.join(row['name'] for row in targets)))
            profile_terms = [term for term in terms if term not in names]

        def add_profile(fraction):
            ceiling = min(int(core_limit * fraction), len(json_text(pack.value)) + 1900)
            for score, card, refs in use_profile(db, records, task, weights, profile_terms, coaching=coaching,
                                                 match_evidence=unnamed_coaching):
                if (broad or (cutoff is None and score >= 11.0)) and pack.add('profile', card, refs, ceiling=ceiling):
                    if len(pack.value['profile']) == 2:
                        break

        if unnamed_coaching:
            add_profile(0.69)
        relevant = []
        anchors = topic_words(task.project or ' '.join(projects))
        direct_chats = {ref['chat_id'] for ref in pack.value['sources']}
        members = set().union(*groups.values())
        for row in records.values():
            topic = overlap(terms, row['scope'], weights)
            text = overlap(terms, row['statement'], weights)
            project_match = titles.get(row['chat_id']) in projects
            grounded = anchors & topic_words(row['scope'] + ' ' + row['statement'] + ' ' + titles.get(row['chat_id'], ''))
            in_evidence = row['chat_id'] in direct_chats
            member = row['chat_id'] in members
            if not (project_match or member or grounded or in_evidence or (broad and topic >= 6)):
                continue
            if not topic and not text and not project_match:
                continue
            score = (topic * 1.5 + text + 3 * project_match + 2 * member + 3 * len(grounded) + 2 * in_evidence
                     + 5 * (row['status'] == 'confirmed'))
            if row['kind'] in ('correction', 'feedback'):
                score += 1.2
            relevant.append((score, row))
        keys = set()
        memory_ceiling = min(int(core_limit * 0.73), len(json_text(pack.value)) + 2400)
        relevant.sort(key=lambda item: (-item[0], -(item[1]['observed_at'] or 0), item[1]['id']))

        def add_memory(row, ceiling, project=None, require_new=False):
            quote_key = tuple(words(row['statement']))
            if quote_key in keys:
                return False
            refs = ledger_sources(db, row, cutoff)
            if require_new:
                refs = [ref for ref in refs if ref['role'] == 'user'][:3]
                if not refs or all(pack.citation_for(ref) for ref in refs):
                    return False
            elif project:
                # Prefer the user's actual explanation for advice about a named project.
                refs = [ref for ref in refs if ref['role'] == 'user'][:2]
            if row['kind'] != 'project_status' and not any(ref['role'] == 'user' for ref in refs):
                return False
            entry = {'kind': row['kind'], 'scope': clean(row['scope']), 'statement': clean(row['statement']),
                     'status': 'historical_record' if row['status'] == 'superseded' else row['status'],
                     'observed': date_of(row['observed_at']), 'record_id': row['id']}
            if project:
                entry['project'] = clean(project)
            if pack.add('working_memory', entry, refs, ceiling=ceiling):
                keys.add(quote_key)
                return True
            return False

        if coaching and len(groups) > 1:
            starting_size = len(json_text(pack.value))
            share = max(0, (memory_ceiling - starting_size) // len(groups))
            for index, (name, chats) in enumerate(groups.items(), 1):
                project_members = memberships.get(name)
                for _, row in relevant:
                    if (row['id'] in project_members if project_members is not None else row['chat_id'] in chats):
                        if add_memory(row, starting_size + share * index, name):
                            break
        for _, row in relevant[:42]:
            add_memory(row, memory_ceiling)
            if len(pack.value['working_memory']) >= 8:
                break
        if not unnamed_coaching:
            add_profile(0.86 if coaching else 0.81)
        timeline_budget = min(int(core_limit * (0.86 if coaching else 0.82)), len(json_text(pack.value)) + 1550)
        for target in targets:
            for item, refs in timeline_evidence(db, target, cutoff, terms, limit=3, include_ledger=False):
                if pack.add('project_timeline', item, refs, ceiling=timeline_budget):
                    break
    ranked = ranked_passages(db, task, titles, weights, projects, query_vector, raw_only, terms)
    per_chat = Counter()
    included = []
    for _, row, title in ranked:
        chat = row['chat_id']
        if per_chat[chat] >= 3:
            continue
        spans = json.loads(row['sources'])
        refs = []
        for node, start, end in spans:
            if (ref := source(db, chat, node, cutoff, start, end)) is not None:
                signature = (ref['role'], ref['text'])
                if signature not in seen:
                    refs.append(ref)
        refs.sort(key=lambda item: (item['role'] != 'user' and not raw_only,
                                    -overlap(terms, item['text'], weights), item['role'] != 'user'))
        for ref in refs:
            # Attach passages as source excerpts with exact message locators, one at a time.
            if not raw_only and pack.citation_for(ref):
                continue
            if pack.add('archive_evidence', {'project': clean(title)}, [ref]):
                per_chat[chat] += 1
                seen.add((ref['role'], ref['text']))
                included.append(row)
            if per_chat[chat] >= 3 or len(included) >= 13:
                break
        if len(included) >= 13 or len(json_text(pack.value)) >= core_limit - 400:
            break
    if not raw_only:
        pack.limit = task.max_chars
        reader_context_count = len(pack.value['working_memory'])
        if task.max_chars - len(json_text(pack.value)) >= 380:
            detail = missing_passage_detail(db, terms, pack.value['sources'], cutoff)
            matched = 0
            prior_claims = scoped_memory_matches(task, records, titles, groups, direct_chats, terms)
            for row in prior_claims:
                if row['kind'] != 'project_status' and add_memory(row, task.max_chars, require_new=True):
                    matched += 1
                if matched == 2:
                    break
            if detail and not pack.citation_for(detail):
                add_original(detail, 'complementary_excerpt', task.max_chars)

        # Retain every source chosen by the established reader. Supplemental ledger claims can
        # cite the original wording directly without repeating the full paraphrased record.
        sources = {ref['id']: ref for ref in pack.value['sources']}
        supplemental = pack.value['working_memory'][reader_context_count:]
        for row in supplemental:
            pack.value['archive_evidence'].append({'project': sources[row['evidence'][0]]['title'],
                'selection': 'ledger_excerpt', 'criterion': row['scope'], 'evidence': row['evidence']})
        del pack.value['working_memory'][reader_context_count:]
        pack.compact_sources(db, cutoff)

        supplement_groups = {name: groups[name] for name in memberships} if task.project and memberships else groups
        supplement_scope = set().union(*supplement_groups.values()) if task.project and memberships else set()
        claim_matches = scoped_memory_matches(task, records, titles, supplement_groups,
                                              direct_chats if not supplement_scope else set(), terms)
        options = list(focused_source_excerpts(db, task, terms, pack.value['sources'], ranked,
                                              claim_matches, records, supplement_scope, cutoff))
        original_sources = list(pack.value['sources'])
        assistant_wording = re.search(r'\b(what did (?:you|the assistant) (?:say|write|recommend)|'
                                      r'exact wording of (?:your|the assistant)|quote (?:your|the assistant))\b', task.text, re.I)
        if options and not assistant_wording and task.max_chars - len(json_text(pack.value)) < 1100:
            pack.shorten_narration(db, terms, weights, cutoff)
        added = 0
        if task.max_chars - len(json_text(pack.value)) >= 190:
            for ref in options:
                if pack.citation_for(ref):
                    continue
                entry = {'project': ref['title'], 'selection': 'requested_excerpt'}
                if add_original(ref, 'requested_excerpt', task.max_chars) or pack.extend_excerpt(db, ref, cutoff, entry):
                    pack.compact_sources(db, cutoff)
                    added += 1
                    if added == 2:
                        break
        if not added:
            pack.value['sources'] = original_sources
        else:
            pack.retain_adjacent_qualifiers(db, cutoff)
        if QUANTITY_REQUEST.search(task.text):
            pack.retain_metric_scope(db, cutoff)
    return pack.value


def validate_profile_cards(db, cards):
    records = {row['id']: row for row in ledger_rows(db)}
    clean_cards = []
    for card in cards:
        evidence_ids = list(dict.fromkeys(card['evidence_ids']))[:6]
        if any(key not in records for key in evidence_ids):
            continue
        evidence = [ref for key in evidence_ids for ref in ledger_sources(db, records[key], None)
                    if ref['role'] == 'user']
        if any(len({ref[field] for ref in evidence}) < 2 for field in ('chat_id','node','text')):
            continue
        statement, scope = clean(card['statement']).strip(), clean(card['scope']).strip()
        if not statement or not scope:
            continue
        clean_cards.append({'statement': statement[:620], 'scope': scope[:100], 'evidence_ids': evidence_ids})
    return clean_cards


def save_profile(db, cards):
    clean_cards = validate_profile_cards(db, cards)
    if not clean_cards:
        raise ValueError('The profile has no cards with distinct user evidence across conversations.')
    db.executescript(SCHEMA)
    with db:
        db.execute('''INSERT INTO context_profiles(name,cards) VALUES ('working-profile',?)
            ON CONFLICT(name) DO UPDATE SET cards=excluded.cards,updated_at=CURRENT_TIMESTAMP''',
                   (json_text(clean_cards),))
    return len(clean_cards)
