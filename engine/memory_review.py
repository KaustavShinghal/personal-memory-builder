"""Cross-archive evidence selection, with source-family and speaker boundaries."""
from collections import Counter, defaultdict
import re

import memory_inspection as inspect
from task_context import Pack, date_of, excerpt_range, json_text, words

ORIGINS = ['chatgpt','codex','claude','langflow','gemini']
EXTRA_CHARS = 4500
IGNORE = set('about actual across archive based both chat chats detail details earlier either evidence example examples '
             'give honestly lately latest memory messages only other past previously problem project projects question '
             'really recent recently related separate show source sources specifically tell those through verified '
             'working yesterday today claude codex chatgpt conversations conversation history previous original'.split())
PROOF = re.compile(r'\b(?:tests?|claims?|actually|prov\w+|résumé|resume|results?|verified|outcomes?|worked|shipped|'
                   r'real|delivered|failed|failure|deployed|portfolio|demonstrat\w+|evidence|launch\w*|completed)\b',re.I)
COACH = re.compile(r'\b(?:advise|advice|challenge|coach|mentor|blind spot|mistakes?|pitfalls?|repeating|recurring|'
                   r'patterns?|push back|critique|overlook\w*|disagree|inconsisten\w*|keep doing|prioriti[sz]\w*)\b',re.I)
LIMITS = re.compile(r"\b(?:failed|blocked|couldn.t|unable|incomplete|bug|rejected|[a-z]+n.t (?:yet |actually )?"
                    r"(?:send|reach|deploy|work|complete|verify)|never reached|no (?:new |real |live )?(?:sms|email|"
                    r"messages?|delivery|evidence|call)|simulated|simulation|mock(?:ed)?|unverified|pending|not (?:yet |"
                    r"actually )?(?:confirmed|verified|sent|live|deployed|tested|working|finished|completed))\b",re.I)
DONE = re.compile(r'\b(?:passed|succeeded|tested|deployed|verified|received|delivered|recorded|published|'
                  r'confirmed|completed|restored|reproduced|measured|shipped|launched|fixed)\b',re.I)
FAILURE = re.compile(r"\b(?:fail(?:ure|ed)|blocked|unable|rejected|bug|couldn.t|"
                     r"unsuccessful|broke|stopped|timed out|error|stalled|missing|incomplete)\b",re.I)
SIMULATION = re.compile(r'\b(?:simulat\w+|mock(?:ed)?|dry[ -]run|synthetic|sandbox(?:ed)?|test[- ]only)\b',re.I)
OBSERVATION = re.compile(r'\b(?:tested|attempt(?:ed)?|test|run|simulation|deploy\w*|measur\w+|'
                         r'check(?:ed)?|published|preview|restor\w+|validat\w+|verified|build|'
                         r'integration|release|work(?:er|flow)|trial|benchmark|demo|delivery)\b',re.I)
PIVOT = re.compile(r"\b(?:instead|actually|changed my mind|i meant|don.t want|no longer|for now|but now|"
                   r"correction|stop|wait|only if|before (?:you|we)|unless|rather than|do not|don.t|never)\b",re.I)
ACTION = re.compile(r"\b(?:go ahead|proceed|start now|just do|your call|i approve|you decide|use your|"
                    r"autonomously|approved|feel free|continue|i agree)\b",re.I)
DELEGATE = re.compile(r"\b(?:work (?:on it )?autonomously|do (?:it|everything) autonomously|"
                      r"without (?:asking|checking with) me|go ahead with|i approve (?:the|you|up to)|"
                      r"do (?:this|it) on your own|you decide (?:how|which)|i (?:give|grant) you permission)\b",re.I)
LIMIT_ACTION = re.compile(r"\b(?:read.only|do not (?:edit|delete|change|start|send|modify|begin)|"
                          r"don.t (?:edit|delete|change|start|send|modify|begin)|wait for my|"
                          r"(?:approval|permission) (?:first|before)|without my (?:approval|permission)|"
                          r"(?:ask|show|tell) me (?:first|before))\b",re.I)
