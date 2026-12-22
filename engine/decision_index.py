"""Compile private advice and subsequent user evidence. Never write to the archive."""
from collections import Counter
import hashlib
import json
import re
from pathlib import Path

from development_profile import checked, event_signature, fingerprint, owner_binding
from evolution_index import exclusion, EXTRA, PASTE, require, HYPOTHETICAL as SCENARIO
from experience_index import sensitive
from experience_followups import FAMILY, REPORT
from memory_inspection import Window, safe_excerpt
from outcome_history import bounds, tokens, RISK
from task_context import deadline, json_text

SCHEMA='advice-history-1'
FILE='advice-history-v1.json'
OWNER={'goal','choice','attempt','observation','correction','feedback','constraint','expectation'}
ASSISTANT={'advice','estimate','agent_report','revision'}
STATES={
    'choice':{'accepted','modified','rejected','unclear'},
    'execution':{'reported_by_user','reported_by_agent','unconfirmed'},
    'result':{'improvement','setback','mixed','unknown'},
    'assessment':{'positive_feedback','negative_feedback','qualified_feedback','unknown'}
}
FIELDS=('subject','scope','finding','limit','next_check','change_course_if')
SIGNALS=[
 ('correction',r"i (?:meant|changed my mind|haven.t done|havent done)|please undo|revert|i won.t|i don.t want|i do not want|don.t mention|instead,? i|not what i"),
 ('attempt',r"i(?:.ve| have| had)? (?:already |just |also |now )*(?:tried|tested|installed|applied|sent|disabled|enabled|did (?:it|that)|completed|implemented|called|submitted|followed|ran|used|switched|contacted)"),
 ('observation',r"(?:it|this|that|they) (?:still |now |finally )?(?:work(?:s|ed|ing)?|failed|helped|doesn.t|didn.t|broke)|still (?:not|doesn.t|can.t)|same (?:error|issue|problem)|(?:looks?|sounds?|much) (?:much )?better|not working|none of them|problem persists|i (?:noticed|received|found|got|managed)"),
 ('feedback',r"your (?:advice|suggestion|recommendation)|you (?:were right|saved|suggested|recommended)|i (?:agree|disagree|like|prefer)|much better now|thank you for (?:helping|saving)"),
 ('choice',r"i(?:.ve| have| had)? (?:decided|chose|went with|selected|am going to)|i.m going to|let.s (?:use|go with|do)|we should go with|i approve|go ahead with|i.ll (?:use|do|take|try)"),
 ('question',r"how (?:do|can|should) i (?:test|verify|confirm|know)|(?:did|does|will) (?:it|that|this) (?:work|fix)|are you sure")
]
SIGNALS=[(k,re.compile(r'\b(?:'+s+r')\b',re.I)) for k,s in SIGNALS]
ADVISE=re.compile(r"(?i)\b(?:i(?:.d| would)? (?:recommend|suggest|choose|prioritize|start|use)|my (?:honest |first )?(?:recommendation|choice)|recommended|you (?:should|could|need to)|try this|instead of|best option|next step|do this|should now|better approach|more professional|i would not|yes, it can)\b")
PLAN=re.compile(r'(?i)\b(?:assuming|estimate|forecast|projected|hypothetical|expected|likely|might|could|approximately|target)\b')
HYPOTHETICAL=re.compile(r"(?i)\b(?:if i|let.s say|assum(?:e|ing)|imagine|pretend|suppose|hypothetical|for example|someone else|i wish i|what if|once i)\b")
UNPERFORMED=re.compile(r"(?i)^\s*(?:would|could|can|will|should|did|how|what|when|please|"
                       r"(?:i|we)\s+(?:will|would|plan to|want to|hope to|am going to|are going to))\b")
PRIVATE=re.compile(r'(?i)\b(?:[A-Z]{2}[a-f0-9]{32}|stool (?:sample|analysis|report)|'
                   r'lock code|smart lock|sick leave|medical leave|kyc|lab report|illness|bloodwork|medication|urine|'
                   r'intimate relationship|girlfriend|boyfriend|shelter address|admitted (?:to|in) (?:a |the )?hospital)\b')
