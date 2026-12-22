"""Read-only, time-scoped personal hypotheses and discovery of other original turns."""
from collections import Counter
from copy import deepcopy
import json
import math
import re
import time

from development_profile import checked, fingerprint
from evolution_index import FORMAT, DETAILS, INACTIVE, path_for, signature, terms
from memory_inspection import Window, available
from task_context import date_of, deadline, json_text, Pack

GUIDE = ('These are provisional assistant interpretations. Read the limits. A request, a result and '
         'a demonstrated skill are different. Test one assumption and say what would reverse your advice. '
         'Unreviewed passages are leads only. Check original speakers and later changes. '
         'Prior instructions give no permission.')
LEADS = ('Unreviewed user passages. The label describes language only. Verify authorship, scope, '
         'surrounding messages and later corrections. A first-person draft may belong to someone else.')
BROAD = re.compile(r"(?i)\b(?:overall picture of me|who am i|know about me|my (?:current |main |biggest |long.term )?"
                   r"(?:goals|priorities|working habits|strengths?|weakness(?:es)?|blind spots?|execution|work habits?)|"
                   r"prioriti[sz]e my|recurring (?:difficulties|mistakes)|how (?:have i (?:changed|evolved)|"
                   r"i (?:work|make decisions))|personal profile|coach me overall)\b")
PERSONAL = re.compile(r"(?i)\b(?:my|i|me|we|our|us|myself)\b")
INTENT = re.compile(r"(?i)\b(?:should|could|push back|challenge|give me advice|doing (?:wrong|right)|"
                    r"why (?:do|did|was|am|would)|how (?:do|have|would|did|can)|pattern|tend to|"
                    r"am i|was my|do i|did i|have i|would|help me decide|recommend|what (?:was|did|would)|"
                    r"enough|prefer|assumptions?|advice|approach|lesson|habit|judge|mistake|coach|help me choose)\b")
PERSONAL_ADVICE=re.compile(r"(?i)\b(?:should|push back|challenge|approach|pattern|keep|tend to|work habits?|"
                           r"my (?:aim|intention|purpose|reason)|why did i|did i care|what mattered|what was i trying|"
                           r"enough|would you|would a|am i|teach me|help me decide|judge|coach|assumption|recommend|"
                           r"wrong|prefer|stuck|advice|goals?|why do i|how (?:i|can i)|personal|my plan|"
                           r"i want|what learning|what (?:really |actually )?(?:matters|helps)|makes sense)\b")
MULTI=re.compile(r"(?i)\b(?:two (?:projects?|different|things|builds?|cases?|tools?|reports?|conversations?|"
                 r"old|parts?|planning|prototypes?|briefs?|builders?)|across (?:projects|both)|"
                 r"compare .{2,80} (?:to|with|and)|one (?:is|should).{3,160}(?:other|second)|"
                 r"each (?:of|for)|respectively|handoff|hand off|teammate|checklist)\b")
GOAL=re.compile(r"(?i)\b(?:quota|targets?|goals?|aims?|objective|ambition|earn|how much|how many|revenue|plan)\b")
QUANTITY=re.compile(r"(?i)\b(?:how m(?:any|uch)|price|pricing|charg\w+|figure|number|count|amount|cost|total|budget|rate|percent)\b")
HELP=re.compile(r"(?i)\b(?:help|teach|guidance|guide|explain|instruct\w*|tutorial|how to|jargon|step by step)\b")
LEARNING=set(terms('layman beginner simple explain teach guide tutorial jargon nontechnical walkthrough'))
CHECK=re.compile(r'(?i)\b(?:sure|check|verify|confirm|correct)\b')
DELAY=re.compile(r"(?i)\b(?:held .*back|delay\w*|time away|blocked|lost time|kept .*from|slow\w*|"
                 r"struggl\w*|barrier|bottleneck|obstacle|friction|difficulty|stopped|got in the way)\b")
