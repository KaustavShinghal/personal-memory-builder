"""Compile a private, read-only directory of project evidence. No modifications to source DB."""
from collections import Counter
from datetime import date
import re
import time

import decision_index as di
from advice_history import read as advice_book
from development_profile import checked, fingerprint
from memory_inspection import Window
from task_context import date_of, deadline, json_text

SCHEMA = 'project-focus-1'
FILE = 'project-focus-v1.json'
STOP = set("""a about after again against ago all also am an and another any are around as at back be before
being best better between both by can change chat chats could current day did do does doing down each end
etc ever everything feel find first for from further get give go good got had has have help here hey hi how
i if im in into is it its just know last like little lot make many may me might more most much my need next
now of on one only or other our out over part past people please pls put question really recent regarding
right same say see should so some something still take tell ten than that the their them then there these
they thing things think this those through time to today too up us use used using very want was we well were
what when where which while who why will with work working would you your project projects context discussion
conversation result results look looking remember talking then actually going leave thanks friend overview
follow followup plan decision across earlier help done already progress update status latest happened
which especially specifically rather""".split())
TOKEN = re.compile(r"[^\W_]{2,35}", re.UNICODE)
UNSAFE = re.compile(r'(?i)https?://|[\\/]\w+[\\/]|[<>{}@]|[\w-]{34,}|\d{8,}|(?:api|secure) key|password|'
                    r'username|credentials?|passcode|token=|^\s*[>[\x60]|[A-Z]:\\|private key|(?:^|\n)\s*(?:system|developer):')
# A local Markdown link can supply the name of an artifact without indexing
# its path. Only short, independently screened, alphabetic package labels.
PACKAGE = re.compile(r'(?i)/([a-z]{2,16}(?:-[a-z]{2,16}){2,5})/(?:readme|skill|index|guide)\.(?:md|html)\b')
ACTION = re.compile(r"(?i)^(?:i|we) (?:left|kept|closed|opened|installed|saved|completed|removed|created|updated|"
                    r"tested|verified|checked|restored|restarted|paused|stopped|started)\b")
REVIEW_FIELDS = ('name','question','test','reconsider')
TYPES = {'goal','constraint','observation','attempt','choice','correction','feedback','agent_report','advice','estimate'}


def words(text):
    out=[]
    for token in TOKEN.findall(text.casefold()):
        if token in STOP or token.isdigit() or len(token)>27:
            continue
        if len(token)>5 and token.endswith('ies'):
            token=token[:-3]+'y'
        elif len(token)>4 and token.endswith('s') and not token.endswith(('ss','us','is')):
            token=token[:-1]
        out.append(token)
    return out


def signature(text, maximum=60):
    return list(dict.fromkeys(words(text)))[:maximum]


def fragments(row):
    """Adjacent safe sentences. Recheck the final span against the unsplit message before returning."""
    body=row['text']
    start=end=None
    for sent in re.finditer(r'\S[^\n]*?(?:[.!?](?=\s)|(?=\n|\Z))',body):
        a,b=sent.span()
        b=a+len(sent.group().rstrip())
        text=body[a:b]
        good=(6<=b-a<=510 and not UNSAFE.search(text) and di.passage(row,a,b,False))
        # An independent action clause may precede a second, restricted clause.
        # Never extend across the boundary or strip a negation or exception.
        if not good and row['role']=='assistant' and ACTION.match(text):
            prefix,sep,rest=text.partition(' and ')
            if (sep and 16<=len(prefix)<=240 and re.match(r"(?i)(?:i |we )?[a-z]{3,}ed\b",rest)
                    and not UNSAFE.search(prefix) and di.passage(row,a,a+len(prefix))):
                b=a+len(prefix)
                good=True
        if start is not None and (not good or b-start>410 or body[end:a].strip()):
            yield start,end
            start=None
        if good:
            if start is None:
                start=a
            end=b
    if start is not None:
        yield start,end


def clean_span(row,a,b):
    return di.valid(row) and not UNSAFE.search(row['text'][a:b]) and di.passage(row,a,b)


