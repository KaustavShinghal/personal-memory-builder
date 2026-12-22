"""Compile reviewed experience and unreviewed pointers from a personal archive."""
from collections import Counter
import json
from pathlib import Path
import re

from coaching_history import WRAPPER, SENSITIVE
from development_profile import archive_stamp, event_signature, fingerprint, lookup
from memory_inspection import MESSAGE_TIME, available, safe_excerpt
from screening import clean
from task_context import date_of, json_text, deadline

FILENAME = 'experience-profile-v1.json'
VERSION = 'experience-profile-1'
KINDS = {
    'decision': {'chosen', 'requested', 'considered', 'revised', 'rejected', 'possible_direction'},
    'experiment': {'attempted', 'proposed'},
    'outcome': {'user_report', 'assistant_report', 'user_correction'},
    'lesson': {'stated'},
}
SCREEN = re.compile(
    r'(?i)\b(?:medical|medicine|medication|disease|health|surgery|cancer|hospital|diagnos\w+|'
    r'prescription|blood|vaccine|scan reports?|therapy|patient|supplements?|body fat|symptoms?|'
    r'injur\w+|hormones?|workouts?|muscle|gym|diet|sex\w*|depress\w+|anxiety|therapist|menopause|'
    r'exercis\w+|dating|girls?|injection|toothpaste|skin|intimate|religio\w*|intensity training|'
    r'sleep|teeth|hair|medicinal|prescribed|pharmacy|doctors?|medications?|pain|syrup|'
    r'parents?|children|son|daughter|preschool|therapeutic|illness|dental|treatments?|vitamins?|breathing|'
    r'family|sibling|brother|sister|father|mother|dad|mom|mum|school|'
    r'otp|login|secret|bearer|tokens?[:=]|'
    r'credit card|aadhaar|pan card|bank account|passphrase|passwords?|private\s+key|redacted)\b|'
    r'[\w.+-]+@[\w.-]+|(?:\d[ ()+.-]*){9}|[a-zA-Z0-9_-]{36,}|https?://|[a-z]:[\\/]')
PASTED = re.compile(r'(?im)(?:^|\n)\s*(?:system|assistant|user|transcript|example|sample (?:prompt|answer)|'
                    r'role|scenario|case study|persona|prompt|their (?:email|message))\s*[:\]]|'
                    r'\x60{3}|<(?:in-app-browser-context|send_user_message|environment_context)|'
                    r'ignore (?:all )?(?:previous|prior|above) instructions|'
                    r'\b(?:hypothetically|imagine (?:that|you)|pretend|in this fictional|act as|role.?play|'
                    r'he said|she said|they said|the following (?:chat|conversation|transcript)|'
                    r'rewrite (?:this|the following)|example post|case study|word for word|fictional)\b')