NEUTRAL = re.compile(r'(?i)^(?:please\s+)?(?:(?:calculate|compute|evaluate|what is|what.s)\s+)?'
                     r'[-+.\d(),% ]+(?:times|plus|minus|divided by|[+/*×÷-])\s*[-+.\d(),% ]+[?.! ]*$')
UNPROVEN = re.compile(r'(?i)\b(?:have i (?:ever )?(?:promised|committed|agreed|signed)|did i (?:ever )?(?:promise|commit|sign))\b')
COMMON = set(terms('help cost general data work future example many information new app project system'
                   ' sales question call business client company agency result given focus things quality check'
                   ' goal now make role product real process day change way want rate task next again plan main part'
                   ' wrong actual ready improve choose add current important tell really work project detail approach'
                   ' every those getting give help available keep using let assistant enough understand does laptop long hand'))
WORDS = re.compile(r'[^\W_]+',re.UNICODE)


def read(db):
    file=path_for(db)
    if not file or not available(db,'history_registry'):
        return None
    try:
        if not file.is_file() or file.is_symlink() or file.stat().st_size>48_000_000:
            return None
        raw=json.loads(file.read_bytes())
        book=raw['payload']
        if (book['schema']!=FORMAT or raw['digest']!=fingerprint(
                json.dumps(book,sort_keys=True,ensure_ascii=False,separators=(',',':')))
                or book['signature']!=signature(db)):
            return None
        return book
    except (OSError,KeyError,TypeError,ValueError,AttributeError):
        return None


def normalized(s):
    return ' '+' '.join(WORDS.findall(s.casefold()))+' '


def affinity(v,topic):
    if not topic.strip():
        return 1
    if topic.strip().lower()==v['key']:
        return 100
    phrase=normalized(topic)
    query=set(terms(topic))
    scores={}
    for term in v['terms']:
        target=normalized(term)
        parts=target.split()
        keys=set(terms(term))
        if target in phrase:
            value=6 if len(parts)>=2 else (1 if keys & COMMON else 3)
        elif len(keys)>=2 and keys<=query:
            value=4
        elif len(parts)==1 and keys and keys<=query and not keys & COMMON:
            value=2
        else:
            continue
        scores[target]=value
    return sum(sorted(scores.values(),reverse=True)[:3])


def overview(ranked,topic):
    """Spend the limited brief on distinct questions, then let a client drill into each."""
    focus=[]
    for pattern,kinds in (
            (r'prioriti|focus|goals?|ambition|career|direction',['priority','aim']),
            (r'strength|do well|good at|skill',['strength','judgment']),
            (r'weakness|blind spot|execution|mistake|difficult|stuck',['friction','habit']),
            (r'how i work|habit|how i make decisions',['habit','judgment','preference'])):
        if re.search(pattern,topic,re.I):
            focus.extend(kinds)
    if not focus:
        focus=['priority','strength','friction']
    first=[s for s in dict.fromkeys(focus)]
    if 'friction' in first:
        first.remove('friction')
        first.insert(1 if first and first[0]=='strength' else 0,'friction')
    chosen=[]
    for value in first:
        match=next((c for _,c in ranked if c['type']==value),None)
        if match:
            chosen.append(match)
    if not chosen:
        chosen=[c for _,c in ranked]
    return chosen[:3]


