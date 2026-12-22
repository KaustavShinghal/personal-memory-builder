"""Compile a private, content-addressed evolution snapshot. Never writes to SQLite."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from development_profile import checked, event_signature, fingerprint, independent
from experience_index import PASTED, WRAPPER, SCREEN, SENSITIVE, sensitive
from memory_inspection import MESSAGE_TIME, Window, available, safe_excerpt
from outcome_history import tokens
from task_context import date_of, deadline, json_text

FILE = 'evolution-v1.json'
FORMAT = 'evolution-1'
# These are search cues, never claims. The classifier deliberately has no "ability" label.
RULES = {
    'revision': r'i (?:now |actually )?(?:changed|no longer|meant|didn.t mean)|instead of|changed my mind|not anymore|what i (?:really )?meant|i was wrong|correction|i have not decided',
    'goal': r'my (?:\w+ ){0,2}(?:aim|objective|ambition|goal|target|dream|vision|plan|intention|priority|focus)|i (?:had |have )?(?:originally |initially |previously )?(?:planned|intended|hoped|expected) (?:to|that)|i (?:really |now |genuinely |actually )?(?:aim|hope|plan|intend|want|wish|aspire|am trying|am planning|would like) to (?!know|understand|see|ask|tell|check|find out)|i(?:.m| am) (?:willing|looking) to',
    'friction': r'i (?:still |personally |just |really )?(?:can.t|cannot|could not|couldn.t|struggle|don.t know how|do not know how|failed|lost|have to wait|am (?:stuck|unable|struggling|confused))|my (?:biggest |main )?(?:issue|concern|problem|difficulty)|i have been (?:trying|struggling)',
    'account': r'i(?:.ve| have| had)? (?:already |actually |just |recently |personally )?(?:checked|tried|managed|built|created|started|made|wrote|done|used|completed|spent|tested|found|realised|realized|noticed|learned|learnt|finished|received|ran|decided|got|seen|been (?:using|building|working))|my .{1,30} (?:was|has been|is) (?:approved|rejected|accepted|completed)',
    'constraint': r'i (?:do not |don.t |would not |wouldn.t )?(?:prefer|need|want only)|i (?:don.t|do not|never|only|won.t|will not) |for me (?:it|the)|i(?:.m| am) (?:not |a |an )|my (?:budget|limit|requirement)|i (?:will|can) (?:only|mainly|spend)|i would rather|i always|i usually',
    'question': r'(?:should i|how (?:do|would|can|should) i|(?:if|whether) i|am i |for me\b|do you think|is it possible|my .{0,20}question|my (?:main )?agent|are you sure)',
    'request': r'i (?:really |also |just )?(?:would like|want) you|please (?:don.t|do not|keep|make sure|ensure|only|first|avoid)|i will (?:be|do|use)|i am going to',
}
CUES = [(name, re.compile(r'\b(?:'+expr+r')', re.I)) for name,expr in RULES.items()]
PASTE = re.compile(r'(?im)(?:^|\n)\s*(?:>|user\s*[-:]|client:|dialogue:|dear\s+\w+[,!])|'
                   r'\b(?:in (?:the )?voice of|earlier prompt|original prompt|write (?:this )?as if|'
                   r'my (?:colleague|friend|client|teammate) (?:writes|says|asked|told|wants|is)|'
                   r'in this scenario|roleplay|as an ai (?:assistant|language model)|my name is|my resume below|'
                   r'answer on behalf|speaking as|on behalf of|here.s (?:my|the) transcript|'
                   r'draft (?:a|an|this|the) (?:e?mail|message|letter)|reply to (?:this|the) (?:e?mail|message)|'
                   r'rephrase|rewrit(?:e|ing)|(?:message|mail) (?:to|for) (?:him|her|me|my|them))\b|'
                   r'\b\d\d:\d\d:\d\d\b')
EXTRA = re.compile(r'(?i)\b(?:porn\w*|fetish\w*|masturb\w*|trauma|grief|suicid\w*|'
                   r'psych\w+|nudes?|addiction\w*|dating|horoscope|astrolog\w*|salary slip|account number|'
                   r'digesti\w*|body prop\w*|body weight|lose weight|gain weight|calories|diagnosis|'
                   r'address proof|card number|api[-_ ]?key|access token|phone number is|personal email)\b')
SPLIT = re.compile(r'(?<=[.!?])\s+|\n+')
HYPOTHETICAL = re.compile(r'(?im)(?:(?:^|(?<=[.!?]))\s*(?:please )?(?:assume|suppose|say)|\blet.s (?:say|assume)) (?:that )?i\b')
DETAILS = ('subject','scope','interpretation','basis','alternative','when','experiment','reconsider','open')
STATES = {'tentative','supported','contested','paused','rejected','retired'}
INACTIVE = {'paused','rejected','retired'}
TYPES = {'aim','strength','friction','habit','priority','preference','judgment'}
IGNORE = set(tokens('myself about why should always really ever actually history remember believe please '
                    'example ask looking career advice think different earlier before personal past change '
                    'give challenge agreement consider question approach previous today wanted still enough '
                    'next time might good want like wrong better important plan things thing know goal'))


def terms(text):
    return sorted(set(tokens(text)) - IGNORE)


def path_for(db):
    name = db.execute('PRAGMA database_list').fetchone()[2]
    return Path(name).resolve().with_name(FILE) if name else None


def rows(db):
    gate = (' AND NOT EXISTS (SELECT 1 FROM identity_review i WHERE i.chat_id=c.id)'
            if available(db,'identity_review') else '')
    return db.execute(f"""SELECT m.chat_id,m.node,m.role,m.text,{MESSAGE_TIME} created,
        m.branch_position,c.title,h.family,h.origin,h.source,h.project
        FROM messages m JOIN chats c ON c.id=m.chat_id
        LEFT JOIN history_registry h ON h.chat_id=c.id
        WHERE c.private=0 AND m.branch_position IS NOT NULL AND m.role='user'{gate}
        ORDER BY m.rowid""")


def signature(db):
    # Catch replacements, edits to a later correction, visibility and project changes,
    # even if the archive's size and last row number stayed the same.
    h = hashlib.sha256()
    # Include assistant corrections and reports as well as the user index census.
    from development_profile import archive_stamp
    h.update(archive_stamp(db).encode('ascii'))
    for row in rows(db):
        h.update(json_text(list(row)).encode('utf8'))
        h.update(b'\n')
    return h.hexdigest()


def exclusion(row):
    text = row['text'] or ''
    if not row['created']:
        return 'undated'
    if not row['family'] or not row['source'] or not row['origin']:
        return 'unattributed'
    if not 18 <= len(text) <= 10000:
        return 'length'
    if WRAPPER.search(text) or PASTED.search(text) or PASTE.search(text):
        return 'possible_import_or_roleplay'
    # A generated Codex title often contains a file path or UUID. Never use the
    # title as evidence or return it. Keep its subject and identity restrictions.
    meta = (row['title'] or '')+' '+(row['project'] or '')
    if row['origin']=='codex':
        meta=re.sub(r'(?i)plugin://\S+|[:/\\]|[a-z0-9_-]{36,}|\d{7,}|(?:api|secure api) keys?', ' ',meta)
    if EXTRA.search(text+' '+meta) or sensitive(text) or SCREEN.search(meta) or SENSITIVE.search(meta):
        return 'restricted'
    return ''


def locate(row, left, right, kind='account'):
    text = row['text']
    switch=HYPOTHETICAL.search(text)
    if switch and right>switch.start():
        raise ValueError('Hypothetical scenario')
    quote = text[left:right]
    if not (0 <= left < right <= len(text) and 12 <= len(quote) <= 520 and
            safe_excerpt(text,left,right)==quote and not sensitive(quote)):
        raise ValueError('Invalid or restricted quote')
    return dict(chat_id=row['chat_id'],node=row['node'],start=left,end=right,
                signature=event_signature(row),quote_hash=fingerprint(quote),kind=kind,
                label='Original user turn',note='')


def screen(text):
    """Collect contextual spans. Keep short continuations and questions with their qualifiers."""
    switch=HYPOTHETICAL.search(text)
    if switch:
        text=text[:switch.start()]
    parts=[]
    boundaries=[0]+[m.end() for m in SPLIT.finditer(text)]+[len(text)]
    for a,b in zip(boundaries,boundaries[1:]):
        s=text[a:b].strip()
        if not s:
            continue
        a=text.index(s,a,b)
        if s.startswith(('"','“','[','>','|')) or len(s)>520:
            parts.append((a,a+len(s),None))
            continue
        label=next((k for k,pat in CUES if pat.search(s)),None)
        if label and ('?' in s or re.search(r"(?i)\b(?:if|assuming|hypothetically|suppose|might|could have|let.s say)\b",s)):
            label='question'
        parts.append((a,a+len(s),label))
    for i,(a,b,label) in enumerate(parts):
        if not label or b-a<18:
            continue
        lo,hi=a,b
        for j in (i-1,i+1,i+2):
            if not 0<=j<len(parts):
                continue
            x,y,_=parts[j]
            if text[x] in '"“[>|' or max(hi,y)-min(lo,x)>460:
                continue
            if j==i+2 and (hi<parts[i+1][1] or hi-lo>300):
                continue
            lo,hi=min(lo,x),max(hi,y)
        yield label,lo,hi,a,b


def scan(db,excluded=()):
    counts,platforms,years,kinds=Counter(),Counter(),Counter(),Counter()
    families,chats,found,represented=set(),set(),set(),set()
    seen=set()
    index=[]
    # Preserve original order for ties, including forks imported out of order.
    # A later repeat cannot suppress the earlier observation in a historical view.
    for row in sorted(rows(db),key=lambda r:r['created'] or 0):
        chats.add(row['chat_id'])
        families.add(row['family'])
        platforms[row['origin']]+=1
        years[date_of(row['created'])[:4] if row['created'] else 'undated']+=1
        skip='held_for_review' if row['chat_id'] in excluded else exclusion(row)
        if skip:
            counts[skip]+=1
            continue
        body=row['text']
        spans=[]
        for label,a,b,x,y in screen(body):
            normalized=' '.join(body[a:b].lower().split())
            digest=fingerprint(normalized)
            key=(digest,label,row['origin'])
            if key in seen or sensitive(body[a:b]) or safe_excerpt(body,a,b)!=body[a:b]:
                continue
            words=terms(body[a:b])
            if not words:
                continue
            seen.add(key)
            spans.append([a,b,label,words,terms(body[x:y]),fingerprint(body[a:b])])
            kinds[label]+=1
        if not spans:
            counts['no_new_signal']+=1
            continue
        counts['indexed']+=1
        found.add(row['family'])
        represented.add(row['chat_id'])
        index.append(dict(chat_id=row['chat_id'],node=row['node'],signature=event_signature(row),
                          at=row['created'],origin=row['origin'],family=row['family'],spans=spans))
    return dict(users=sum(counts.values()),conversations=len(chats),families=len(families),
                platforms=dict(platforms),years=dict(years),disposition=dict(counts),
                indexed_chats=len(represented),indexed_families=len(found),signals=dict(kinds)),index


def require(value,msg):
    if not value:
        raise ValueError(msg)


def compile_reviews(db,spec):
    """Revision chains are explicit. Two scopes can coexist even with overlapping vocabulary."""
    keys=set()
    events={}
    verified={}
    versions=[]
    needed={(v['chat_id'],v['node']) for v in spec['events'].values()}
    source_rows={(r['chat_id'],r['node']):r for r in rows(db)
                 if (r['chat_id'],r['node']) in needed and r['chat_id'] not in spec.get('exclude_chats',())}
    for key,e in spec['events'].items():
        row=source_rows.get((e['chat_id'],e['node']))
        require(row and not exclusion(row),'Rejected source '+key)
        require(e['kind'] in ('goal','instruction','correction','experiment','account'),'Invalid kind')
        event=locate(row,e['start'],e['end'],e['kind'])
        require(e['signature']==event['signature'] and e['quote_hash']==event['quote_hash'],'Recheck source '+key)
        verified[key]=checked(db,event,Window(),'all')
        require(verified[key],'Invalid source '+key)
        events[key]=event
    used=set()
    for track in spec['tracks']:
        key=track['key']
        require(re.fullmatch('[a-z][a-z_0-9]*',key) and key not in keys,'Duplicate or unsafe track')
        keys.add(key)
        require(track['versions'] and track['type'] in TYPES,'Missing versions or invalid type')
        last=None
        for seq,v in enumerate(track['versions'],1):
            require(v['status'] in STATES and isinstance(v['terms'],list) and v['terms'] and
                    all(isinstance(s,str) and s.strip() for s in v['terms']),'Missing state or terms')
            require(all(v[k].strip() and len(v[k])<=650 for k in DETAILS),'Incomplete review')
            ids=v['support']+v['limits']
            require(v['limits'] and len(ids)==len(set(ids)) and set(ids)<=events.keys(),'Check dependencies')
            support=[verified[k] for k in v['support']]
            n,days=independent(support)
            require(n>=2 and days>=2 and len({events[k]['quote_hash'] for k in v['support']})>=2,
                    'Need independent evidence on different dates')
            reviewed=deadline(v['reviewed'])
            expires=deadline(v['expires'])
            require(reviewed and expires and reviewed<expires and
                    reviewed>=max(verified[k]['at'] for k in ids),'Invalid review window')
            if last:
                require(reviewed>last['at'], 'A revision needs a later review date')
                # An owner may suspend or withdraw guidance immediately on review.
                # Restoring or changing a live hypothesis requires new later evidence.
                if v['status'] not in INACTIVE:
                    require(set(ids)-set(last['support']+last['limits']),
                            'An active revision requires new evidence')
                    require(any(verified[k]['at']>last['at'] for k in ids),'Missing later observation')
            last=dict(v,key=key,type=track['type'],revision=seq,at=reviewed,
                      independent_families=n)
            versions.append(last)
            used.update(ids)
    require(used==events.keys(),'Orphan observations')
    return events,versions


def compile_index(db,spec):
    require(spec.get('schema')==FORMAT,'Unexpected schema')
    stamp=signature(db)
    exclusions=spec.get('exclude_chats',[])
    require(isinstance(exclusions,list) and all(isinstance(s,str) for s in exclusions),'Invalid exclusions')
    if spec['tracks']:
        require(spec.get('reviewed_signature')==stamp,'New or changed data. Review the refresh before rebuilding.')
    events,versions=compile_reviews(db,spec)
    census,index=scan(db,set(exclusions))
    require(stamp==signature(db),'Snapshot changed during compilation')
    return dict(schema=FORMAT,signature=stamp,census=census,index=index,
                events=events,versions=versions)


def write_new(path,book):
    payload=json.dumps(book,sort_keys=True,ensure_ascii=False,separators=(',',':'))
    with Path(path).open('x',encoding='utf8',newline='\n') as f:
        f.write(json_text({'digest':fingerprint(payload),'payload':book}))