GATE_QUERY=re.compile(r'\b(?:before|allowed|approved?|approval|review|go ahead|move ahead|authorize\w*|'
                      r'delet\w*|remove|permitted|constraints?|require\w*|preserv\w*|limit\w*)\b',re.I)
GATE=re.compile(r"\b(?:stop (?:here|for|before|after)|wait for|only (?:after|once|if)|unless (?:you|i)|"
                r"do not (?:proceed|publish|send|delete)|(?:we|i) (?:want|need|have) to (?:keep|retain|save|preserve)|"
                r"(?:written|explicit|final) (?:approval|consent|permission)|(?:before|without) my approval)\b",re.I)
METRIC_QUERY=re.compile(r'\b(?:metrics?|target|speed|timing|seconds?|latency|rates?|accuracy|performance|percentage)\b',re.I)
MEASURED=re.compile(r'\b(?:p\d{2}|percentile|[0-9]+(?:[.]\d+)?\s*(?:ms|seconds?|minutes?|percent|hours?)\b)|'
                    r'\d+(?:[.]\d+)?\s*%',re.I)
OWNERSHIP=re.compile(r"\b(?:i(?:'ve| have)? (?:built|designed|implemented|delivered|made|worked|created|won|earned|sold|done)|"
                     r"personally|my (?:client|role|contribution))\b",re.I)
QUALIFIER=re.compile(r"\b(?:but|only|except|never|didn.t|although|instead|however|actually)\b",re.I)
CAREER=re.compile(r'\b(?:portfolio|resume|résumé|interview|recruiter|career|showcase|claim|cv)\b',re.I)
CONTACT=re.compile(r"\b(?:message|notification|follow.up|texts?|emails?|sms)s?\b.{0,75}"
                   r"\b(?:went out|delivered|sent|received|reach\w*)\b",re.I)
RULES = [
    ('Review before action', r"\b(?:before (?:you|we|doing|starting)|first (?:explain|tell|show)|wait for|"
     r"read.only|ask me (?:first|before)|don.t (?:start|begin|change|edit)|approval|unless i)\b", DELEGATE),
    ('Autonomy', r"\b(?:autonomously|independently|your (?:own )?judg\w*|handle (?:everything|it)|"
     r"without (?:me|asking)|start to finish|don.t (?:ask|pause))\b", LIMIT_ACTION),
    ('Verification', r"\b(?:verify|verified|make sure|double.check|test (?:it|the|this|on)|"
     r"fact.check|evidence|exact (?:words|source|details)|proof)\b", re.compile(r'\b(?:rough (?:estimate|idea)|ballpark|no need to (?:check|verify)|approximation is fine)\b',re.I)),
    ('Cost and scope', r"\b(?:budget|limit|credits?|no (?:cost|paid)|free (?:plan|tier)|"
     r"cost (?:me|first)|maximum (?:cost|spend)|cap (?:of|at))\b", re.compile(r"\b(?:even if (?:it.s |it is )?(?:more )?expensive|willing to pay|willing to spend|cost (?:doesn.t|does not) matter)\b",re.I)),
    ('Revisions', r"\b(?:you (?:missed|forgot|misunderstood)|that.s (?:wrong|incorrect)|"
     r"not what i|you didn.t|why did you|i (?:meant|never said)|i changed my mind)\b", re.compile(r'\b(?:keep it (?:exactly )?as (?:it is|is)|no changes (?:required|needed))\b',re.I)),
]
RULES=[(title,re.compile(pattern,re.I),other) for title,pattern,other in RULES]


def terms(text):
    return list(dict.fromkeys(w for w in words(text,include_numbers=True)
                              if w not in IGNORE and len(w)>1))[:28]


def matched_terms(keys, body):
    # FTS uses Porter stemming. Keep common verb and plural hits when reranking.
    tokens=set(words(body,include_numbers=True))
    hits=set(keys)&tokens
    for term in set(keys)-hits:
        if len(term)<4:
            continue
        forms=set(inspect.term_forms(term))
        if term.endswith('ing') and len(term)>5:
            forms.update([term[:-3],term[:-3]+'e'])
        if term.endswith('ed') and len(term)>4:
            forms.update([term[:-1],term[:-2]])
        if forms&tokens:
            hits.add(term)
    return hits


