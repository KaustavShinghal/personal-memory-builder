"""Surface candidate learning episodes. Direct user statements only, no durable trait inference."""
import re
from collections import defaultdict

from memory_inspection import MESSAGE_DATES, MESSAGE_FIELDS, MESSAGE_TIME, available, passage_frame
from task_context import words


SCOPE_FRICTION = re.compile(
    r"\b(?:(?:we|i)(?:['’]ve| have)? (?:over.?complicat\w*|spent too much time|"
    r"(?:wasted|lost) (?:so much |a lot of |too much )?time)|(?:it|this|that|things?|build|project|system) "
    r"(?:is|got|became|has become) (?:way |far |so |too )+(?:complex|complicated))\b",re.I)
RECURRING_PROBLEM = re.compile(
    r"\b(?:same (?:problem|error|mistake|issue) (?:again|keeps?|as before)|"
    r"still (?:doesn.t|does not|won.t|isn.t|not) (?:work\w*|fix\w*)|"
    r"why (?:does|is) (?:this|it)(?: problem)? keep|(?:keeps?|keep) (?:failing|crashing))\b",re.I)
RECOVERY = re.compile(
    r"\b(?:i|we)(?:['’]ve| have)? (?:lost|had to (?:redo|restart|rebuild|recreate)) "
    r"(?:all|everything|the (?:entire|whole)|my (?:work|project|progress))\b", re.I)
SMALL_TRIAL = re.compile(
    r"\b(?:small (?:pilot|trial|experiment|test)|pilot (?:first|to see)|before (?:scaling|we (?:scale|roll|spend))|"
    r"(?:once|if) (?:it|that|this) works.{0,55}(?:then|more|rest|bulk|later)|"
    r"test(?:ing)? (?:it |this |with |on )?(?:first|a (?:single|few|small)|just|only))\b",re.I|re.S)
TOPICS = (
    ('Scope and time',SCOPE_FRICTION,
     'Check whether the next feature is needed to test the central assumption. A complex task or an unclear handoff can also explain delay.',
     'Before another build cycle, name one user action, a way to observe it, and what to defer until it succeeds.'),
    ('A problem returned',RECURRING_PROBLEM,
     'Check whether a previous check matched the real workflow. A recurring tool failure does not establish a personal mistake.',
     'Reproduce the original failure in the user’s environment and check the same case after the fix.'),
    ('Work had to be repeated',RECOVERY,
     'Check whether the old work was restorable. A platform limit or a change of direction can also explain a restart.',
     'Test restoring a small checkpoint before relying on it for the next substantial run.'),
)
# A prompt being quoted, a form question or a pasted task is weak evidence of who had an experience.
WRAPPER=re.compile(r"^\s*(?:[#<>{]|PLEASE IMPLEMENT|you are |act as |your (?:latest |previous )?response|"
                   r"(?:this|here) (?:is|was) (?:a|the) (?:prompt|transcript|conversation))",re.I)
SENSITIVE=re.compile(r"\b(?:clinical|medical|diagnos\w+|medicines?|patient|hospital|illness|passport|father|mother|brother|"
                     r"passwords?|keys?|credentials?|bank details|confidential|private address)\b",re.I)
WORK=re.compile(r"\b(?:build\w*|clients?|users?|release|products?|projects?|founder|business|features?|app|startup|pilot)\b",re.I)
GENERIC=re.compile(r"\b(?:recurring|blind spots?|keep (?:doing|repeating|making)|patterns?|mistakes?|over and over|"
                   r"learn from|work habits?|bad habits?|as a founder|push back on me|honest feedback)\b",re.I)
IGNORE=set("across where keep doing making repeating mistakes previous history pattern patterns recurring which blind spots advice honest "
           "approach prevent work projects myself should habits before earlier challenge past push back founder could often problem problems".split())


def personal_scope(question):
    return bool(GENERIC.search(question))