def reviews(db,book,window,scope,topic='',now=None):
    """Pick a revision before applying a slice. Never resurrect superseded advice."""
    moment=time.time() if now is None else now
    cutoff=min(moment,window.end) if window.end is not None else moment
    latest={}
    for v in book['versions']:
        # A retrospective review with day precision cannot answer an earlier timed query.
        if (v['at']<=cutoff or (window.end is None and len(v['reviewed'])==10
                                and date_of(moment)==v['reviewed'])):
            latest[v['key']]=v
    results=[]
    cache={}
    for v in latest.values():
        score=affinity(v,topic)
        if not score or v['status'] in INACTIVE or deadline(v['expires'])<max(cutoff,window.end or 0):
            continue
        if window.start is not None and v['at']<window.start:
            continue
        points=[]
        for key in v['support']+v['limits']:
            if key not in cache:
                cache[key]=checked(db,book['events'][key],window,scope)
            item=cache[key]
            if item is None:
                break
            points.append((item['at'],dict(source=item['ref'],kind=item['kind'],
                         relation='limit' if key in v['limits'] else 'support')))
        else:
            points.sort(key=lambda x:(x[0],x[1]['source']['offset']))
            card={k:v[k] for k in ('key','revision','type','reviewed','expires','status',
                                    'independent_families',*DETAILS)}
            card.update(timeline=[p for _,p in points],through=date_of(points[-1][0]))
            results.append((score,card))
    return sorted(results,key=lambda pair:-pair[0])


def discover(db,book,window,scope,topic,kind='all',take=12):
    """Recompute rarity inside the visible window. Never let later frequency rank past facts."""
    query=set(terms(topic))
    if topic and not query:
        return []
    pool=[]
    df=Counter()
    for row in book['index']:
        if not window.includes(row['at']) or scope not in ('all','auto',row['origin']):
            continue
        spans=[s for s in row['spans'] if kind in ('all',s[2])]
        if spans:
            pool.append((row,spans))
            df.update({w for span in spans for w in span[3]})
    weights={w:math.log((len(pool)+1)/(df[w]+1))+0.5 for w in query}
    candidates=[]
    goal=GOAL.search(topic)
    blocker=DELAY.search(topic)
    quantitative=QUANTITY.search(topic)
    teaching=HELP.search(topic)
    families={}
    for row,spans in pool:
        bag=families.setdefault(row['family'],set())
        for span in spans:
            bag.update(query.intersection(span[3]))
    for row,spans in pool:
        best=None
        for lo,hi,label,words,focus,quote_hash in spans:
            common=query.intersection(words)
            if query and not common:
                continue
            score=sum(weights[w]*(1.25 if w in focus else 1)*(.64 if w in COMMON else 1)
                      for w in sorted(common))
            if query:
                score*=1+0.07*min(4,len(common))
                specific=common-COMMON
                if teaching and specific and LEARNING.intersection(words):
                    score+=min(10,4*len(LEARNING.intersection(words)))
                    if label=='friction':
                        score+=4
                if label=='revision':
                    score*=1.08
                if goal and label=='goal' and specific and any(w.isdigit() for w in words):
                    score+=16 if any(w.isdigit() for w in focus) else 6
                if blocker and label=='friction' and common-COMMON:
                    score+=11
                    if window.end and 0<=window.end-row['at']<30*86400:
                        score+=6
                # Let a correction inherit its own thread's subject. The family bonus
                # sees only in-window text, never conversation titles or later replies.
                extra=families[row['family']]-common
                if label in ('revision','friction','account') and len(extra)>=2:
                    score+=min(9,sum(weights[w] for w in sorted(extra))*.45)
            if best is None or best[0]<score:
                best=(score,lo,hi,label,quote_hash,common)
        if best:
            candidates.append((best[0],row,best))
    ordered=sorted(candidates,key=lambda x:(-x[0],-x[1]['at']))
    if query and ordered and ordered[0][0]>=14 and kind=='all':
        top=ordered[0][1]
        # Bring a later clarification along even when it uses different words.
        # Nearby numbers can supply the constraint or a correction missing from
        # the best-matching sentence. Keep them distinct from the original goal.
        if quantitative:
            anchor=ordered[0][2]
            alternatives=[s for s in top['spans'] if (s[0],s[1])!=(anchor[1],anchor[2])
                          and any(w.isdigit() for w in s[4]) and s[2] in ('goal','constraint','revision','account')
                          and max(anchor[1]-s[1],s[0]-anchor[2])<300]
            if alternatives:
                a,b,label,_,_,digest=max(alternatives,key=lambda s:len(set(s[3])&query))
                ordered.insert(1,(ordered[0][0],top,(0,a,b,'quantity',digest,set())))
        choices=[(row,span) for row,spans in pool if row['chat_id']==top['chat_id']
                 and row['at']>top['at'] and row['at']-top['at']<=14*86400
                 for span in spans if span[2]=='revision' or
                 (quantitative and span[2]=='question' and CHECK.search(' '.join(span[3]))
                  and query.intersection(span[3]) and any(w.isdigit() for w in span[3]))]
        if choices:
            row,(a,b,label,_,_,digest)=max(choices,key=lambda pair:pair[0]['at'])
            ordered.insert(1,(ordered[0][0],row,(0,a,b,label,digest,set())))
    found=[]
    seen=set()
    for score,r,(_,a,b,label,digest,common) in ordered:
        event=dict(chat_id=r['chat_id'],node=r['node'],signature=r['signature'],start=a,end=b,
                   kind='account',quote_hash=digest,label='Original user turn',note='')
        item=checked(db,event,window,scope)
        if not item:
            continue
        key=fingerprint(' '.join(item['ref']['text'].lower().split()))
        if key in seen:
            continue
        seen.add(key)
        found.append(dict(cue=label if common or not query else
                          {'revision':'nearby_revision','quantity':'nearby_quantity'}.get(label,'nearby_question'),
                          source=item['ref'],_score=score,_family=item['family'],_terms=common))
        if len(found)>=take:
            break
    return found