def expression(keys):
    return ' OR '.join('"'+word.replace('"','""')+'"' for word in keys)


def available(db):
    return inspect.available(db,'message_search') and inspect.available(db,'history_registry')


def rank(db, prompt, window, scope='', project='', semantic=True):
    """Search each speaker independently. Rank relevant threads, then inspect their results."""
    keys=terms(project+' '+prompt)
    if not available(db) or not keys:
        return []
    proof=bool(PROOF.search(prompt))
    gates=GATE_QUERY.search(prompt)
    metrics=METRIC_QUERY.search(prompt)
    # Keep multi-part requirements together (both channels, both platforms, both steps).
    pairs=[(a,b) for a,b in re.findall(r'\b(\w+)\s+(?:and|or|versus|vs\.?)\s+(\w+)\b',prompt.casefold())
           if a in keys and b in keys]
    scoped=scope if scope in ORIGINS else ''
    fields=inspect.MESSAGE_FIELDS+',r.origin,r.source,r.family,r.project,m.rowid AS rid'
    base=f''' FROM messages m JOIN chats c ON c.id=m.chat_id JOIN history_registry r ON r.chat_id=m.chat_id
        WHERE c.private=0 AND m.branch_position IS NOT NULL AND {inspect.MESSAGE_DATES}
        AND (:scope='' OR r.origin=:scope)'''
    params=dict(window.parameters,scope=scoped,search=expression(keys))
    rows={}
    for role in ['user','assistant']:
        hits=db.execute(f'''WITH hits AS MATERIALIZED (
            SELECT m.rowid AS rid,bm25(message_search,1.0,0.5,1.15,0.18) AS score
            FROM message_search JOIN messages m ON m.rowid=message_search.rowid
            JOIN chats c ON m.chat_id=c.id JOIN history_registry r ON r.chat_id=c.id
            WHERE message_search MATCH :search AND c.private=0 AND m.branch_position IS NOT NULL
            AND m.role=:role AND {inspect.MESSAGE_DATES} AND (:scope='' OR r.origin=:scope)
            ORDER BY score,m.rowid LIMIT 90)
            SELECT {fields},h.score FROM hits h JOIN messages m ON m.rowid=h.rid
            JOIN chats c ON c.id=m.chat_id JOIN history_registry r ON r.chat_id=c.id ORDER BY h.score,m.rowid''',
            dict(params,role=role))
        for i,row in enumerate(hits):
            rows[row['rid']]=(row, 2.0/(1+i/10))
    if semantic:
        from local_semantic import search
        sem=search(db,[prompt[:800]],window.end,limit=26)
        for idx,_,_,similarity in sem[0] if sem else ():
            if similarity<0.57:
                continue
            item=rows.get(idx)
            row=item[0] if item else db.execute('SELECT '+fields+base+' AND m.rowid=:idx',dict(params,idx=idx)).fetchone()
            if row:
                rows[idx]=(row,(item[1] if item else 0)+min(2.3, (similarity-0.54)*10))
    frequencies=Counter()
    matches={}
    for idx,(row,_) in rows.items():
        hit=matched_terms(keys,row['text'][:18000])
        matches[idx]=hit
        frequencies.update(hit)
    weight={k:1.0+1.6/(1+frequencies[k]/12) for k in keys}
    ranked=[]
    affinity=defaultdict(float)
    for idx,(row,prior) in rows.items():
        hit=matches[idx]
        title=set(words(row['title']+' '+row['project'],include_numbers=True))
        name=sum(weight[k] for k in keys if k in title)
        score=prior+sum(weight[k] for k in hit)+min(name,4)*0.95
        if not hit and name<1:
            continue
        # A concise outcome mentioning only the system under test often loses to a long
        # planning document on keyword coverage. Expand around those outcomes as well.
        opening=row['text'][:420]
        concrete=(proof and row['role']=='assistant' and OBSERVATION.search(opening)
                  and (DONE.search(opening) or FAILURE.search(opening)) and len(hit)>=min(3,len(keys)))
        affinity[row['chat_id']]=max(affinity[row['chat_id']],score+(6 if concrete else 0))
        ranked.append((row,score,hit))
    if proof:
        # A failure can use vocabulary very different from the original request.
        # Read adjacent test reports even when the user did not name the provider.
        for cid in sorted(affinity,key=affinity.get,reverse=True)[:24]:
            seq=db.execute('SELECT '+fields+base+""" AND m.chat_id=:cid AND m.role='assistant'
                 ORDER BY m.branch_position DESC LIMIT 160""",dict(params,cid=cid))
            for row in seq:
                if row['rid'] in rows or not (LIMITS.search(row['text'][:2400]) or DONE.search(row['text'][:2400])):
                    continue
                hit=set(keys).intersection(words(row['text'][:9000],include_numbers=True))
                if len(hit)>=min(2,len(keys)):
                    ranked.append((row,sum(weight[k] for k in hit),hit))
    result=[]
    choices=re.search(r'\b(?:options?|alternatives?|choos\w+|weigh\w+|between|versus|whether|tradeoffs?)\b',prompt,re.I)
    for row, score, hit in ranked:
        body=row['text']
        is_user=row['role']=='user'
        boundary=None
        if is_user and gates:
            # Long checklists may have multiple unrelated approvals. Give a stop condition
            # and its local subject priority over a different approval earlier in the message.
            def relevance(match):
                nearby=words(body[max(0,match.start()-70):match.end()+110])
                return (2*int(match[0].lower().startswith(('stop','wait'))) + len(set(keys)&set(nearby)),
                        match.start())
            boundary=max(GATE.finditer(body),key=relevance,default=None)
        measure=MEASURED.search(body) if not is_user and metrics else None
        if boundary and len(hit)>=min(3,len(keys)):
            score+=6.0
        if measure and len(hit)>=min(3,len(keys)):
            score+=5.0
        caveat=LIMITS.search(body)
        passed=DONE.search(body)
        score+=0.52*affinity[row['chat_id']]
        header=body[:240]
        direct=bool(OBSERVATION.search(header) and len(set(keys).intersection(words(body[:550])))>=min(2,len(keys)))
        failure=direct and FAILURE.search(header[:150])
        demo=direct and SIMULATION.search(header) and DONE.search(header)
        if proof and not is_user:
            score+=2.5*bool(caveat)+2*bool(passed)
            opening_terms=set(words(body[:410]))
            score+=sum(5 for a,b in pairs if a in opening_terms and b in opening_terms)
            if re.search(r"\b(?:i.ll|we.ll|i will|we will|planning to)\b",header,re.I):
                score-=3.5
            if direct and (failure or demo or DONE.search(header)):
                score+=4.0+min(4, len(hit)*450/max(450,len(body)))
            if failure or demo:
                score+=3.0
                if (failure or demo).start()<100 and len(body)<1800:
                    score+=5.0
        if not proof and is_user:
            score+=1.1
            # Specific instructions and open alternatives are often in short follow-ups.
            # Require actual term evidence and thread relevance before promoting them.
            if len(body)<650 and hit and affinity[row['chat_id']]>=4:
                if choices and re.search(r'\b\w+\s+(?:or|vs\.?|versus)\s+\w+',body,re.I):
                    score+=5.5
                if len(hit)>=2 and re.search(r'\b(?:instead|never|always|except|not just|only when|only if)\b',body,re.I):
                    score+=3.5
        if len(body)>4500:
            score*=0.83
        if len(body)<35:
            score*=0.64
        if body.lstrip().startswith(('<send_user_message_question_reply>','## Referenced ChatGPT conversation')):
            score*=0.75
        if len(keys)>4 and len(hit)<2 and not scoped:
            continue
        if is_user:
            kind='user_condition' if PIVOT.search(body) else 'user_statement'
        elif failure:
            kind='reported_failure'
        elif demo:
            kind='reported_simulation'
        elif caveat:
            kind='reported_limitation'
        elif passed:
            kind='reported_outcome'
        else:
            kind='assistant_statement'
        start=0
        if len(body)>525:
            start=excerpt_range(body,list(hit),weight,max_chars=510)[0] if hit else 0
            if boundary:
                start=max(0,boundary.start()-175)
            elif measure:
                start=max(0,measure.start()-165)
            elif proof and not is_user and (failure or demo):
                start=0
            elif caveat and proof and not is_user and len(body)<2400:
                start=max(0,caveat.start()-150)
        result.append((score,row,kind,start))
    return sorted(result,key=lambda a:(-a[0],-(a[1]['created'] or 0),a[1]['rid']))