DIVIDER=re.compile(r'(?<=[.!?])\s+|\n+')
STOP=set(tokens('answer approval work personal project advice suggested suggest recommendation recommended result '
                'problem choice chose situation following change action number worked test after thought later '
                'feedback check understand decision experience learn actually whether already did asked request '
                'should earlier verify option attempted revised used please really help claim instead again told next '
                'thing question related plan real want think had first second subsequent successful confirm later '
                'reported exactly expect before same still sent advice recommendations outcome say said correct '
                'accepted applied trying time compare decision later confirmed unknown prove agreed actually decide'))


def terms(text):
    return sorted(set(tokens(text))-STOP)


def stream(db):
    fields,tables,where=bounds(db)
    return db.execute(f'SELECT {fields} FROM {tables} WHERE {where} ORDER BY m.chat_id,m.branch_position,m.rowid',
                      dict(Window().parameters,scope='',chat=''))


def stamp(db):
    """Bind the review to every visible, dated turn, including later uncited corrections."""
    digest=hashlib.sha256()
    digest.update(owner_binding(db).encode('ascii'))
    for r in stream(db):
        digest.update(json_text([r[k] for k in ('chat_id','node','pos','created','role','family',
                                                  'origin','source','project','title')]).encode())
        digest.update(hashlib.sha256(r['text'].encode()).digest())
    return digest.hexdigest()


def valid(row):
    if row['role']=='user' and (exclusion(row) or PRIVATE.search(row['text'])):
        return False
    meta=row['title']+' '+row['project']
    return bool(row['family'] and row['created'] and row['source'] and row['origin']
                and not (FAMILY.search(meta) or EXTRA.search(meta) or PRIVATE.search(meta)))


def assistant_screen(text):
    """Disambiguate OS power vocabulary and documented, spelled-out configuration names.

    Never apply to owner text. Keep the secret, redaction and identity checks on
    the actual spans. A high-entropy token is never a supported setting name.
    """
    if not re.search(r'(?i)\b(?:windows|macos|linux|system settings|config(?:uration)?|standby)\b',text):
        return text
    def spelled_out(match):
        name=match[1]
        words=re.findall(r'[A-Z]?[a-z]+',name)
        rest=text[:match.start()]+' '+text[match.end():]
        if (len(words)<5 or ''.join(words)!=name or
                re.search('(?i)secret|token|pass|auth|key|credential|account|personal|cookie',name) or
                len(set(w.lower() for w in words if len(w)>=4)&set(re.findall('[a-z]+',rest.lower())))<3):
            return match[0]
        return ' '.join(words)
    checked_text=re.sub(r'\x60([a-z][a-zA-Z]{35,99})\x60',spelled_out,text)
    if (re.search(r'(?i)\b(?:standby|hibernate|power management|plugged.in|device power)\b',text)
            and not re.search(r'(?i)\b(?:my|your|i|hours|night|bed|insomnia|tired|disorder)\b',text)):
        checked_text=re.sub(r'(?i)\bsleep (?=timeout\b|mode\b|when the \*{0,2}(?:lid|screen)\b)',
                            'standby ',checked_text)
    return checked_text


def passage(row,a,b,verify=True):
    text=row['text'][a:b]
    screen=assistant_screen(text) if row['role']=='assistant' else text
    return (0<=a<b<=len(row['text']) and 6<=len(text)<=520 and text.strip()
            and not (EXTRA.search(text) or PRIVATE.search(text) or RISK.search(text) or sensitive(screen) or PASTE.search(text))
            and (not verify or safe_excerpt(row['text'],a,b)==text))