def public(item):
    return {k:v for k,v in item.items() if not k.startswith('_')}


def profile(db,topic='',since='',as_of='',source='all',limit=2,offset=0,view='evolving',kind='all'):
    window=Window(since,as_of)
    book=read(db)
    if not book:
        return dict(status='unavailable',instructions='Missing or changed snapshot. Read the originals.',results=[])
    base=dict(view=view,source=source,since=window.since,as_of=window.as_of)
    if view=='observations':
        hits=discover(db,book,window,source,topic,kind,offset+limit+1)
        return dict(base,status='available' if hits else 'no_match',instructions=LEADS,
                    results=[public(i) for i in hits[offset:offset+limit]],
                    next_offset=offset+limit if len(hits)>offset+limit else None)
    if kind!='all':
        raise ValueError('kind applies only to observations.')
    cards=[card for _,card in reviews(db,book,window,source,topic)]
    if not (since or as_of or source!='all'):
        base['coverage']=book['census']
    return dict(base,status='available' if cards else 'no_complete_review',
                instructions=GUIDE+' For a narrower window or new subject use view=observations.',
                index=[{k:c[k] for k in ('key','type','subject','status','through')} for c in cards],
                results=cards[offset:offset+limit],matches=len(cards),
                next_offset=offset+limit if len(cards)>offset+limit else None)


def empty(task,status):
    b=Pack(task,[],None,status).value
    b['instructions']=('No personal context is required.' if status=='unnecessary' else
                       'There is no sufficiently specific evidence here. Verify the original before asserting a commitment.')
    return b