def excerpt(db,row,start,chars=460):
    ref=inspect.message_excerpt(db,row,start,chars)
    for k in ('branch_position','branch','characters','next_offset','transcript_path','transcript_line','created','phase'):
        ref.pop(k,None)
    ref['title']=ref['title'][:95]
    ref['origin']=row['origin']
    ref['collection']=row['source']
    return ref


def select(ranked,proof,limit):
    if not ranked:
        return []
    best=ranked[0][0]
    used=set()
    count=Counter()
    choices=[]
    for kind in (['reported_failure','reported_simulation','reported_outcome','user','reported_limitation','any']
                 if proof else ['user','any']):
        candidates=ranked
        if kind=='reported_simulation' and choices and choices[0][2]=='reported_failure':
            # Look for the nearest earlier successful rehearsal of the same failed workflow.
            failed=choices[0][1]
            def prior_rehearsal(item):
                score,row,label,_=item
                matches=(row['chat_id']==failed['chat_id'] and label==kind and
                         row['branch_position']<failed['branch_position'] and score>=best*0.68)
                return (matches, row['branch_position'] if matches else score,score)
            candidates=sorted(ranked,key=prior_rehearsal,reverse=True)
        for item in candidates:
            score,r,k,_=item
            if score<best*0.59:
                continue
            if kind!='any' and kind!=k and not (kind=='user' and r['role']=='user'):
                continue
            fingerprint=' '.join(r['text'].casefold().split())
            if fingerprint in used or count[r['family']]>=3:
                continue
            choices.append(item)
            used.add(fingerprint)
            count[r['family']]+=1
            if len(choices)>=limit:
                return choices
            if kind!='any':
                break
    return choices


