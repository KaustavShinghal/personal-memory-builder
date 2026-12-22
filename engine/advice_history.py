"""Read dated advice, decisions, subsequent evidence and open questions."""
from collections import Counter
import json
import math
from pathlib import Path
import re
import time

from decision_index import FILE, SCHEMA, STATES, FIELDS, stamp, terms, parts, point
from development_profile import checked, fingerprint
from memory_inspection import Window, available
from outcome_history import bounds
from task_context import date_of, deadline, Pack, json_text

GUIDE=('Keep every claim in its own project and time period. A plan is not an attempt. An attempt does not '
       'prove impact. Distinguish owner reports from assistant claims. Never infer causation from sequence, '
       'borrow a forecast or reuse old permissions. Check later corrections before giving advice.')
LEADS=('Unreviewed adjacent turns. The owner may be responding to a different point. Check original context. '
       'The labels are search hints. Never treat adjacency or agreement as proof that advice was followed.')
INTEREST=re.compile(r"(?i)\b(?:advice|recommended|recommendation|suggestion|suggested|advised|followed|"
                    r"actually (?:ship\w*|help\w*|work\w*|improv\w*)|what (?:changed|helped|got reversed)|"
                    r"what (?:was|did) .{0,50}(?:suggest|recommend)|did i (?:try|agree|accept|choose|follow|do)|"
                    r"revers\w*|worked|outcome|did my (?:feedback|response)|learned|evidence of|"
                    r"permanent fix|change (?:my|our) mind|had i (?:verified|confirmed)|"
                    r"when i (?:clarified|tried|tested|implemented)|did (?:the|that) .{1,55} fix|"
                    r"did i mean|was i willing|did your answer|"
                    r"(?:accepted|approved) as final|still a suggestion|should i (?:repeat|retry)|"
                    r"did (?:it|that|this) (?:help|work|prove)|worth repeating|proved useful)\b")
COMPARE=re.compile(r'(?i)\b(?:both|compare|across|versus|either|two projects|what lesson|in common)\b')
PERSON=re.compile(r"(?i)\b(?:i|my|me|we|our|us|you|your)\b")
LOW=set(terms('agent chat business sales customer voice demo time switch message example business name check price '
              'model tool ai improved earlier case different version part changed next quality input after idea client '
              'good enough follow step another those current point actually final company build two return will group'))
ADVICE_MARK=re.compile(r'(?i)\b(?:recommended|recommendation|try this|first choice|staged|should|step 1)\b')
FOLLOW=re.compile(r"(?i)\b(?:correction|i cannot|you could|you can|i would|instead|try|got it|misunderstood|"
                  r"suggest|recommend|next step|here are|it still|that.s right|yes|no|test|verify)\b")
NORMAL=re.compile(r'[^\W_]+',re.UNICODE)
MEASURE=re.compile(r'(?i)\b(\d+(?:\.\d+)?)[\s-]*(milliseconds?|seconds?|minutes?|hours?|days?|'
                   r'weeks?|months?|years?|pages?|people|users?|items?|calls?|images?|percent|ms|kg|mb|gb)\b')


def measures(text):
    return {(n,unit.lower().rstrip('s')) for n,unit in MEASURE.findall(text)}


def path_for(db):
    dbfile=db.execute('PRAGMA database_list').fetchone()[2]
    return Path(dbfile).resolve().with_name(FILE) if dbfile else None


def read(db):
    path=path_for(db)
    if not path or not available(db,'history_registry'):
        return None
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size>64_000_000:
            return None
        archive=json.loads(path.read_bytes())
        book=archive['payload']
        if (book['schema']!=SCHEMA or archive['digest']!=fingerprint(json_text(book))
                or book['stamp']!=stamp(db)):
            return None
        return book
    except (ValueError,KeyError,TypeError,OSError):
        return None


def normalized(text):
    return ' '+' '.join(NORMAL.findall(text.casefold()))+' '


def affinity(c,topic):
    if not topic:
        return 1
    if topic.strip().lower()==c['key']:
        return 100
    phrase=normalized(topic)
    query=set(terms(topic))
    hits=[]
    for word in c['terms']:
        keys=set(terms(word))
        if normalized(word) in phrase:
            hits.append(7 if len(word.split())>1 else 4)
        elif keys and keys<=query and (len(keys)>1 or len(word.split())==1):
            hits.append(5 if len(keys)>=2 else 2)
    return sum(sorted(hits,reverse=True)[:3])


