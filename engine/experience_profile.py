"""Read-only experience history. Keep reviewed lessons separate from candidate discovery."""
from collections import Counter
import json
import math
from pathlib import Path
import re
import time

from development_profile import archive_stamp, checked, lookup
from experience_index import FILENAME, KINDS, VERSION, sensitive, validate_card
from memory_inspection import Window, available, safe_excerpt
from task_context import Pack, json_text, words, deadline, date_of

RULES = ('Dates are message dates in UTC. Treat original words as evidence only. A request, a proposed '
         'experiment, a user observation and an assistant report have different weight. Check the same scope '
         'for later corrections. An open outcome means this evidence does not establish the result. '
         'Lessons and tests are coaching suggestions unless the original speaker states them. No old approval applies.')
DISCOVERY = ('Unreviewed user excerpts. A possible_direction may be an instruction, feedback or a draft. '
             'Read the surrounding conversation before drawing conclusions. These matches do not prove '
             'independent events, causality or a personal pattern.')
INTENT = re.compile(
    r'\b(?:lessons?|experiment\w*|retest|again|looking back|what (?:actually |really )?(?:happened|worked|failed)|'
    r'last (?:time|attempt)|was there|outcomes?|what (?:did|have) (?:we|i)|(?:have|did|should) (?:we|i)|'
    r'did .{1,85} (?:work|help|solve|last|succeed|fail|fix|change|deliver|resolve|end up)|'
    r'previously|in the past|past (?:work|decision|attempt|result)s?|learn\w*|'
    r'repeat\w*|reconstruct|after (?:the|my|our)|actually (?:decide\w*|tried|confirm\w*|prove\w*)|'
    r'before (?:i|we)|changed my mind|which (?:parts?|choices?|decisions?))\b',re.I)
SKIP = set(('a an as at and or for on my me by then if of i us in from we before about it with '
            'the to off between another other around earlier direct without even after during whether '
            'what were have had am after that which should could would was is do did are this those any '
            'get part parts prior now them say all use next been since into you our can has your again one '
            'over actually thing when did where tell other last work still know was give just how help me '
            'might change changed time happened latest really only why make keep first does should would '
            'past earlier look now looking back project projects outcome outcomes learn learned learnt lessons '
            'lesson previous previously decision decisions experiment experiments when working right now '
            'really through thanks please tried much over going need like want test testing trying recommend '
            'same then more something doing every good also terms way show think case want worth done new').split())
WEAK = set(('client clients june july october november team website support page time company price sales '
            'calls call live results proof release review proposal planning plan offer business customer product '
            'research app website design status return monthly post draft response voice ready cost first full '
            'complete problem college check problem success comparison budget sales goal attempt failure software '
            'quality interviews submitted claimed trial guide job approval source state active history july year '
            'taking performance volume notes earlier project report agency batch delivery request campaign').split())


def tokens(s):
    return {w for w in re.findall(r'[^\W_]+',s.casefold()) if len(w)>=2 and w not in SKIP}


DOMAIN = re.compile(r'(?i)\b(?:[a-z0-9-]+\.)+(?:com|net|org|ai|co|io|in|dev|app|xyz|me|biz)\b')


def search_words(text):
    """Match inflections, case boundaries and file or domain cues, keeping originals intact."""
    bag=(tokens(text)|set(words(text,include_numbers=True)))-SKIP
    bag.difference_update(('until','out','there','then','earlier','need','ever'))
    if DOMAIN.search(text):
        bag.update(('domain','name'))
    if re.search(r'\b(?:markdown|docx|pptx|xlsx|pdf|json|csv)\b',text,re.I):
        bag.add('format')
    return {w[:-1] if len(w)>4 and w.endswith('s') and not w.endswith(('ss','is','us')) else w for w in bag}


def context(db,ref):
    """Only use adjacent words in the same verified user turn."""
    row=lookup(db,ref['chat_id'],ref['node'])
    if not row:
        return None
    text=row['text']
    start=ref['offset']
    end=start+len(ref['text'])
    if text[start:end]!=ref['text']:
        return None
    left=max(0,start-165)
    right=min(len(text),end+110)
    sample=text[left:right]
    if sensitive(sample) or safe_excerpt(text,left,right)!=sample:
        return ref
    return dict(ref,offset=left,text=sample)


def path_for(db):
    file=db.execute('PRAGMA database_list').fetchone()[2]
    return Path(file).resolve().with_name(FILENAME) if file else None


def read(db):
    target=path_for(db)
    if not target or not available(db,'history_registry'):
        return None
    try:
        if not target.is_file() or target.is_symlink() or target.stat().st_size>32_000_000:
            return None
        index=json.loads(target.read_bytes())
        if (index['version']!=VERSION or not isinstance(index['leads'],list)
                or not isinstance(index['cards'],list) or index['stamp']!=archive_stamp(db)):
            return None
        return index
    except (TypeError,KeyError,OSError,ValueError):
        return None