def distinct_claims(db,task,window,scope):
    """For multi-project portfolios, retrieve each distinct claim before ranking the whole brief."""
    if not CAREER.search(task.text) or len(task.text)>800:
        return []
    parts=re.split(r'\s+(?:and (?:my |our |the )?|versus |alongside |compared with )',task.text,flags=re.I)
    focus=[p for p in parts if len(terms(p))>=3 and re.search(
        r'\b(?:[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}|[A-Za-z]*\d+[A-Za-z]\w*|[A-Za-z]+\d+\w*|[A-Z]{2,}\s+\w+)\b',
        p.split('?')[0])]
    if len(focus)<2:
        return []
    result=[]
    for piece in focus[:3]:
        if CONTACT.search(piece):
            checks=rank(db,piece+' delivery delivered sent email',window,scope,semantic=False)
            result.extend(item for item in select(checks,True,3) if item[2] in ('reported_failure','reported_simulation'))
        else:
            meaningful=[v for v in terms(piece) if v not in {'mention','verify','include','work','if','talk','discuss'}]
            if len(meaningful)<2:
                continue
            checks=rank(db,' '.join(meaningful[-6:]),window,scope)
            best=[]
            for score,r,k,start in checks:
                if r['role']!='user' or len(r['text'])>4500 or not OWNERSHIP.search(r['text']):
                    continue
                matched=set(meaningful)&set(words(r['text']))
                if len(matched)<2:
                    continue
                hit=OWNERSHIP.search(r['text'])
                specific=re.match(r'[^.?!\n]{0,14}?\b\d+',r['text'][hit.end():])
                points=score+10*bool(specific)+4*bool(QUALIFIER.search(r['text']))
                best.append((points,r,'user_account',start))
            if best:
                result.append(max(best,key=lambda x:x[0]))
    return result