def point(row,a,b,stage):
    speaker='assistant' if stage in ASSISTANT else 'user'
    require(stage in OWNER|ASSISTANT and row['role']==speaker,'Wrong evidence role')
    require(valid(row) and passage(row,a,b),'Unsafe or unavailable evidence')
    if stage in ('attempt','observation'):
        quote=row['text'][a:b]
        require(not (UNPERFORMED.search(quote) or HYPOTHETICAL.search(quote)),
                'A question or proposed scenario cannot establish an attempt or observation')
    return dict(chat_id=row['chat_id'],node=row['node'],signature=event_signature(row),start=a,end=b,
                quote_hash=fingerprint(row['text'][a:b]),stage=stage,kind='assistant_report' if speaker=='assistant' else 'account',
                label='Original conversation',note='',at=row['created'],pos=row['pos'],origin=row['origin'])


def parts(row):
    body=row['text']
    if row['role']=='user':
        scenario=SCENARIO.search(body)
        if scenario:
            body=body[:scenario.start()]
    cuts=[0]+[m.end() for m in DIVIDER.finditer(body)]+[len(body)]
    def ok(a,b):
        s=body[a:b]
        return not s.lstrip().startswith(('>','"','“','{','[','~~~')) and not re.search(r'[<>{}]|[/\\]\w+[/\\]|\x60{3}',s) and passage(row,a,b,False)
    for i,(a,b) in enumerate(zip(cuts,cuts[1:])):
        sentence=body[a:b].strip()
        if not 6<=len(sentence)<=515:
            continue
        a=body.index(sentence,a,b)
        if row['role']=='user':
            label=next((name for name,rg in SIGNALS if rg.search(sentence)),None)
            if not label or HYPOTHETICAL.search(sentence):
                continue
            if '?' in sentence:
                label='question'
        else:
            label=('advice' if ADVISE.search(sentence) else 'agent_report' if REPORT.search(sentence)
                   else 'estimate' if PLAN.search(sentence) else 'context')
        end=a+len(sentence)
        if not ok(a,end):
            # A setting can be verified only alongside its natural-language
            # explanation. Require the entire combined passage to be safe.
            if row['role']!='assistant' or i+1>=len(cuts)-1:
                continue
            extended=len(body[a:cuts[i+2]].rstrip())+a
            if extended<=end or not ok(a,extended):
                continue
            end=extended
        left=a
        for j in (i+1,i-1,i+2,i+3):
            if not 0<=j<len(cuts)-1:
                continue
            l=min(cuts[j],left)
            h=max(cuts[j+1],end)
            candidate=body[l:h].strip()
            l=body.index(candidate,l,h)
            h=l+len(candidate)
            if h-l<=440 and ok(l,h):
                left,end=l,h
        yield left,end,label,terms(body[left:end]),terms(sentence)


def describe(row):
    return dict(chat_id=row['chat_id'],node=row['node'],at=row['created'],origin=row['origin'],
                pos=row['pos'],signature=event_signature(row))


def scan(db,excluded):
    count,origins=Counter(),Counter()
    candidates=[]
    chats,families=set(),set()
    previous=previous_user=None
    seen=set()
    for r in stream(db):
        count[r['role']]+=1
        if r['chat_id'] in excluded or not valid(r):
            previous=previous_user=None
            count['screened_out']+=1
            continue
        if r['role']=='assistant':
            previous=r
            continue
        if previous and r['chat_id']==previous['chat_id'] and previous['created']<=r['created'] and len(previous['text'])<=40000:
            reaction=list(parts(r))
            digest=fingerprint(' '.join((previous['text']+'\n'+r['text']).casefold().split()))
            if reaction and (r['origin'],digest,r['created']) not in seen:
                seen.add((r['origin'],digest,r['created']))
                hints=[]
                if previous_user and previous_user['chat_id']==r['chat_id'] and previous_user['created']<=previous['created']:
                    hints=terms(previous_user['text'][:1200])
                # Index safe words of the preceding reply as locators only. A short
                # acknowledgement frequently omits the actual subject altogether.
                subjects=set()
                for line in previous['text'][:5000].splitlines():
                    if 6<=len(line)<=700 and not sensitive(line) and not EXTRA.search(line) and not RISK.search(line) and not PRIVATE.search(line):
                        subjects.update(terms(line))
                candidates.append(dict(reply=describe(previous),response=describe(r),hints=hints,
                                     subjects=sorted(subjects),
                                     hint_time=previous_user['created'] if hints else None,
                                     family=r['family'],digest=digest,cues=[list(z) for z in reaction]))
                origins[r['origin']]+=1
                chats.add(r['chat_id'])
                families.add(r['family'])
        previous_user=r
        previous=None
    return dict(rows=dict(count),links=len(candidates),chats=len(chats),families=len(families),
                by_platform=dict(origins)),candidates