def reviewed(db,book,window,scope,topic=''):
    cards=[]
    for c in book['cases']:
        score=affinity(c,topic)
        if not score or not window.includes(deadline(c['reviewed'])) or c['reviewed']>date_of(time.time()):
            continue
        if 'expires' in c and deadline(c['expires']) < (window.end if window.end is not None else time.time()):
            continue
        events=[]
        for e in c['events']:
            ref=checked(db,e,window,scope)
            if not ref:
                break
            events.append(dict(stage=e['stage'],source=ref['ref']))
        else:
            card={k:c[k] for k in ('key','reviewed',*FIELDS,*STATES)}
            if 'expires' in c:
                card['expires']=c['expires']
            card.update(timeline=events,through=events[-1]['source']['date'])
            cards.append((score,card))
    return sorted(cards,key=lambda t:-t[0])


def load_turn(db,e,window,scope):
    fields,tables,where=bounds(db)
    r=db.execute(f'SELECT {fields} FROM {tables} WHERE {where} AND m.chat_id=:chat AND m.node=:node',
                 dict(window.parameters,chat=e['chat_id'],node=e['node'],
                      scope='' if scope in ('auto','all') else scope)).fetchone()
    if not r:
        return None
    from decision_index import describe
    return r if describe(r)==e else None


def continuation(db,row,window,scope,query):
    """A new constraint or revised advice can immediately follow a reaction."""
    fields,tables,where=bounds(db)
    rows=db.execute(f'SELECT {fields} FROM {tables} WHERE {where} AND m.chat_id=:chat AND m.branch_position>:pos '
                    'ORDER BY m.branch_position LIMIT 2',
                    dict(window.parameters,chat=row['chat_id'],pos=row['pos'],
                         scope='' if scope in ('auto','all') else scope))
    last=row['created']
    for r in rows:
        if r['created']<last-120 or r['created']-last>2*86400:
            return
        skew=r['created']<last
        last=r['created']
        owner=r['role']=='user'
        if owner and len(r['text'])>650:
            return
        if not owner and len(r['text'])>24000:
            return
        choices=[s for s in parts(r) if s[0]<600]
        if not choices:
            return
        def priority(s):
            text=r['text'][s[0]:s[1]]
            return (3*bool(re.search(r'(?i)\b(?:correction|cannot|instead|however|still)\b',text))+
                    2*bool(FOLLOW.search(text))+min(4,len(query.intersection(s[3])))-s[0]/240)
        a,b,tag,ws,_=max(choices,key=priority)
        if not query.intersection(ws) and (owner or not FOLLOW.search(r['text'][a:b])):
            return
        try:
            event=point(r,a,b,'advice' if not owner else 'observation')
            ref=checked(db,event,window,scope)
        except ValueError:
            return
        if ref:
            yield dict(stage=('branch_next_clock_skew_' if skew else 'next_')+tag,source=ref['ref'])
        if not owner:
            return