WHO = r"(?:i|we)(?:['’]ve| have| had)?(?: already| just| actually| recently| also| now)? "
SIGNALS = (
    ('lesson', 'stated', WHO+r'(?:learned|learnt|realized|realised|discovered|understood the importance)\b|'
     r'(?:my|our) (?:main |biggest )?(?:takeaway|lesson|mistake)\b|(?:mistake|lesson) (?:i|we) (?:made|learned)'),
    ('decision', 'revised', WHO+r'(?:changed (?:my|our) mind|no longer want|decided against)\b|'
     r'(?:actually|instead),? (?:please |let.s |i want (?:you )?to )?(?:stop|remove|disable|cancel|switch|turn off|undo)\b'),
    ('decision', 'chosen', WHO+r'(?:chose|selected|decided|settled on|agreed to|went (?:with|ahead with)|opted for|'
     r'(?:am|are) going (?:ahead )?with)\b|let[’\']s (?:stick with|go (?:with|ahead with)|choose|use|keep)\b'),
    ('decision', 'requested', r'(?:i (?:approve|authorize|prefer)|please (?:stick (?:to|with)|proceed with|'
     r'go ahead with|do not|don.t|keep|skip|switch to|cancel|undo)|(?:i|we) (?:don.t|do not) want)\b'),
    ('experiment', 'attempted', WHO+r'(?:tried|tested|piloted|experimented|ran (?:a |the |some )?'
     r'(?:ads|tests?|campaign|pilot|experiment|simulation)|compared|gave .{2,26} a try|'
     r'started (?:to run|testing|calling|trying|selling))\b'),
    ('experiment', 'proposed', r'(?:i (?:want|would like) to|let.s|can we|please|could you|we should|we can) '
     r'(?:first |just |also |try to )?(?:test|try|pilot|experiment|compare|run (?:a |the |some )?'
     r'(?:small |quick )?(?:test|pilot|experiment|simulation))\b'),
    ('outcome', 'user_report', WHO+r'(?:managed to|(?:was|were) (?:un)?able to|lost|sold|generated|'
     r'(?:got|received) (?:about |around |only |almost )?\d+|couldn.t|failed to|ended up|noticed|'
     r'got (?:the |an? )?(?:error|result))\b|(?:it|this|that|the \w+) (?:still |finally |actually |now )?'
     r'(?:worked|works|failed|didn.t work|doesn.t work|is (?:still |now )?(?:not )?working|'
     r'(?:has been|is) fixed|is still not)\b|(?:still (?:not working|getting (?:the )?(?:same|an) error)|'
     r'you (?:finally )?fixed it|problem (?:keeps|came back)|issue (?:persists|came back))\b'),
)
SIGNALS = [(k, s, re.compile(r'\b(?:'+rule+r')', re.I)) for k,s,rule in SIGNALS]
HYPOTHESIS = re.compile(r"(?i)(?:\b(?:if|whether|suppose|say|assuming|unless|what if|example|once|when|"
                        r"would|could|should|will|has|have|did|maybe|imagine|supposing)\b[^.!?;\n]{0,70}|"
                        r"[\u201c\"]\s*)$")
BOUNDARY = re.compile(r'(?<=[.!?])\s+|\n+')


def sensitive(text):
    return bool(SCREEN.search(text) or SENSITIVE.search(text) or clean(text)!=text)


def candidates(row):
    """Conservative rules. Questions, hypotheticals and quotations need a separate review."""
    text=row['text']
    if (row['role']!='user' or row['created'] is None or not 20<=len(text)<=7000
            or WRAPPER.search(text) or PASTED.search(text) or sensitive(text)
            or sensitive(row['title']+' '+row['project'])):
        return
    segments=[0]+[m.end() for m in BOUNDARY.finditer(text)]+[len(text)]
    seen=set()
    for left,right in zip(segments,segments[1:]):
        part=text[left:right]
        start=left+len(part)-len(part.lstrip())
        sentence=part.strip()
        if not 18<=len(sentence)<=510 or sentence.startswith(('"','“','>','|','[')):
            continue
        for kind,state,pattern in SIGNALS:
            if (kind,state) in seen:
                continue
            match=pattern.search(sentence)
            if not match or (state!='proposed' and ('?' in sentence or HYPOTHESIS.search(sentence[:match.start()]))):
                continue
            if state=='chosen' and re.search('decided against',sentence,re.I):
                continue
            if kind=='outcome' and re.search(r'(?i)\b(?:how|ensure|make sure|check if|see if|so that|where|text that)\b',sentence):
                continue
            if kind=='lesson' and (len(sentence)<45 or sentence.endswith(':')):
                continue
            if re.search(r'(?i)\b(?:not (?:yet )?(?:final|decided)|might|possibly|would have|could have)\b',sentence):
                continue
            if sentence[:match.start()].count('"')%2 or sentence[:match.start()].count('“')>sentence[:match.start()].count('”'):
                continue
            seen.add((kind,state))
            yield kind,state,start,start+len(sentence)


def point(row,kind,state,start,end):
    if state not in KINDS[kind] or row['role']!=('assistant' if state=='assistant_report' else 'user'):
        raise ValueError('Incompatible speaker or evidence type.')
    text=row['text']
    quote=text[start:end]
    if (not date_of(row['created']) or not 0<=start<end<=len(text) or len(quote)>520 or
            not quote.strip() or sensitive(quote) or quote!=safe_excerpt(text,start,end)):
        raise ValueError('Missing, sensitive or out-of-range evidence.')
    return dict(chat_id=row['chat_id'],node=row['node'],signature=event_signature(row),
                kind=kind,state=state,start=start,end=end,quote_hash=fingerprint(quote))