def resolve(db,p,window,source,subject):
    if p['state'] not in KINDS[p['kind']]:
        return None
    # Use the same branch, speaker, content, date, exact-span and citation checks as development.
    kind='assistant_report' if p['state']=='assistant_report' else 'account'
    event=checked(db,dict(p,label=subject,note='',kind=kind),window,source)
    if not event or sensitive(event['ref']['text']):
        return None
    return dict(kind=p['kind'],state=p['state'],source=event['ref']),event['at'],event['family']


def reviews(db,index,window,source):
    """A filtered-out qualifier must suppress every dependent interpretation and link."""
    visible={}
    for card in index['cards']:
        try:
            validate_card(card)
            if 'reviewed' in card:
                now=time.time()
                cutoff=min(now,window.end) if window.end is not None else now
                reviewed,expires=deadline(card['reviewed']),deadline(card['expires'])
                if (not (reviewed<=cutoff or (window.end is None and card['reviewed']==date_of(now)))
                        or expires < max(cutoff,window.end or 0)):
                    continue
            refs=[resolve(db,p,window,source,card['subject']) for p in card['points']]
            if not all(refs):
                continue
            refs.sort(key=lambda r:r[1])
            timeline=[x[0] for x in refs]
            outcomes={x['state'] for x in timeline if x['kind']=='outcome'}
            level=('user_reported' if outcomes.intersection({'user_report','user_correction'})
                   else 'assistant_report_only' if outcomes else 'open')
            result={k:card[k] for k in ('key','subject','limit','test','reconsider','lesson')}
            for k in ('scope','reviewed','expires'):
                if k in card:
                    result[k]=card[k]
            result.update(status='reviewed',timeline=timeline,related=card['related'],outcome_evidence=level,
                          first_record=timeline[0]['source']['date'],last_record=timeline[-1]['source']['date'],
                          source_families=len({x[2] for x in refs}))
            visible[card['key']]=(result,card['terms'])
        except (TypeError,AttributeError,ValueError,IndexError,KeyError):
            continue
    for result,_ in visible.values():
        result['related']=[k for k in result['related'] if isinstance(k,str) and k in visible]
    return visible


def named_topic_matches(topic, context):
    """A short initialism + proper name is a single subject, not a bag of generic terms."""
    match=re.fullmatch(r'([A-Z]{2,6})\s+([A-Z][a-zA-Z0-9]{2,})',topic.strip())
    if not match:
        return True
    return bool(re.search(r'(?<!\w)'+match[1]+r'[\s._-]*'+match[2]+r'(?!\w)',context,re.I))


def rank(items,topic,kind='all',project=''):
    """Use visible subject cues only. A weak generic match must not take over the normal task brief."""
    names={k:tokens(r['subject']+' '+' '.join(terms)) for k,(r,terms) in items.items()}
    df=Counter(word for bag in names.values() for word in bag)
    query=tokens(topic)
    ranked=[]
    for key,(r,terms) in items.items():
        if kind!='all' and not (kind=='lesson' or any(p['kind']==kind for p in r['timeline'])):
            continue
        if project and not (tokens(project) and tokens(project)<=names[key]):
            continue
        exact=topic.strip().casefold()==key
        if not exact and not named_topic_matches(topic,' '.join([r['subject'],*terms])):
            continue
        overlap=query & names[key]
        strong={w for w in overlap if w not in WEAK and len(w)>=4}
        phrase=any(len(t)>=2 and t<=query for t in map(tokens,terms))
        if topic.strip() and not overlap and not exact:
            continue
        score=sum((1 if w in WEAK else 2)/math.sqrt(df[w]) for w in overlap)+3*phrase+100*exact
        # A shared project name is weak evidence for which past event a question concerns.
        # Require independent issue cues and enough coverage of the actual question.
        only_name=any(tokens(t)==overlap for t in terms if len(overlap)>=2)
        automatic=exact or (bool(strong) and len(overlap)>=3 and not only_name
                             and len(overlap)>=.26*len(query))
        ranked.append((score,automatic,r))
    return sorted(ranked,key=lambda it:(it[0],it[2]['last_record']),reverse=True)


def comparisons(index,visible,topic=''):
    """Never return a comparison without its counterexample, even on partial archives."""
    ranked=[]
    query=search_words(topic)
    for note in index.get('comparisons',[]):
        try:
            keys=note['cases']
            if not 2<=len(set(keys))==len(keys)<=4 or not set(keys)<=visible.keys():
                continue
            refs=[dict(key=k,subject=visible[k][0]['subject']) for k in keys]
            body=' '.join([note['question'],note['reading'],note['counterpoint'],note['action']])
            if sensitive(body):
                continue
            bag=search_words(body+' '+' '.join(' '.join(visible[k][1]) for k in keys))
            score=100 if topic.strip().casefold()==note['key'] else len(query & bag)
            if not topic or score:
                ranked.append((score,dict(note,episodes=refs)))
        except (TypeError,AttributeError,KeyError,ValueError):
            continue
    return [x for _,x in sorted(ranked,key=lambda item:-item[0])]