def suggestions(db,book,window,scope,topic,limit=5):
    """Find potential responses first. Inspect assistant wording only inside the eligible window."""
    query=set(terms(topic))
    if topic.strip() and not query:
        return []
    rows=[]
    counts=Counter()
    for edge in book['leads']:
        if any(scope not in ('auto','all',e['origin']) or not window.includes(e['at'])
               for e in [edge['reply'],edge['response']]):
            continue
        hints=set(edge['hints']) if window.includes(edge['hint_time']) else set()
        words={t for span in edge['cues'] for t in span[3]}
        subjects=set(edge.get('subjects',[]))
        counts.update(words|hints|subjects)
        rows.append((edge,hints,words,subjects))
    weight={t:(.5 if t in LOW else 1)*math.log((len(rows)+2)/(counts[t]+1)) for t in query}
    def points(words):
        return sum(weight[t] for t in sorted(query.intersection(words)))
    ranked=[]
    for edge,hints,words,subjects in rows:
        match=query&(words|hints|subjects)
        if query and not match:
            continue
        score=points(words)*1.45+.55*points(hints-words)+.75*points(subjects-words)+.28*points(words&subjects)
        if query:
            cues={r[2] for r in edge['cues']}
            if cues & {'attempt','observation','correction'}:
                score+=2.5
            if len(match)>=3:
                score+=len(match)*.65
            if ('correction' in cues and re.search(r'(?i)\b(?:clarif\w+|mean|meant|misunderst\w+)\b',topic)
                    and query.intersection(words)-LOW):
                score+=8
            # Titles can be renamed. Use only as a weak, current-view topic
            # locator and never display them as evidence at an earlier cutoff.
            if not window.start and not window.end:
                meta=db.execute('SELECT title FROM chats WHERE id=? AND private=0',
                                (edge['response']['chat_id'],)).fetchone()
                names=set(terms(meta[0][:160]))&query-LOW if meta else set()
                if len(names)>=2 and names&words:
                    score+=min(9,points(names))
        ranked.append((score,edge['response']['at'],edge,match))
    options=[]
    for score,when,edge,match in sorted(ranked,key=lambda x:(-x[0],-x[1]))[:max(14,limit*2)]:
        reply=load_turn(db,edge['reply'],window,scope)
        response=load_turn(db,edge['response'],window,scope)
        if not reply or not response:
            continue
        candidates=list(parts(reply))
        if not candidates:
            continue
        def utility(s):
            fragment=reply['text'][s[0]:s[1]]
            return (points(s[3])+points(s[4])*.15+(4 if s[2] in ('advice','agent_report') else 0)
                    +3*bool(ADVICE_MARK.search(fragment))+2*(s[0]<650)
                    +4*bool('|' in fragment and re.search(r'[$€£₹]\d',fragment))
                    -4*('\ue200' in fragment)-min(1,s[0]/2000))
        a,b,stage,ws,focus=max(candidates,key=utility)
        attempting=bool(re.search(r"(?i)\b(?:did i (?:follow|try|test|implement)|after applying|already done|i tried)\b",topic))
        x,y,cue,_,_=max(edge['cues'],key=lambda s:points(s[3])+.5*points(s[4])+.001*(s[1]-s[0])
                         +3*(attempting and s[2]=='attempt'))
        pair=[]
        for row,l,h,tag,role in ((reply,a,b,stage,'advice'),(response,x,y,cue,'account')):
            try:
                ref=checked(db,point(row,l,h,'advice' if role=='advice' else 'observation'),window,scope)
            except ValueError:
                break
            if not ref:
                break
            pair.append(dict(stage='possible_'+tag,source=ref['ref']))
        if len(pair)!=2:
            continue
        strength=score+.4*points(ws)
        if 'question' in {s[2] for s in edge['cues']} and re.search(r'(?i)\b(?:ask\w*|test|verify|verified)\b',topic):
            strength+=6
        overlap=match|query.intersection(ws)
        # A shared duration, count or generic adjective cannot identify a project.
        specific={t for t in overlap if t not in LOW and not t.isdigit()}
        if query and not specific:
            continue
        if query:
            actual=set(terms(pair[1]['source']['text']))|set(ws)
            if not any(not w.isdigit() for w in actual & query - LOW):
                continue
            strength+=1.5*len(actual & query - LOW)+9*(attempting and cue=='attempt')
            # An exact value AND unit attached to the right subject identifies a
            # particular trial better than a bare number anywhere in the thread.
            if measures(topic)&measures(reply['text'][a:b]+' '+response['text'][x:y]):
                strength+=7
            if (cue=='correction' and re.search(r'(?i)\b(?:clarif\w*|mean|meant)\b',topic)
                    and re.search(r'(?i)\b(?:meant|mean|misunderstood|clarify)\b',response['text'][x:y])):
                strength+=6
        if query and (len(overlap)<2 and strength<6):
            continue
        # Carry a complementary line where one long reply contains a proposed
        # option in one section and its constraints in another.
        extra=[s for s in candidates if (s[1]<=a or s[0]>=b) and query.intersection(s[3])-set(ws)]
        if extra:
            extra.sort(key=lambda s:-(points(set(s[3])-set(ws))+.65*utility(s)))
            lo,hi,label,keys,_=extra[0]
            if len(set(keys)&query)>=2 and utility(extra[0])>=4:
                try:
                    other=checked(db,point(reply,lo,hi,'advice'),window,scope)
                except ValueError:
                    other=None
                if other:
                    pair.insert(int(lo>a),dict(stage='possible_'+label,source=other['ref']))
        if len(pair)==2 and a>240:
            # A definition in the opening of an answer may be essential to
            # understanding the recommendation or correction that follows it.
            intros=[s for s in candidates if s[0]<100 and s[1]<=a and len(query.intersection(s[3]))>=2]
            if intros:
                lo,hi,label,_,_=max(intros,key=utility)
                try:
                    opening=checked(db,point(reply,lo,hi,'advice'),window,scope)
                except ValueError:
                    opening=None
                if opening:
                    pair.insert(0,dict(stage='opening_context',source=opening['ref']))
        options.append((strength,edge['family'],dict(timeline=pair,status='unreviewed'),response))
    seen=set()
    out=[]
    for score,family,item,r in sorted(options,key=lambda t:-t[0]):
        if family not in seen:
            seen.add(family)
            item['timeline'].extend(continuation(db,r,window,scope,query))
            out.append((score,item))
        if len(out)>=limit:
            break
    return out


