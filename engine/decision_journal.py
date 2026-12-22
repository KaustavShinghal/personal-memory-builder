"""Offline, append-by-copy decision journal. MCP access is read only.

Time of advice, time of the user's message, and time of the subsequent review
are distinct. An untested prediction has no implied result or user commitment.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re

from decision_index import point, require, stream, stamp
from development_profile import checked, fingerprint, owner_binding
from memory_inspection import Window
from task_context import json_text, timestamp_of

FILE='decision-journal-v1.json'
SCHEMA='decision-journal-1'
PROMPT=('question','recommendation','prediction','measure','would_reverse','when_to_check')
TYPES={
    'choice':('accepted','modified','declined'),
    'attempt':('tried','not_tried'),
    'observation':('consistent','inconsistent','mixed','inconclusive'),
    'feedback':('helpful','unhelpful','mixed')
}
GUIDE=('A proposal is not an owner decision. Look for a later decision, an attempt and a comparable result. '
       'A result consistent with a forecast cannot establish that advice caused it. '
       'Only explicit user feedback can describe the perceived value of advice. '
       'Missing follow-up means unknown. Preserve all prior entries and the original prediction.')


def blank():
    return dict(schema=SCHEMA,entries=[])


def binding(case):
    return fingerprint(json_text([case['key'],case['scope'],[(r['signature'],r['quote_hash'],r['stage'])
                                                       for r in case['events']]]))


def chain(journal):
    """Detect corruption, gaps and reorderings. Local hashes are not trusted timestamps."""
    require(journal['schema']==SCHEMA,'Wrong journal schema')
    last=''
    events={}
    previous=0
    for row in journal['entries']:
        body=row['body']
        require(row['previous']==last and row['digest']==fingerprint(last+json_text(body)),'Invalid chain')
        last=row['digest']
        logged=body['logged']
        require(math.isfinite(logged) and logged>=previous,'Clock moved backwards')
        previous=logged
        key=body['key']
        if body['kind']=='proposal':
            require(key not in events and re.fullmatch('[a-z][a-z0-9_]{0,62}',key),'Use a new proposal ID')
            require(all(isinstance(body[k],str) and body[k].strip() and len(body[k])<=700 for k in PROMPT),
                    'Incomplete proposal')
            if 'conditions' in body:
                require(isinstance(body['conditions'],str) and 0<len(body['conditions'].strip())<=700,
                        'Invalid replay conditions')
            events[key]=[body]
        else:
            require(key in events and body['value'] in TYPES.get(body['kind'],()),'Unknown event or state')
            history=events[key]
            if history[0].get('conditions'):
                require(body.get('same_conditions') is True,'Replay conditions were not confirmed')
            e=body['event']
            require(history[0]['logged']<e['at']<=logged and e['stage']==body['kind'],'Invalid time or stage')
            require(not any(x.get('event')==e and x.get('value')==body['value'] for x in history),
                    'Already recorded')
            history.append(body)
    return events


def append(db,book,journal,request,now=None):
    """Stage one proposed observation or one reviewed owner event. Never edit old rows."""
    history=chain(journal)
    require(book['stamp']==stamp(db),'Rebuild and review the changed advice archive first')
    owner=owner_binding(db)
    logged=datetime.now(timezone.utc).timestamp() if now is None else now
    kind=request['kind']
    key=request['key']
    event=dict(kind=kind,key=key,logged=logged)
    if kind=='proposal':
        card=next((x for x in book['cases'] if x['key']==request['case']),None)
        require(card and max(e['at'] for e in card['events'])<=logged,'Missing or later anchor')
        require(all(checked(db,e,Window(),'all') for e in card['events']),'Unavailable proposal anchor')
        event.update(case=card['key'],binding=binding(card),owner=owner,**{k:request[k] for k in PROMPT})
        if 'conditions' in request:
            event['conditions']=request['conditions']
    else:
        require(key in history and kind in TYPES,'Unknown proposal or evidence kind')
        opener=history[key][0]
        require(opener.get('owner')==owner,'Missing or different journal owner binding')
        require(any(c['key']==opener['case'] and binding(c)==opener['binding'] for c in book['cases']),
                'Proposal anchor has changed')
        require(request.get('same_scope') is True and request.get('reviewed') is True,
                'First check speaker, relevance, changed circumstances and scope')
        if opener.get('conditions'):
            require(request.get('same_conditions') is True,'Check the original replay conditions first')
            event['same_conditions']=True
        rec=next((r for r in stream(db) if r['chat_id']==request['chat_id'] and r['node']==request['node']),None)
        require(rec and rec['role']=='user' and rec['chat_id'] not in book['exclusions'],'Ineligible original')
        evidence=point(rec,request['start'],request['end'],kind)
        event.update(value=request['value'],event=evidence)
    prev=journal['entries'][-1]['digest'] if journal['entries'] else ''
    record=dict(body=event,previous=prev,digest=fingerprint(prev+json_text(event)))
    result=dict(schema=SCHEMA,entries=journal['entries']+[record])
    chain(result)
    return result


def visible(db,book,journal,window,scope,topic=''):
    from advice_history import affinity, reviewed
    require(book['stamp']==stamp(db),'Decision review needs refresh')
    owner=owner_binding(db)
    cards={c['key']:c for _,c in reviewed(db,book,window,scope)}
    specs={c['key']:c for c in book['cases']}
    results=[]
    for key,events in chain(journal).items():
        opener=events[0]
        if opener.get('owner')!=owner:
            continue
        case=opener['case']
        if case not in cards or not window.includes(opener['logged']) or binding(specs[case])!=opener['binding']:
            continue
        if topic and topic.strip()!=key and not affinity(specs[case],topic):
            continue
        timeline=[]
        hidden=False
        for event in events[1:]:
            if window.end is not None and event['logged']>window.end:
                continue
            source=event['event']
            hit=checked(db,source,window,scope)
            if not hit or source['chat_id'] in book['exclusions']:
                hidden=True
                break
            timeline.append(dict(kind=event['kind'],value=event['value'],at=hit['at'],
                                 logged=timestamp_of(event['logged']),source=hit['ref']))
        if hidden:
            continue
        timeline.sort(key=lambda x:(x['at'],x['logged']))
        states={k:'unknown' for k in TYPES}
        for item in timeline:
            states[item['kind']]=item['value']
        # Retain conflicting evidence, rather than letting a late historical import
        # overwrite the actual last occurrence or credit an untried recommendation.
        fit=states['observation'] if states['attempt']=='tried' else 'unknown'
        if fit!='unknown':
            act=max(x['at'] for x in timeline if x['kind']=='attempt')
            # Equal timestamp alone cannot prove that the observation followed the attempt.
            if not any(x['kind']=='observation' and x['at']>act for x in timeline):
                fit='unknown'
        proposal={k:opener[k] for k in PROMPT}
        if 'conditions' in opener:
            proposal['conditions']=opener['conditions']
        results.append(dict(key=key,case=case,scope=cards[case]['scope'],proposed=timestamp_of(opener['logged']),
                            proposal=proposal,states=states,comparison=fit,
                            follow_up=timeline,anchor=cards[case]['timeline']))
    return results


def read(db,book,window,scope,topic,offset,limit):
    from advice_history import path_for
    file=path_for(db).with_name(FILE)
    try:
        if not file.is_file() or file.is_symlink() or file.stat().st_size>8_000_000:
            return dict(status='unavailable',results=[])
        values=visible(db,book,json.loads(file.read_bytes()),window,scope,topic)
    except (ValueError,KeyError,TypeError,OSError,OverflowError,IndexError):
        return dict(status='invalid_journal',results=[])
    return dict(status='available' if values else 'no_match',instructions=GUIDE,
                results=values[offset:offset+limit],matches=len(values),
                next_offset=offset+limit if offset+limit<len(values) else None)


def queue(db,book,journal):
    """Suggest possible new owner messages, including a continuation of the original thread."""
    from decision_index import terms, valid, parts
    entries=chain(journal)
    require(book['stamp']==stamp(db),'Decision review needs refresh')
    owner=owner_binding(db)
    by_key={c['key']:c for c in book['cases']}
    proposals={}
    for key,events in entries.items():
        proposal=events[0]
        if proposal.get('owner')!=owner:
            continue
        c=by_key.get(proposal['case'])
        if not c or binding(c)!=proposal['binding']:
            continue
        proposals[key]=(proposal['logged'],{p['chat_id'] for p in c['events']},
                        set(terms(' '.join(c['terms'])+' '+proposal['measure'])),
                        {p['event']['signature'] for p in events[1:]})
    results={k:[] for k in proposals}
    for r in stream(db):
        if r['role']!='user' or r['chat_id'] in book['exclusions']:
            continue
        eligible=[k for k,v in proposals.items() if r['created']>v[0]]
        if not eligible or not valid(r):
            continue
        for a,b,label,words,_ in parts(r):
            for k in eligible:
                _,ids,query,done=proposals[k]
                overlap=len(query.intersection(words))
                same=r['chat_id'] in ids
                if not same and overlap<2:
                    continue
                try:
                    e=point(r,a,b,'observation')
                except ValueError:
                    continue
                if e['signature'] in done:
                    continue
                results[k].append(dict(score=overlap+3*same,cue=label,candidate=e))
    return {k:sorted(rows,key=lambda r:-r['score'])[:8] for k,rows in results.items()}