def coverage(db,window,scope):
    sql=f'''SELECT r.origin,max({inspect.MESSAGE_TIME}) AS through FROM history_registry r
        JOIN chats c ON c.id=r.chat_id JOIN messages m ON m.chat_id=r.chat_id
        WHERE c.private=0 AND m.branch_position IS NOT NULL AND {inspect.MESSAGE_DATES}
        AND (:scope='' OR r.origin=:scope) GROUP BY r.origin'''
    return {r[0]:date_of(r[1]) for r in db.execute(sql,dict(window.parameters,scope=scope if scope in ORIGINS else ''))}


def enrich(db, task, original, scope, advisory=False):
    """Give new evidence space independently of whichever older archive filled its brief first."""
    window=inspect.Window(as_of=task.as_of)
    pack=Pack(task,[],None,'multi_archive')
    if original is not None:
        pack.value=original
    cov=coverage(db,window,scope)
    prior=pack.value.copy()
    pack.value.update(source_coverage=cov,archive_through=max((v for v in cov.values() if v),default=None))
    if len(json_text(pack.value))>task.max_chars:
        pack.value=prior
    ranked=rank(db,task.text,window,scope,task.project)
    if advisory:
        from decision_review import attach
        pack.value=attach(db,task,scope,ranked,pack.value)
        if pack.value.get('decision_review',{}).get('status') in ('missing_scope','skip'):
            return pack.value
    proof=bool(PROOF.search(task.text))
    choices=distinct_claims(db,task,window,scope)+select(ranked,proof,8)
    used=list(pack.value['sources'])
    for score,row,kind,start in choices:
        if any(s['chat_id']==row['chat_id'] and s['node']==row['node'] and
               abs(s['offset']-start)<210 for s in used):
            continue
        ref=excerpt(db,row,start)
        if pack.add('archive_evidence',{'selection':kind,'project':row['project'][:80] or ref['title']},[ref]):
            used.append(ref)
    return pack.value