def history(db,topic='',view='reviewed',since='',as_of='',source='all',limit=2,offset=0):
    from decision_review import OPT_OUT
    window=Window(since,as_of)
    if OPT_OUT.search(topic):
        return dict(status='skip',results=[])
    book=read(db)
    if not book:
        return dict(status='unavailable',results=[],instructions='Check the original source or refresh the companion.')
    if view=='predictions':
        from decision_journal import read as journal
        return journal(db,book,window,source,topic,offset,limit)
    out=dict(view=view,instructions=GUIDE,since=window.since,as_of=window.as_of,source=source)
    if view=='leads':
        out['instructions']=LEADS+' '+GUIDE
        values=[a for _,a in suggestions(db,book,window,source,topic,offset+limit+1)]
    else:
        cards=[a for _,a in reviewed(db,book,window,source,'' if view=='comparisons' else topic)]
        if view=='comparisons':
            visible={c['key']:c for c in cards}
            values=[dict(p,records=[visible[k] for k in p['cases']]) for p in book['comparisons']
                    if all(k in visible for k in p['cases']) and
                    any(affinity(c,topic) for c in book['cases'] if c['key'] in p['cases'])]
        else:
            values=[c for c in cards if view!='open' or c['result']=='unknown' or c['execution']=='unconfirmed']
            out['index']=[{k:c[k] for k in ('key','subject','through','assessment','result')} for c in values]
        out['matches']=len(values)
    if source=='all' and not since and not as_of:
        out['coverage']=book['census']
    return dict(out,status='available' if values else 'no_match',results=values[offset:offset+limit],
                next_offset=offset+limit if offset+limit<len(values) else None)


def pack_cards(task,cards,lesson=None):
    """Publish whole records only. No interpretation can survive losing its limits."""
    pack=Pack(task,[],max(p['source']['date'] for c in cards for p in c['timeline']),'advice_review')
    value=pack.value
    value['instructions']=GUIDE
    lead=any(c.get('status')=='unreviewed' for c in cards)
    value['decision_history']=[]
    if lesson:
        value['transfer']=lesson
    review=value['decision_review']=dict(status='advice_review',guidance=LEADS if lead else GUIDE,priorities=[],roles={})
    for c in cards:
        compact={k:v for k,v in c.items() if k!='timeline'}
        compact['events']=[]
        value['decision_history'].append(compact)
        for event in c['timeline']:
            if not pack.add('archive_evidence',dict(selection=event['stage']),[event['source']]):
                return None
            sid=value['archive_evidence'][-1]['evidence'][0]
            compact['events'].append(dict(stage=event['stage'],id=sid))
            if sid not in review['priorities']:
                review['priorities'].append(sid)
            review['roles'][sid]=event['stage']
    return value if len(json_text(value))<=task.max_chars else None


def recent_advice(db,book,window,scope,text):
    """An as-of question can end after advice but before any user response exists."""
    if not window.end or not re.search(r'(?i)\b(?:advice|recommend\w*|suggest\w*)\b',text):
        return None
    rows,tables,where=bounds(db)
    query=set(terms(text))
    best=None
    for row in db.execute(f'SELECT {rows} FROM {tables} WHERE {where} AND m.role="assistant" '
                          'ORDER BY created DESC,m.rowid DESC LIMIT 18',
                          dict(window.parameters,scope='' if scope in ('auto','all') else scope,chat='')):
        if (window.end-row['created']>86400 or row['chat_id'] in book['exclusions']
                or len(row['text'])>40000):
            continue
        matches=query & set(terms(row['text'][:12000]))
        if len(matches)<2 or len(matches)<.45*len(query):
            continue
        for a,b,label,words,_ in parts(row):
            if label!='advice' or not matches.intersection(words):
                continue
            score=(len(matches),len(matches&set(words)),row['created'],-a)
            if best and score<=best[0]:
                continue
            try:
                item=checked(db,point(row,a,b,'advice'),window,scope)
            except ValueError:
                continue
            if item:
                best=(score,item['ref'])
    if best:
        return dict(status='unreviewed',timeline=[dict(stage='possible_advice',source=best[1])])