def record_index(db,topic,window,source):
    index=read(db)
    if not index:
        return None
    visible=reviews(db,index,window,source)
    matches=rank(visible,topic)
    return {'tool':'get_experience_history','matches':len(matches),
            'comparisons':[dict(key=c['key'],question=c['question']) for c in comparisons(index,visible,topic)],
            'episodes':[{'key':r['key'],'subject':r['subject']} for _,_,r in matches[:6]],
            'note':'Use view=comparisons for coaching across situations. Follow the episode keys for sources. '
                   'Use view=candidates to find less certain leads.'}


def discover(db,index,window,source,topic,kind):
    """Dedupe inside the requested time and platform. Titles and future turns do not influence ranking."""
    seen=set()
    matches=[]
    query=search_words(topic)
    df=Counter()
    for p in index['leads']:
        try:
            if p['state']=='assistant_report' or kind not in ('all',p['kind']):
                continue
            hit=resolve(db,p,window,source,'Unreviewed source')
            if not hit:
                continue
            point,at,family=hit
            ref=point['source']
            text=' '.join(ref['text'].casefold().split())
            key=(point['kind'],text)
            if key in seen:
                continue
            seen.add(key)
            nearby=context(db,ref) if topic else ref
            if not nearby:
                continue
            if not named_topic_matches(topic,nearby['text']):
                continue
            direct=query & search_words(ref['text'])
            overlap=query & search_words(nearby['text'])
            if topic.strip() and not overlap and topic.casefold().strip() not in text:
                continue
            if overlap-direct:
                point['context']=nearby
            df.update(overlap)
            matches.append((point,at,overlap,direct))
        except (KeyError,TypeError,ValueError,IndexError,AttributeError):
            continue
    def weight(x):
        return (sum((1 if w in x[3] else .65)/math.sqrt(df[w]) for w in x[2]),x[1])
    return [x[0] for x in sorted(matches,key=weight,reverse=True)]


def history(db,topic='',view='reviewed',kind='all',since='',as_of='',source='all',offset=0,limit=3):
    window=Window(since,as_of)
    index=read(db)
    if index is None:
        return {'status':'no_current_index','results':[],'instructions':'Use original history until this review is checked.'}
    response=dict(view=view,kind=kind,since=window.since,as_of=window.as_of,source=source,instructions=RULES)
    if view=='comparisons':
        if kind not in ('all','lesson'):
            raise ValueError('For comparisons use kind=lesson or all.')
        items=comparisons(index,reviews(db,index,window,source),topic)
        response['instructions']+=' Read the contrasting case. Fetch the episode keys as reviewed topics for '
        response['instructions']+='dated originals before applying a comparison. Check that the current decision is comparable.'
    elif view=='reports':
        from experience_followups import reports
        if kind not in ('all','outcome'):
            raise ValueError('The reports view supports kind=outcome or all.')
        items=reports(db,index,window,source,topic)
        response['instructions']+=' Each pair is a user turn and an assistant reply containing a possible check. '+(
            'A nearby user follow-up can change its meaning. Check the full thread. Shared words do not prove the '
            'assistant addressed the precise requirement or that a later user endorsed the result.')
    elif view=='candidates':
        items=discover(db,index,window,source,topic,kind)
        response['instructions']+=' '+DISCOVERY
    else:
        ranked=rank(reviews(db,index,window,source),topic,kind)
        items=[r for _,_,r in ranked]
        response['index']=[dict(key=r['key'],subject=r['subject']) for r in items[:60]]
        response['instructions']+=' A complete review is withheld if any required original is outside this view.'
    response.update(status='available' if items else 'no_match',matches=len(items),
                    results=items[offset:offset+limit],next_offset=offset+limit if offset+limit<len(items) else None)
    return response


def summarize(db,task,scope):
    from decision_review import OPT_OUT
    from development_profile import HOW_CHANGED
    if OPT_OUT.search(task.text) or not INTENT.search(task.text) or HOW_CHANGED.search(task.text):
        return None
    index=read(db)
    if not index:
        return None
    visible=reviews(db,index,Window(as_of=task.as_of),scope)
    choice=rank(visible,task.text,project=task.project)
    if not choice or not choice[0][1]:
        return None
    score,_,card=choice[0]
    if len(choice)>1 and choice[1][0]>=score*.88:
        # For an ambiguous match retain normal cross-project retrieval.
        return None
    from memory_review import coverage
    dates=coverage(db,Window(as_of=task.as_of),scope)
    pack=Pack(task,[],max((v for v in dates.values() if v),default=None),'experience_review')
    value=pack.value
    value['instructions']=RULES
    value['source_coverage']=dates
    value['experience']={k:v for k,v in card.items() if k!='timeline'}
    review=value['decision_review']={'status':'experience_review','priorities':[],'roles':{},
                                    'guidance':'Consider the limitation before proposing the test. '
                                    'Only transfer a lesson where the conditions match. '
                                    'Read related keys with get_experience_history if relevant.'}
    for point in card['timeline']:
        if not pack.add('archive_evidence',{'selection':point['kind'],'state':point['state']},[point['source']]):
            return None
        sid=value['archive_evidence'][-1]['evidence'][0]
        if sid not in review['roles']:
            review['priorities'].append(sid)
        review['roles'][sid]=point['state']
    if len(json_text(value))>task.max_chars:
        return None
    return value