def compile_book(db,spec):
    require(spec['schema']==SCHEMA,'Unknown schema')
    snapshot=stamp(db)
    require(not spec['cases'] or snapshot==spec.get('reviewed_stamp'),'Reassess the changed archive first')
    excluded=set(spec.get('exclude_chats',[]))
    need={(p['chat_id'],p['node']) for c in spec['cases'] for p in c['events']}
    lookup={(r['chat_id'],r['node']):r for r in stream(db) if (r['chat_id'],r['node']) in need and r['chat_id'] not in excluded}
    cards={}
    for c in spec['cases']:
        key=c['key']
        require(re.fullmatch('[a-z][a-z_0-9]*',key) and key not in cards,'Invalid case key')
        require(all(isinstance(c[k],str) and 0<len(c[k].strip())<=540 for k in FIELDS)
                and all(c[k] in values for k,values in STATES.items()),'Incomplete decision')
        require(isinstance(c['terms'],list) and c['terms'] and all(t.strip() for t in c['terms']),'Missing search terms')
        timeline=[]
        for p in c['events']:
            row=lookup.get((p['chat_id'],p['node']))
            require(row and point(row,p['start'],p['end'],p['stage'])==p and
                    checked(db,p,Window(),'all'),'Source changed for '+key)
            timeline.append((p['at'],p['pos'],p['start'],p))
        require(timeline and [t[:3] for t in timeline]==sorted(t[:3] for t in timeline)
                and timeline[-1][0]<=deadline(c['reviewed']),'Evidence order or review date invalid')
        if 'expires' in c:
            require(deadline(c['expires']) > deadline(c['reviewed']), 'Expiry must follow the decision review')
        stages={p['stage'] for p in c['events']}
        require(stages & OWNER and stages & ASSISTANT,'Need both speakers')
        require(c['result']=='unknown' or 'observation' in stages,'A result requires an owner observation')
        require(c['choice']=='unclear' or stages & {'choice','correction'},'Need a decision or correction')
        require(c['execution']!='reported_by_user' or 'attempt' in stages,'Need an owner attempt')
        require(c['execution']!='reported_by_agent' or 'agent_report' in stages,'Need an agent report')
        if c['assessment']!='unknown':
            require(any(t[3]['stage']=='feedback' and any(a[0]<t[0] and a[3]['stage'] in ASSISTANT for a in timeline)
                        for t in timeline),'Feedback must follow the advice')
        cards[key]=c
    pairs=[]
    for p in spec.get('comparisons',[]):
        members=p['cases']
        require(len(members)>=2 and len(set(members))==len(members) and set(members)<=cards.keys(),
                'Comparison needs distinct cases')
        require(all(p[k].strip() for k in ('lesson','difference','next_check')),'Incomplete comparison')
        represented=[{lookup[r['chat_id'],r['node']]['family'] for r in cards[k]['events'] if r['stage'] in OWNER}
                     for k in members]
        require(all(represented[i].isdisjoint(represented[j]) for i in range(len(members)) for j in range(i)),
                'A fork is not independent support')
        pairs.append(p)
    census,leads=scan(db,excluded)
    require(snapshot==stamp(db),'Archive changed while compiling')
    return dict(schema=SCHEMA,stamp=snapshot,census=census,cases=list(cards.values()),leads=leads,comparisons=pairs,
                exclusions=sorted(excluded))


def write_new(file,payload):
    with Path(file).open('x',encoding='utf8',newline='\n') as f:
        f.write(json_text(dict(digest=fingerprint(json_text(payload)),payload=payload)))