def audit_conclusions(draft,packet):
    """Flag overclaims about causation, untested advice or a result in the wrong context."""
    from advice_check import audit
    flags=audit(draft,packet['sources'])
    risks=[]
    claims=[s for s in re.split(r'[.?!\n]',draft) if not re.search(
        r"(?i)\b(?:no evidence|cannot|won.t|not|isn.t|unclear|unconfirmed|unknown|never|can.t|unsure)\b",s)]
    for text in claims:
        if re.search(r"(?i)\b(?:proves?|caused|because you followed|thanks to (?:my|the) advice|"
                     r"directly led to|guarantees?|definitely worked)\b",text):
            risks.append('Timing alone cannot establish that the advice caused the outcome.')
        if any(c.get('result','unknown')=='unknown' for c in packet['decision_history']) and re.search(
                r"(?i)\b(?:it worked|was effective|was a success|paid off|achieved|converted|confirmed success)\b",text):
            risks.append('An outcome is missing. Identify the confirming observation.')
        if any(c.get('execution')=='unconfirmed' for c in packet['decision_history']) and re.search(
                r"(?i)\b(?:you implemented|you did|you adopted|you followed|you completed)\b",text):
            risks.append('Check adoption. The evidence includes an unconfirmed action.')
    if risks:
        flags.update(review_needed=True,advice_overclaims=list(dict.fromkeys(risks)))
    return flags


def automatic(db,task,scope):
    from decision_review import OPT_OUT
    text=task.text
    if (task.project or OPT_OUT.search(text) or not INTEREST.search(text)
            or not (PERSON.search(text) or re.search(r'(?i)\b(?:the assistant|your advice)\b',text))
            or len(text)>1300):
        return None
    # Leave forward planning, project instructions and broad requests for the
    # normal cross-project reader unless a specific past decision is in question.
    if not re.search(r"(?i)\b(?:did|had|was|were|worked|following|learned|after|accepted|"
                     r"applied|approved|confirmed|rejected|tried|worth repeating|remember|previously|last time|"
                     r"advice (?:help|work)|what (?:changed|happened|lesson))\b",text):
        return None
    if re.search(r'(?i)\b(?:per project|deliverables?|hand.?off|each project|two things|one is .{1,100}other)\b',text):
        return None
    window=Window(as_of=task.as_of)
    book=read(db)
    if not book:
        return None
    matches=reviewed(db,book,window,scope,text)
    if matches and matches[0][0]>=4:
        if COMPARE.search(text):
            both=[c for score,c in matches if score>=4][:2]
            if len(both)==2:
                lesson=next((p for p in book['comparisons'] if set(p['cases'])=={c['key'] for c in both}),None)
                return pack_cards(task,both,lesson)
            if not re.search(r'(?i)\bboth\b',text):
                return None
        if (len(matches)==1 or matches[1][0]<4 or matches[1][0]<matches[0][0]*.32):
            return pack_cards(task,[matches[0][1]])
    leads=suggestions(db,book,window,scope,text,3)
    recent=recent_advice(db,book,window,scope,text)
    if recent:
        anchor=recent['timeline'][0]['source']['chat_id']
        same=[a for _,a in leads if a['timeline'][0]['source']['chat_id']==anchor]
        return pack_cards(task,same[:1] or [recent])
    if leads and leads[0][0]>=14:
        top=leads[0][1]
        matched=set(terms(text))&set(terms(' '.join(p['source']['text'] for p in top['timeline'])))
        clarification=(any('correction' in e['stage'] for e in top['timeline'])
                       and re.search(r'(?i)\b(?:clarif\w+|meant|misunderst\w+)\b',text))
        if len(matched)>=min(3,len(terms(text))) or (clarification and len(matched)>=1):
            return pack_cards(task,[top])
    if re.search(r"(?i)\b(?:following|followed|taking|took) (?:your|the) (?:advice|recommendation)\b",text):
        empty=Pack(task,[],None,'insufficient_evidence').value
        empty['instructions']='No well-matched follow-up. Do not assume the advice, action or result occurred.'
        empty['decision_review']=dict(status='insufficient_evidence',priorities=[],roles={},guidance=empty['instructions'])
        return empty
    return None