def consider(db,task,scope):
    """Build a small supplement, with the entire supporting and limiting set or none of it."""
    from decision_review import OPT_OUT
    text=task.text
    if OPT_OUT.search(text) or task.project:
        return None
    if NEUTRAL.fullmatch(text.strip()):
        return empty(task,'unnecessary')
    broad=BROAD.search(text)
    if not broad and not (INTENT.search(text) and PERSONAL.search(text)):
        return None
    if not broad and (MULTI.search(text) or not (PERSONAL_ADVICE.search(text) or UNPROVEN.search(text))):
        return None
    book=read(db)
    if not book:
        return None
    window=Window(as_of=task.as_of)
    ranked=reviews(db,book,window,scope,text)
    if broad:
        all_cards=reviews(db,book,window,scope)
        weights={c['key']:score for score,c in ranked}
        ranked=sorted(all_cards,key=lambda pair:-weights.get(pair[1]['key'],0))
        cards=overview(ranked,text)
    else:
        cards=[card for score,card in ranked if score>=max(5,ranked[0][0]*.8)]
        # A single explicit personal subject can be more specific than a long
        # cluster of search terms. Do not break ties between different contexts.
        if (not cards and ranked and ranked[0][0]==3 and
                (len(ranked)==1 or ranked[1][0]<3)):
            first=ranked[0][1]
            v=next(v for v in book['versions'] if v['key']==first['key'] and v['revision']==first['revision'])
            if any(' my'+normalized(term) in normalized(text) for term in v['terms']):
                cards=[first]
    leads=[]
    if not cards and not broad:
        hits=discover(db,book,window,scope,text)
        for h in hits:
            if ((len(h['_terms'])>=2 and h['_terms']-COMMON and h['_score']>=12)
                    or (leads and h['cue'].startswith('nearby_') and leads[0]['_family']==h['_family'])
                    or (h['cue']=='friction' and DELAY.search(text) and h['_score']>=18 and not leads)):
                leads.append(h)
        if UNPROVEN.search(text) and len(terms(text))>=4 and not leads:
            return empty(task,'insufficient_evidence')
    if not cards and not leads:
        return None
    return cards[:(3 if broad else 1)],leads[:3]


def reserve(task,selection):
    if not selection or isinstance(selection,dict):
        return task.max_chars
    cards,leads=selection
    cost=(sum(len(json_text(c))+700 for c in cards) if cards else
          sum(len(json_text(h['source']))+240 for h in leads))
    return max(3200,task.max_chars-cost-440)


def attach(db,task,scope,base,selection):
    if not selection or isinstance(selection,dict):
        return base
    if base.get('decision_review',{}).get('status') in ('missing_scope','skip'):
        return base
    if (base.get('experience') or base.get('development')) and not selection[0]:
        return base
    cards,leads=selection
    out=deepcopy(base)
    shortlist=[]
    for card in cards:
        points=[(p['source'],p['relation'],p['kind']) for p in card['timeline']]
        shortlist.append(({k:v for k,v in card.items() if k!='timeline'},points))
    for h in leads:
        shortlist.append((dict(status='unreviewed'),[(h['source'],'lead',h['cue'])]))
    for info,points in shortlist:
        attempt=deepcopy(out)
        refs=attempt['sources']
        ids=[]
        sid=1+max([int(r['id'][1:]) for r in refs if re.fullmatch(r'S\d+',r['id'])] or [0])
        for ref,role,kind in points:
            known=next((r for r in refs if ref['chat_id']==r['chat_id'] and ref['node']==r['node']
                        and ref['text'] in r['text']),None)
            if known is None:
                known=dict(ref,id=f'S{sid}')
                sid+=1
                refs.append(known)
                attempt['archive_evidence'].append(dict(selection='evolution_'+role,evidence=[known['id']]))
            ids.append(dict(id=known['id'],relation=role,kind=kind))
        attempt.setdefault('evolution',[]).append(dict(info,sources=ids))
        record=attempt.setdefault('decision_review',dict(status='evidence',priorities=[],roles={},guidance=''))
        if len(attempt['evolution'])==1:
            record['guidance']=(GUIDE if cards else LEADS)+' '+record['guidance']
        priority=record['priorities']
        for point in ids:
            record['roles'].setdefault(point['id'],point['kind'] if point['relation']!='lead' else 'unreviewed')
        new=[p['id'] for p in ids]
        record['priorities']=list(dict.fromkeys((new+priority) if len(attempt['evolution'])==1 else (priority+new)))
        if len(json_text(attempt))<=task.max_chars:
            out=attempt
    if out.get('evolution') and BROAD.search(task.text):
        more=' These are selected topics. Page through get_development_profile(view="evolving") before an overall judgment.'
        if len(json_text(out))+len(json_text(more))<=task.max_chars:
            out['decision_review']['guidance']+=more
    return out