def coaching(db, topic='', since='', as_of='', limit=3):
    """Return auditable hypotheses. Repeat evidence is direct user text from different lineages."""
    window=inspect.Window(since,as_of)
    if not available(db):
        return {'patterns':[], 'status':'Cross-archive coaching index unavailable.'}
    from decision_review import pattern_request
    from coaching_history import lessons,personal_scope
    intent=pattern_request(topic) or bool(re.fullmatch(r'(?i)\s*(?:autonomy|approvals?|when to ask|delegation)\s*',topic))
    if topic.strip() and not intent:
        candidates=[row for _,row,_,_ in rank(db,topic,window) if row['role']=='user']
    else:
        candidates=db.execute(f'''SELECT {inspect.MESSAGE_FIELDS},r.family,r.origin,r.source,r.project
            FROM messages m JOIN history_registry r ON m.chat_id=r.chat_id JOIN chats c ON c.id=r.chat_id
            WHERE c.private=0 AND m.branch_position IS NOT NULL AND m.role='user' AND {inspect.MESSAGE_DATES}
            ORDER BY {inspect.MESSAGE_TIME} DESC,m.rowid DESC''',window.parameters)
    examples=defaultdict(list)
    seen=defaultdict(set)
    for row in candidates:
        body=row['text']
        if not row['created'] or len(body)<28 or body.lstrip().startswith(('<','## Referenced ChatGPT conversation',
                                                                         'PLEASE IMPLEMENT THIS PLAN:')):
            continue
        for title,signal,contrast in RULES:
            for side,condition in [('examples',signal),('possible_exceptions',contrast)]:
                key=title,side
                if len(examples[key])>=16 or row['family'] in seen[key]:
                    continue
                m=condition.search(body)
                if not m or inspect.passage_frame(body,m.start()):
                    continue
                # Do not extract a supposed preference from a quotation, negated permission
                # or a technical requirement about a different actor.
                nearby=body[max(0,m.start()-55):m.end()+65]
                if re.search(r"\b(?:don.t|do not|never|can.t|won.t)\s+(?:just\s+)?$",body[max(0,m.start()-24):m.start()],re.I):
                    continue
                if title=='Autonomy' and side=='examples' and not DELEGATE.search(nearby):
                    continue
                if title=='Review before action' and side=='examples' and not LIMIT_ACTION.search(nearby):
                    if not re.search(r'(?:wait for|ask me|before you|my approval|approval before|without approval)',nearby,re.I):
                        continue
                sig=' '.join(body.casefold().split())
                if sig in seen[key] or (side=='possible_exceptions' and signal.search(body)):
                    continue
                seen[key].update([row['family'],sig])
                examples[key].append((row,max(0,m.start()-100)))
    patterns=[]
    for title,_,_ in sorted(RULES,key=lambda v:0 if intent and v[0]=='Autonomy' else 1):
        hits=examples[title,'examples']
        if len(hits)<2:
            continue
        refs=[]
        projects=set()
        for row,off in hits:
            project=(row['project'] or row['title']).casefold()
            if project in projects:
                continue
            projects.add(project)
            refs.append(excerpt(db,row,off,365))
            if len(refs)==2:
                break
        if len(refs)<2:
            continue
        families={r['family'] for r,i in hits if r['chat_id'] in {s['chat_id'] for s in refs}}
        counter=[excerpt(db,r,i,380) for r,i in examples[title,'possible_exceptions']
                 if r['family'] not in families and r['chat_id'] not in {x['chat_id'] for x in refs}][:1]
        patterns.append({'theme':title,'user_examples':refs,'possible_exceptions':counter})
    experiences=lessons(db,window,topic,limit=min(2,limit)) if (not topic or personal_scope(topic)) and not intent else []
    return {'topic':topic,'patterns':patterns[:limit],'recurring_experiences':experiences,'as_of':as_of or None,
            'instructions':'Candidate patterns, selected by wording. Verify the actual instruction, its scope, and the '
            'exception in context. A different project is a comparison, not a contradiction. Distinguish changes from contradictions. Identify what the user could change, '
            'a reasonable alternative explanation and a small test. Do not mistake a request for proof of behavior.'}


def supporting(db, query, kind='all', since='', as_of='', limit=5):
    window=inspect.Window(since,as_of)
    keys=terms(query)
    if not keys or not inspect.available(db,'support_search'):
        return {'evidence':[]}
    found=[]
    seen=set()
    rows=db.execute("""SELECT i.chat_id,i.source,i.parent,i.project,i.origin,i.transcript,l.line,
        s.node,s.created,s.text FROM support_search f JOIN support_evidence s ON s.id=f.rowid
        JOIN imported_history i ON s.chat_id=i.chat_id JOIN imported_lines l ON s.chat_id=l.chat_id AND s.node=l.node
        WHERE support_search MATCH :fts AND i.support=1 AND (:start IS NULL OR s.created>=:start)
        AND (:end IS NULL OR s.created<=:end) AND (:kind='all' OR (:kind='artifact' AND i.origin='antigravity')
        OR (:kind='subagent' AND i.origin!='antigravity')) ORDER BY rank LIMIT 100""",
        dict(window.parameters,fts=expression(keys),kind=kind))
    for r in rows:
        if r['chat_id'] in seen:
            continue
        seen.add(r['chat_id'])
        start=excerpt_range(r['text'],keys,{},max_chars=640)[0]
        found.append({'kind':'artifact' if r['origin']=='antigravity' else 'subagent_report',
                      'project':r['project'],'collection':r['source'],'chat_id':r['chat_id'],'node':r['node'],
                      'parent':r['parent'],'date':date_of(r['created']),
                      'text':inspect.safe_excerpt(r['text'],start,min(start+640,len(r['text']))),
                      'citation':f"Supporting record {r['line']}"})
        if len(found)==limit:
            break
    return {'evidence':found,'interpretation':'Supporting material only. Artifact dates are file modification dates. '
            'A delegated task or a plan is not an instruction or approval from the user. Check primary sources.'}