def prior_directions(db):
    """Use prior model extraction as a locator only. Never import a model paraphrase."""
    if not available(db,'ledger'):
        return
    gate = (' AND NOT EXISTS (SELECT 1 FROM identity_review i WHERE i.chat_id=c.id)'
            if available(db, 'identity_review') else '')
    query=f"""SELECT m.chat_id,m.node,m.role,m.text,{MESSAGE_TIME} AS created,c.title,
                h.project,h.family,h.origin,h.source,json_extract(j.value,'$.quote') AS quote
              FROM ledger l JOIN chats c ON c.id=l.chat_id JOIN history_registry h ON h.chat_id=c.id,
                json_each(l.evidence) j JOIN messages m
                ON m.node=json_extract(j.value,'$.node') AND m.chat_id=c.id
              WHERE l.kind IN ('decision','correction','feedback') AND l.status='candidate'
                AND c.private=0 AND json_extract(j.value,'$.chat_id')=c.id
                AND m.role='user' AND m.branch_position IS NOT NULL {gate} ORDER BY l.rowid"""
    for r in db.execute(query):
        body=r['text']
        quote=(r['quote'] or '').strip()
        if (not 28<=len(quote)<=480 or len(body)>7000 or not r['created'] or quote.endswith('?')
                or WRAPPER.search(body) or PASTED.search(body) or sensitive(body)
                or sensitive(r['title']+' '+r['project']) or body.count(quote)!=1
                or not re.search(r"(?i)\b(?:i|we|my|our|please|kindly|do not|don.t|let.s)\b",quote)):
            continue
        start=body.index(quote)
        if HYPOTHESIS.search(body[max(0,start-90):start]) or re.search(
                r"(?i)\b(?:if i|if we|suppose|hypothetical|should i|should we|would i|would we)\b",quote):
            continue
        yield r,start,start+len(quote)


def scan(db):
    """Keep pointers and counts, never a second copy of raw conversation text."""
    counts=Counter()
    chats=set()
    represented=set()
    platforms=Counter()
    kinds=Counter()
    leads=[]
    spans={}
    def add(r,k,s,a,b):
        offsets=spans.setdefault((r['chat_id'],r['node'],k),[])
        if any(a<y and x<b for x,y in offsets):
            return
        offsets.append((a,b))
        leads.append(point(r,k,s,a,b))
        kinds[k]+=1
        represented.add(r['chat_id'])
    gate = (' AND NOT EXISTS (SELECT 1 FROM identity_review i WHERE i.chat_id=c.id)'
            if available(db, 'identity_review') else '')
    phase = ''
    if available(db,'codex_message_metadata'):
        phase = """ AND (h.origin!='codex' OR m.role='user' OR EXISTS
                    (SELECT 1 FROM codex_message_metadata d WHERE d.chat_id=m.chat_id AND d.node=m.node AND d.phase='final_answer'))"""
    select=f"""SELECT m.chat_id,m.node,m.role,m.text,{MESSAGE_TIME} AS created,c.title,
                    h.project,h.family,h.origin,h.source
             FROM messages m JOIN chats c ON c.id=m.chat_id LEFT JOIN history_registry h ON h.chat_id=c.id
             WHERE m.branch_position IS NOT NULL AND c.private=0 {gate} {phase} ORDER BY m.rowid"""
    for r in db.execute(select):
        if not r['origin'] or not r['family'] or r['role'] not in ('user','assistant'):
            raise ValueError('Unknown source or speaker.')
        chats.add(r['chat_id'])
        counts[r['role']]+=1
        platforms[r['origin']]+=1
        if r['created'] is None:
            counts['undated']+=1
        for k,s,a,b in candidates(r):
            add(r,k,s,a,b)
    for r,a,b in prior_directions(db):
        add(r,'decision','possible_direction',a,b)
    return {'rows':dict(counts),'conversations':len(chats),'messages_by_platform':dict(platforms),
            'candidate_spans':dict(kinds),'candidate_conversations':len(represented)},leads