def check_review(db,spec,blocked):
    seen=set()
    keys=set()
    for card in spec['projects']:
        k=card['key']
        di.require(re.fullmatch('[a-z][a-z0-9_]{1,44}',k) and k not in keys,'Duplicate project key')
        keys.add(k)
        di.require(all(isinstance(card[x],str) and 4<=len(card[x])<=290 and not UNSAFE.search(card[x])
                       for x in REVIEW_FIELDS),'Invalid project text')
        di.require(1<=len(card['aliases'])<=16 and 1<=len(card['objectives'])<=12,'Supply aliases and goals')
        for alias in card['aliases']+card['objectives']:
            di.require(2<=len(alias)<=85 and words(alias) and not UNSAFE.search(alias),'Invalid cue')
        for alias in card['aliases']:
            name=' '.join(words(alias))
            di.require(name not in seen,'Ambiguous alias')
            seen.add(name)
        reviewed,expires=card['reviewed'],card['expires']
        di.require(date.fromisoformat(reviewed)<date.fromisoformat(expires) and
                   reviewed<=date_of(time.time()),'Invalid review date')
        events=card['events']
        di.require(2<=len(events)<=7 and any(e['stage'] in di.OWNER for e in events),'Require an owner observation')
        # A statement of the decisive distinction must identify its actual source
        # events. These are one-based within this immutable review.
        for note in card.get('distinctions',[]):
            di.require(8<=len(note['text'])<=190 and not UNSAFE.search(note['text']) and
                       1<=len(note['refs'])<=len(events) and
                       all(type(i) is int and 1<=i<=len(events) for i in note['refs']) and
                       all(words(k) and len(k)<=56 and not UNSAFE.search(k) for k in note['topics']),
                       'Invalid distinction or event reference')
        locations=set()
        for e in events:
            row=fetch(db,e['chat_id'],e['node'])
            loc=(e['chat_id'],e['node'],e['start'],e['end'])
            di.require(e['chat_id'] not in blocked and row and loc not in locations and
                       e['stage'] in TYPES and row['created']<=deadline(reviewed) and
                       clean_span(row,e['start'],e['end']) and checked(db,e,Window(),'all') and
                       di.point(row,e['start'],e['end'],e['stage'])==e,'Ineligible, stale or duplicate review citation')
            locations.add(loc)
    for card in spec['projects']:
        if 'specific_to' in card:
            di.require(any(parent['key']==card['specific_to'] and 'specific_to' not in parent
                           for parent in spec['projects']),'A narrower review requires a top-level project')
    for pair in spec.get('connections',[]):
        di.require(2<=len(set(pair['keys']))==len(pair['keys'])<=4 and set(pair['keys'])<=keys and
                   all(6<=len(pair[k])<=280 and not UNSAFE.search(pair[k]) for k in ('shared','difference')),
                   'A comparison needs separate reviews and a transfer limit')


def fetch(db,chat,node):
    fields,tables,where=di.bounds(db)
    return db.execute(f'SELECT {fields} FROM {tables} WHERE {where} AND m.chat_id=:chat AND m.node=:node',
                      dict(Window().parameters,scope='',chat=chat,node=node)).fetchone()


def directory(db,blocked):
    """Index intent and separate reply cues. A reply cannot nominate an ownerless thread."""
    stats=Counter()
    threads={}
    for row in di.stream(db):
        chat=row['chat_id']
        if row['role']=='assistant':
            stats['dated_assistant_turns']+=1
            if chat not in threads or not di.valid(row):
                continue
            # Keep title words from Markdown links while dropping their destinations.
            # These help find the conversation only. The reader returns exact safe spans.
            body=re.sub(r'\[([^\]\n]{1,90})\]\(https?://[^)\n]+\)',r'\1',row['text'][:1350])
            body=' '.join(s for s in di.DIVIDER.split(body) if not UNSAFE.search(s) and
                          6<=len(s)<=510 and di.passage({'text':s,'role':'assistant'},0,len(s),False))
            packages=[]
            for match in PACKAGE.finditer(row['text'][:1350]):
                label=match[1]
                if (len(label)<=30 and not UNSAFE.search(label) and
                        di.passage(row,match.start(1),match.end(1))):
                    packages.append(label)
            terms=signature(' '.join(packages+[body]),56)
            if terms:
                threads[chat][4].append([row['created'],terms])
                stats['reply_hints']+=1
            continue
        stats['dated_user_turns']+=1
        if chat in blocked or not di.valid(row):
            stats['withheld']+=1
            continue
        spans=list(fragments(row))
        terms=signature(' '.join(row['text'][a:b] for a,b in spans))
        if not spans:
            stats['no_passage']+=1
            continue
        if chat not in threads:
            label=row['title'] if row['origin']!='codex' else row['project']
            hint=signature(label,10) if len(label)<100 and not UNSAFE.search(label) else []
            threads[chat]=[row['origin'],row['family'],hint,[],[]]
        threads[chat][3].append([row['created'],row['node'],terms])
        stats['screened']+=1
    stats['threads']=len(threads)
    stats['families']=len({x[1] for x in threads.values()})
    return threads,dict(stats)


def compile_focus(db,spec,book=None):
    if book is None:
        book=advice_book(db)
    di.require(book and spec['schema']==SCHEMA and spec['reviewed_stamp']==book['stamp'],
               'Review the filtered archive and advice exclusions before compiling')
    blocked=set(book['exclusions'])|set(spec.get('exclude_chats',[]))
    check_review(db,spec,blocked)
    threads,stats=directory(db,blocked)
    return dict(schema=SCHEMA,stamp=book['stamp'],exclusion_digest=fingerprint(json_text(sorted(book['exclusions']))),
                directory=threads,census=stats,projects=spec['projects'],connections=spec.get('connections',[]),
                exclusions=sorted(blocked))