def independent(examples, limit):
    chosen=[]
    families,nodes,texts,projects=set(),set(),set(),set()
    for score,r,off in sorted(examples,key=lambda x:(-x[0],-x[1]['created'],x[1]['node'])):
        key=' '.join(r['text'].casefold().split())
        node=(r['chat_id'],r['node'])
        proj=r['project'] if r['project'] and r['project'].casefold() not in ('claude','codex','chatgpt') else r['title']
        proj=re.sub(r'^(?:branch\s*·\s*)+','',proj.casefold()).strip()
        if (r['family'] in families or node in nodes or key in texts or proj in projects or not proj):
            continue
        families.add(r['family'])
        nodes.add(node)
        texts.add(key)
        projects.add(proj)
        chosen.append((r,off))
        if len(chosen)==limit:
            break
    return chosen


def lessons(db,window,topic='',scope='auto',limit=2):
    if not available(db,'history_registry'):
        return []
    from memory_review import excerpt
    query={w for w in words(topic) if w not in IGNORE}
    work=WORK.search(topic)
    params=dict(window.parameters,origin='' if scope in ('all','auto') else scope)
    gate = (' AND NOT EXISTS (SELECT 1 FROM identity_review i WHERE i.chat_id=c.id)'
            if available(db,'identity_review') else '')
    rows=db.execute(f'''SELECT {MESSAGE_FIELDS},h.family,h.project,h.origin,h.source
        FROM messages m JOIN history_registry h ON m.chat_id=h.chat_id JOIN chats c ON c.id=m.chat_id
        WHERE c.private=0 AND m.role='user' AND m.branch_position IS NOT NULL AND {MESSAGE_TIME} IS NOT NULL
        AND length(m.text) BETWEEN 44 AND 7200 AND {MESSAGE_DATES}
        AND (:origin='' OR h.origin=:origin) {gate}''',params)
    groups=defaultdict(list)
    for r in rows:
        body=r['text']
        if WRAPPER.search(body):
            continue
        for label,pattern in [(x[0],x[1]) for x in TOPICS]+[('trial',SMALL_TRIAL)]:
            match=pattern.search(body)
            if not match or passage_frame(body,match.start()):
                continue
            before=body[max(0,match.start()-95):match.start()]
            if re.search(r'(?:example|someone|they said|the prompt|this quote|hypothetical|his words|she said)\b',before,re.I):
                continue
            start=max(0,match.start()-125)
            text=body[start:start+465]
            if SENSITIVE.search(text+' '+r['title']+' '+r['project']):
                continue
            business=bool(WORK.search(body[:1000]+' '+r['project']+' '+r['title']))
            relevance=len(query.intersection(words(text+' '+r['project']+' '+r['title'])))
            if topic and not relevance and not ((work and business) or personal_scope(topic) and not work):
                continue
            if work and not business:
                continue
            quality=2*min(relevance,3) + 3*business + 2*bool(re.search(r'\b(?:actually|tested|verified|goal|simply want|'
                     r'too much time|overcomplicated|if that works)\b',text,re.I))
            groups[label].append((quality,r,start))
    result=[]
    for label,_,alternative,step in TOPICS:
        evidence=independent(groups[label],2)
        if len(evidence)<2:
            continue
        refs=[excerpt(db,r,i,425) for r,i in evidence]
        for r,(row,i) in zip(refs,evidence):
            if row['title'].startswith('#') and row['project']:
                r['title']=row['project'][:85]
        item={'theme':label,'standing':'unreviewed hypothesis from independent reports','user_examples':refs,
              'alternative':alternative,'experiment':step}
        if label=='Scope and time':
            # A proposal to test small is not proof that the test was executed.
            other=independent([x for x in groups['trial'] if x[1]['family'] not in
                               {r['family'] for r,_ in evidence}],1)
            if other:
                r,i=other[0]
                item['other_approach_requested']=excerpt(db,r,i,395)
        result.append(item)
    return result[:limit]