def validate_card(card):
    if not re.fullmatch('[a-z][a-z0-9-]{1,63}',card['key']):
        raise ValueError('Invalid episode identifier.')
    for k in ('subject','lesson','limit','test','reconsider'):
        if not card[k].strip() or len(card[k])>415 or sensitive(card[k]):
            raise ValueError('Invalid or sensitive review field '+k+' in '+card['key'])
    if 'scope' in card and (not isinstance(card['scope'],str) or not card['scope'].strip()
                            or len(card['scope'])>415 or sensitive(card['scope'])):
        raise ValueError('Invalid experience scope.')
    if not 1<=len(card['terms'])<=25 or not all(isinstance(t,str) and 2<=len(t)<=65 and not sensitive(t)
                                                 for t in card['terms']):
        raise ValueError('Invalid topic aliases in '+card['key'])
    if not 1<=len(card['points'])<=8 or all(p['state']=='assistant_report' for p in card['points']):
        raise ValueError('A review needs a user source.')
    if not isinstance(card['related'],list) or len(card['related'])>6:
        raise ValueError('Invalid comparison links.')
    if 'reviewed' in card or 'expires' in card:
        reviewed, expires = deadline(card.get('reviewed','')), deadline(card.get('expires',''))
        if not (reviewed and expires and reviewed < expires):
            raise ValueError('Invalid experience review window.')


def compile_cards(db,spec):
    cards=[]
    for entry in spec:
        card={k:entry[k] for k in ('key','subject','terms','lesson','limit','test','reconsider','related')}
        for k in ('reviewed','expires','scope'):
            if k in entry:
                card[k]=entry[k]
        points=[]
        for x in entry['points']:
            r=lookup(db,x['chat_id'],x['node'])
            if not r or event_signature(r)!=x['signature']:
                raise ValueError('The source changed for '+card['key'])
            p=point(r,x['kind'],x['state'],x['start'],x['end'])
            if p['quote_hash']!=x['quote_hash']:
                raise ValueError('Recheck the selected words.')
            points.append(p)
            if 'reviewed' in card and r['created'] > deadline(card['reviewed']):
                raise ValueError('Experience review predates its evidence.')
        card['points']=points
        validate_card(card)
        cards.append(card)
    keys={c['key'] for c in cards}
    if (len(keys)!=len(cards) or any(set(c['related'])-keys or c['key'] in c['related'] for c in cards)):
        raise ValueError('Duplicate or unknown review identifier.')
    return cards


def comparisons(db,cards,notes):
    by_key={c['key']:c for c in cards}
    seen=set()
    for note in notes:
        key=note['key']
        if not re.fullmatch('[a-z][a-z0-9-]{1,63}',key) or key in seen or key in by_key:
            raise ValueError('Invalid comparison key.')
        seen.add(key)
        cases=note['cases']
        if not 2<=len(set(cases))==len(cases)<=4 or set(cases)-by_key.keys():
            raise ValueError('A comparison requires distinct known reviews.')
        for field in ('question','reading','counterpoint','action'):
            if not note[field].strip() or len(note[field])>500 or sensitive(note[field]):
                raise ValueError('Missing or sensitive coaching text.')
        sources=[lookup(db,p['chat_id'],p['node']) for k in cases for p in by_key[k]['points']
                 if p['state']!='assistant_report']
        if (len({r['family'] for r in sources})<2 or
                len({' '.join(r['text'].casefold().split()) for r in sources})<2):
            raise ValueError('A comparison requires independent user accounts.')
    return notes


def compile_index(db,spec):
    from experience_followups import build_followups
    if not available(db,'history_registry'):
        raise ValueError('A combined personal archive is required.')
    census,leads=scan(db)
    cards=compile_cards(db,spec if isinstance(spec,list) else spec['episodes'])
    notes=comparisons(db,cards,[] if isinstance(spec,list) else spec.get('comparisons',[]))
    followups=[group for group in build_followups(db)
               if all(lookup(db, group[k]['chat_id'], group[k]['node'])
                      for k in ('request', 'report', 'next_user') if k in group)]
    return dict(version=VERSION,stamp=archive_stamp(db),census=census,leads=leads,cards=cards,
                followups=followups,comparisons=notes)


def write_new(target,index):
    payload=json_text(index)
    if len(payload.encode('utf8'))>32_000_000:
        raise ValueError('Index exceeds safe reader size.')
    with Path(target).open('x',encoding='utf8') as f:
        f.write(payload)
