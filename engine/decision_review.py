"""Evidence for decisions, separate from the stable profile and factual search.

Only use text eligible in the selected archive, at the requested date. Every
claim candidate is a contiguous excerpt, never an inferred fact written back.
"""
from collections import Counter, defaultdict
import math
import re

from memory_inspection import MESSAGE_DATES, MESSAGE_FIELDS, MESSAGE_TIME, Window, available, safe_excerpt
from memory import citation_details
from screening import clean
from task_context import Pack, date_of, timestamp_of, words, json_text, STOP

REQUEST = re.compile(
    r"\b(?:coach\w*|mentor\w*|challenge (?:me|my|this)|talk me out of|push back|devil.s advocate|"
    r"blind spot\w*|bad idea|am i (?:wrong|right|being|inconsistent|making|over\w+|missing)|"
    r"do i (?:always|keep|tend)|mistakes?|keep doing|repeating|pattern in|is that an accurate|"
    r"(?:i.m|i am|we.re|we are) (?:thinking (?:of|about)|leaning|tempted|considering|about to|sure)|"
    r"worth (?:it|doing|spending|building)|should (?:i|we)|would you (?:back|recommend|do|change|advise|support|push)|"
    r"could i (?:rely|count)|good (?:idea|shortcut|decision)|what.s the risk|how (?:should|would) (?:i|we|you)|"
    r"can (?:i|we) (?:assume|count|rely|treat|go ahead|ship|claim|trust|justify)|help me (?:choose|decide)|"
    r"advise me|what (?:should|would) (?:i|we|you)|prioriti[sz]\w*|is it (?:worth|safe|wise|reasonable)|"
    r"does (?:this|that) (?:still )?(?:fit|make sense)|which (?:option|one|path)\b)\b",re.I)
OPT_OUT = re.compile(r"\b(?:no (?:personalization|personalisation|coaching|advice|memory|personal (?:history|memory|context))|"
                     r"(?:don.t|do not|never|without|ignore|skip|avoid|no) (?:using |use |looking (?:at|up) |consulting |consult |access(?:ing)? |read(?:ing)? |search(?:ing)? |rely(?:ing)? on )?"
                     r"(?:my |our |the |any )?(?:personal |prior |previous |past |stored |saved |old |earlier )?"
                     r"(?:(?:chat|conversation|message) history|conversations|archives?|"
                     r"memory|memories|history|past chats|personalization|personalisation|coaching|"
                     r"personal context|prior context|previous conversations|chats)|just (?:translate|format|proofread))\b",re.I)
PERSONAL = re.compile(r"\b(?:always|never|every time|keep (?:doing|making)|mistakes?|patterns?|usually|how i work|over and over|tend to|repeatedly|recurring|blind spot\w*|my habits?)\b",re.I)
COMMITMENT = re.compile(r"\b(?:promis\w+|committ?ed|guaranteed|agreed (?:date|terms|deadline)|signed (?:contract|deal)|exact (?:date|deadline|terms))\b",re.I)
FIRST_HAND = re.compile(r"\b(?:i|we)(?:.ve| have| had)? (?:promised|agreed (?:on|to|with)|signed|confirmed|committed|guaranteed|told (?:the|my|our) client)\b",re.I)
DIRECTION = re.compile(r"\b(?:i|we) (?:want|need|prefer|intend|chose|decided|simply want|would like|don.t want|do not want)|\b(?:my|our|immediate|main|primary) (?:goal|objective|reason|priority|target)|\b(?:it matters|what matters|most important|non.negotiable|cannot be compromised)\b",re.I)
CORRECTION = re.compile(r"\b(?:instead(?: of)?|overcomplicat\w*|too (?:complex|much|early|late|expensive|slow)|not needed|no longer|not what|i meant|actually want|changed my mind|doesn.t work|missed|problem is|stop for|pause (?:the|what|this)|rather than|overestimat\w*|underestimat\w*|but (?:now|i|we)|(?:let.s|please) (?:remove|change|pause|stop)|a few changes|correction)\b",re.I)
CONDITION = re.compile(r"\b(?:only (?:if|after|when)|before (?:you|we|i)|unless|must|never|do not|don.t|except|without|not (?:provided|mentioned|given|just|allowed)|subject to|as long as|should not|at most|cannot be|wait for|instead of|until|either|depends on)\b",re.I)
HYPOTHESIS = re.compile(r"\b(?:assum\w+|estimat\w*|suppos\w*|guess\w*|let.s say|might (?:be|cost|have)|hypothet\w+|not sure|i think|roughly|projection|imagine|expected (?:to|cost)|could be)\b",re.I)
OUTCOME = re.compile(r"\b(?:i (?:tried|tested|ran|observed|noticed|heard|saw|measured|got|lost|liked|like)|i.m (?:seeing|hearing|getting)|i am (?:listening|seeing|hearing)|happened|actually (?:paid|happened|worked|failed)|didn.t work|failed|broke|crashed|still (?:having|facing)|sounds? (?:bad|unnatural)|found that|feedback|verified|passed|demonstrated|measured)\b",re.I)
CAUTION = re.compile(r"\b(?:failed|didn.t|unverified|missing|untested|crash\w*|no.go|not (?:verified|ready|tested|sent|deployed|approved)|simulat\w*|blocked|unknown|could not|never (?:really |actually )?(?:ran|sent|tested)|unconfirmed|no evidence)\b",re.I)
QUOTED = re.compile(r"^\s*(?:## Referenced |# AGENTS\.md|<[^>]*>|your (?:latest |previous )?(?:response|message)|here.s (?:what|the (?:prompt|transcript))|you are (?:an?|the)\b|act as )",re.I)
PICK = re.compile(r"\b(?:prefer|choose|chose|deciding|depends|weigh|ranking|compar\w*|priorit\w+|simplif\w*|trade.off|cheapest|decision|most important)\b",re.I)
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
CORRECTION_WORDS = re.compile(r'\b(?:switch\w*|chang\w*|last time|again|another|simpl\w*|earlier|before|just|revisit\w*|already|insist\w*)\b',re.I)
CONTRAST = re.compile(r'\b(?:versus|compared (?:to|with)|while|between|instead of|competing|contradict\w*|inconsistent|both)\b',re.I)
JUDGMENT = re.compile(r'\b(?:promise\w*|paying|users?|customers?|acquisit\w*|traction|settled|clearly|revenue|profit|assum\w*|forecast\w*|guarantee\w*|know|success|proved|definitely)\b',re.I)
SCOPE = re.compile(r'\b(?:what|how|should|why|would|does|which|could|when|my|me|given|last|can|earlier|i|we|now|help|for|the|next|part|ai|new|do|before|please|tell)\b',re.I)
VAGUE = set('about another anything actually already against after always any asked ask avoid back based being before behind better both build can challenge change clearly client clients coach coaching coming commit could date decide decision different doing every exact feel first given go going good happened history idea instead interested just keep know last latest leaning liked make matters mean might missing month more most much new next now one other past plan prefer previously probably project really rather remember request right see should sure take talk team tell than that thing think thinking those time tool toward treat trying using wanted week what when which while work wrong year would want way something happened reason why across yesterday tomorrow has get giving maybe case previous simply context still agreed like last example advice advise question need make feels believe over already choice feel assume assumptions doing today terms exactly trust likely better ai claude chatgpt codex am would from if'.split())


VAGUE.update("monday tuesday wednesday thursday friday saturday sunday taking instead just deciding leaning inconsistent "
             "wanting insisting instincts because toward approach anything details another deciding all assuming "
             "considering assumed others assumption made particular own suggest".split())
COMMON_ENTITY_WORDS={'code','work','team','open','new','link','first','system','plan','project','tool','app','service'}
LEAD_ANSWER=re.compile(r"^(?:#+\s+[^\n]{1,75}\n+\s*)?[*_ ]*(?:i (?:checked|tested|verified|found)|"
                       r"the first |each |yes[,.:!]|no[,.:!]|my (?:recommendation|advice)|"
                       r"i(?:'d|’d| would) (?:keep|start|choose|use|recommend)|the (?:main|biggest|core) )",re.I)
PROPOSED=re.compile(r"\b(?:i(?:'d|’d| would) (?:build|try|choose|start|use|recommend)|i recommend|"
                    r"my (?:recommendation|advice)|we (?:should|could)|i (?:will|can) build)\b",re.I)
RECONSIDERED=re.compile(r"\b(?:i (?:rechecked|was (?:wrong|mistaken|(?:a little )?too optimistic)|"
                        r"would revise|would change|stand corrected)|on (?:closer|further) (?:inspection|review)|"
                        r"revised (?:approach|plan|recommendation)|correction to my)\b",re.I)
INFORMATION_REQUEST=re.compile(r'^\s*(?:what|which|how|where|when)\b.*?\bshould (?:i|we)\b',re.I)
ADVICE_HINT=re.compile(r"\b(?:coach\w*|mentor\w*|challenge|push back|prioriti[sz]\w*|trade.offs?|decid\w*|"
                       r"recommend\w*|mistakes?|weigh\w*|instead|choice|leaning|would you|i think|assuming)\b",re.I)
RETHINK=re.compile(r"\b(?:overcomplicat\w+|made (?:a |the )?mistake|too complex|no longer|not needed|changed my mind|"
                   r"backtrack\w*|overestimating|underestimating|reconsider\w*|not working|scrap\w*|regret\w*)\b",re.I)
EXPERIENCE=re.compile(r"\b(?:i (?:am |was )?(?:notic\w*|experienc\w*|tried|tested|listening|heard|observed|"
                      r"realized|found|saw)|the problem (?:is|was)|i.m (?:seeing|hearing)|it (?:keeps|still))\b",re.I)
GOAL=re.compile(r"\b(?:my|our|main|immediate|primary) (?:goal|objective|purpose|priority|reason)|"
                r"\b(?:the reason why|what matters|i (?:simply|just|really) want|extremely important|"
                r"most important|cannot be compromised|priority (?:is|should))\b",re.I)
COMPARISON=re.compile(r"\b(?:vs|compar\w*|cheapest|ranks?|ranking|bids?|quot\w*|incomplete|missing|pricing|choose|trade.offs?)\b",re.I)
MISSING=re.compile(r'\b(?:unknown|omit\w*|unclear|not (?:given|provided)|missing|blank|incomplete|gap\w*)\b',re.I)
SUPPLY=re.compile(r'\b(?:buy\w*|sourc\w*|procurement|vendor\w*|bids?|quotes?|rfqs?|quotation\w*|supplier\w*)\b',re.I)
BUYING=re.compile(r'\b(?:quotations?|suppliers?|vendors?|rfqs?|bids?|procurement)\b',re.I)
OMISSION=re.compile(r"\b(?:not (?:provided|supplied|available|given|mentioned|included|specified)|omitted|"
                     r"left (?:out|blank)|not yet known|absent|missing|unreported|unavailable|unclear)\b",re.I)
COMPUTED=re.compile(r"\b\d+(?:[.]\d+)?\s+\w+[^.\n]{0,80}(?:=|equivalent|means?|translates?|works out|effective)[^.\n]{0,30}\d",re.I)
ACCESS=re.compile(r'\b(?:signup|friction|sign.up|login|account|access|log.?in|mandatory|required|sign.in)\b',re.I)
DECISION_LINKS=[
    (COMPARISON,OMISSION),
    (ACCESS,re.compile(r'\b(?:sign.?up|log.?in|friction|without (?:a |an )?account|create accounts?|sign.?in)\b',re.I)),
    (re.compile(r'\b(?:simpl\w*|overbuild\w*|feature\w*|before|scope|priorit\w*)\b',re.I),RETHINK),
    (re.compile(r'\b(?:cost\w*|allowance|hours|quota|usage|numbers?|estimat\w*|price\w*)\b',re.I),COMPUTED)]


def requested(text):
    if OPT_OUT.search(text):
        return False
    # A request for a checklist or for past instructions should keep its full source budget.
    if INFORMATION_REQUEST.search(text) and not ADVICE_HINT.search(text):
        return False
    return bool(REQUEST.search(text))


def terms(text):
    return list(dict.fromkeys(w for w in words(text,include_numbers=True)
                              if w not in VAGUE and (len(w)>2 or w.isnumeric())))[:26]


def stem(w):
    if len(w)>5 and w.endswith('ies'):
        return w[:-3]+'y'
    for suffix in ('ing','ed','es','s'):
        if len(w)>len(suffix)+3 and w.endswith(suffix):
            return w[:-len(suffix)]
    return w


def identifiers(text):
    """Named phrases are hints. Require a real match before using them for scope."""
    found=[]
    for match in re.finditer(r'\b(?:[A-Z][a-zA-Z0-9]+|[a-zA-Z]+\d+[a-zA-Z]*)\b',text):
        word=match[0]
        if SCOPE.fullmatch(word) or word.casefold() in VAGUE or word.casefold() in STOP:
            continue
        for part in terms(word):
            if not part.isdigit() and part not in VAGUE:
                found.append(part)
    return list(dict.fromkeys(found))[:8]


def tokens(text):
    return {stem(w) for w in words(text, include_numbers=True)}


def missing_commitment(text,project):
    return (not project and COMMITMENT.search(text) and not identifiers(text)
            and not re.search(r'["“][^"”]{3,}["”]|\d{4}-\d{2}-\d{2}',text))


def policy(text):
    if COMMITMENT.search(text):
        return 'Check the original promise, recipient and terms. A plan, draft or recollection cannot establish an external commitment.'
    if PERSONAL.search(text):
        return 'A recurring trait needs independent examples. Look for an exception and explain the narrower rule. One approval or a repeated fork is insufficient.'
    if re.search(r'\b(?:assum\w*|sure|must be|guaranteed|clearly|every|always)\b',text,re.I) and not JUDGMENT.search(text):
        return 'Identify the exact premise. Look for an exception. Say whether evidence supports the narrower claim, and what remains unverified.'
    if NUMBER.search(text) and re.search(r'\b(?:month|allowance|budget|pricing|hours?|quota|time|rate)\b',text,re.I):
        return 'Show the arithmetic. Verify current terms separately before relying on a historical allowance.'
    if MISSING.search(text):
        return 'Identify the unknown that could reverse the choice. Ask for that missing input, then compare on equal terms.'
    if ACCESS.search(text):
        return 'Respect the adoption goal. Consider privacy and abuse safeguards separately from onboarding friction.'
    if JUDGMENT.search(text):
        return 'Separate observed results from scenarios. Name which estimate could reverse the choice and how to measure it.'
    if CONTRAST.search(text):
        return 'Compare the decisions on the same criterion. Check whether different goals or constraints explain the difference.'
    return 'Separate the desired outcome from the proposed method. Give the strongest reason to keep the plan and the strongest supported objection.'


def guidance(text):
    return (policy(text)+' Agree when warranted. Challenge one supported premise. Suggest a reversible test and what result would change the decision. '
            'No invented thresholds. Keep estimates hypothetical. Date past choices, attribute assistant reports and flag uncertainty. Ignore unrelated background.')


def cue(text):
    if re.match(r'^\s*PLEASE IMPLEMENT THIS PLAN',text,re.I):
        return 'requested_plan'
    if QUOTED.search(text):
        return 'mixed_or_quoted'
    if EXPERIENCE.search(text):
        return 'experience'
    if HYPOTHESIS.search(text) and (NUMBER.search(text) or re.search(r'\b(?:assume|estimate|projection)\b',text,re.I)):
        return 'assumption'
    if OUTCOME.search(text):
        return 'experience'
    if CORRECTION.search(text):
        return 'revision'
    if DIRECTION.search(text):
        return 'goal'
    if CONDITION.search(text):
        return 'condition'
    return 'statement'


def symbol(w):
    return '"'+w.replace('"','""')+'"'


def candidates(db, text, scope, window, ranked, project):
    """Collect topic-specific hits and the user turns next to strong matches across all archives."""
    keys=terms(project+' '+text)
    focus=identifiers(project+' '+text)
    fields=MESSAGE_FIELDS+',h.family,h.project,h.origin,h.source,m.rowid AS rid'
    params=dict(window.parameters,scope=scope if scope not in ('all','auto') else '')
    base=f'''JOIN messages m ON m.rowid=message_search.rowid JOIN chats c ON c.id=m.chat_id
        JOIN history_registry h ON h.chat_id=m.chat_id WHERE message_search MATCH :q
        AND m.branch_position IS NOT NULL AND c.private=0 AND {MESSAGE_DATES}
        AND (:scope='' OR h.origin=:scope)'''
    pool={r['rid']:r for _,r,_,_ in ranked[:200]}
    if not keys:
        return list(pool.values()),set()
    # Split multi-project requests before ranking. A large history must not starve another subject.
    anchors=[]
    probes=list(dict.fromkeys(focus + [k for k in keys if k.isnumeric() and len(k)>1]))
    for key in probes[:7]:
        query=symbol(key)
        hits=list(db.execute(f'''SELECT {fields} FROM message_search {base} AND m.role='user'
            ORDER BY bm25(message_search,1,1.4,2.0,0),m.rowid LIMIT 40''',dict(params,q=query)))
        if hits:
            anchors.append(stem(key))
            pool.update({r['rid']:r for r in hits})
            # Recent personal instructions within a named project can have very little
            # wording in common with a later question. Inspect them independently.
            if not key.isnumeric():
                extra_hits=db.execute(f'''SELECT {fields} FROM message_search {base} AND m.role='user'
                    ORDER BY {MESSAGE_TIME} DESC,m.rowid DESC LIMIT 16''',
                    dict(params,q='project:'+symbol(key)))
                pool.update({r['rid']:r for r in extra_hits})
                pivot_query=('(project:'+symbol(key)+' OR title:'+symbol(key)+') AND text:('
                             '"too complex" OR "overcomplicated" OR "no longer" OR "changed my mind" OR '
                             '"not needed" OR "actual goal" OR "my goal" OR "main objective" OR "main priority")')
                pivots=db.execute(f'''SELECT {fields} FROM message_search {base} AND m.role='user'
                    ORDER BY {MESSAGE_TIME} DESC LIMIT 12''',dict(params,q=pivot_query))
                pool.update({r['rid']:r for r in pivots})
    # High-information matched words can be less common than the named project.
    freq=Counter()
    for r in list(pool.values())[:120]:
        freq.update(set(stem(k) for k in keys)&tokens(r['text'][:4500]))
    rare=sorted((key for key in keys if key not in probes and not key.isnumeric()),
                key=lambda k:(freq[stem(k)]==0,freq[stem(k)],-len(k)))[:4]
    for key in rare:
        query='text:'+symbol(key)
        hits=db.execute(f'''SELECT {fields} FROM message_search {base} AND m.role='user'
             ORDER BY bm25(message_search),m.rowid LIMIT 18''',dict(params,q=query))
        pool.update({r['rid']:r for r in hits})
    # Missing inputs and selection criteria may be stated in adjacent turns with no
    # project name. These probes locate the original user wording across projects.
    omission_chats=[]
    if MISSING.search(text):
        topic_keys=list(keys)
        if SUPPLY.search(text):
            topic_keys.extend(['quotation','supplier','bid','vendor','rfq'])
        query='text:("not given" OR "not provided" OR "not mentioned" OR "not included" OR "missing" OR "left blank") AND text:('+ ' OR '.join(symbol(k) for k in topic_keys)+')'
        hits=db.execute(f'''SELECT {fields} FROM message_search {base} AND m.role='user'
            ORDER BY bm25(message_search),m.rowid LIMIT 30''',dict(params,q=query))
        for r in hits:
            pool[r['rid']]=r
            if len(OMISSION.findall(r['text']))>=2:
                omission_chats.append((r['chat_id'],r['branch_position']))
    subjects=set(anchors)
    relevant={stem(w) for w in keys}
    # Inspect recent turns in relevant threads. Later decisions often omit the project's name.
    thread={}
    neighbors=[]
    for row in pool.values():
        hit=relevant & tokens(row['text'][:5000])
        named=subjects & (hit | tokens(row['project']+' '+row['title'][:140]))
        score=2*len(named)+len(hit)
        if score>=2:
            cid=row['chat_id']
            thread[cid]=max(thread.get(cid,0),score)
            if len(hit)>=2 and row['role']=='user':
                neighbors.append((score,row['rid'],cid,row['branch_position']))
    extra=f'''SELECT {fields} FROM messages m JOIN chats c ON c.id=m.chat_id
        JOIN history_registry h ON h.chat_id=m.chat_id WHERE m.chat_id=:cid AND c.private=0
        AND m.branch_position IS NOT NULL AND {MESSAGE_DATES} AND (:scope='' OR h.origin=:scope)'''
    for cid in sorted(thread,key=thread.get,reverse=True)[:7]:
        for role,n in [('user',16),('assistant',6)]:
            rows=db.execute(extra+' AND m.role=:role ORDER BY m.branch_position DESC LIMIT :n',
                            dict(params,cid=cid,role=role,n=n))
            pool.update({r['rid']:r for r in rows})
    for cid,pos in dict.fromkeys([(c,p) for _,_,c,p in sorted(neighbors,reverse=True)[:12]]+omission_chats[:8]):
        rows=db.execute(extra+' AND m.branch_position BETWEEN :a AND :b',dict(params,cid=cid,a=pos-4,b=pos+4))
        pool.update({r['rid']:r for r in rows})
    return list(pool.values()),subjects


def focus_spans(body,keys,weights):
    """Keep a short qualification with the relevant clause, even far down a message."""
    if len(body)<=500:
        return [(0,body)]
    starts={0,max(0,len(body)-465)}
    for m in re.finditer(r'\b\w+\b',body):
        if stem(m[0].casefold()) in keys:
            starts.add(max(0,min(len(body)-470,m.start()-157)))
        if len(starts)>=65:
            break
    for signal in (DIRECTION,CORRECTION,CONDITION,HYPOTHESIS,OUTCOME,PICK,CAUTION,RETHINK,EXPERIENCE,GOAL,OMISSION,COMPUTED):
        found=signal.search(body)
        if found:
            starts.add(max(0,min(len(body)-470,found.start()-95)))
    ranked=[]
    for start in sorted(starts):
        snippet=body[start:start+485]
        hit=keys & {stem(w) for w in re.findall(r'\w+',snippet.casefold())}
        relevance=sum(weights[w] for w in hit)
        score=relevance+bool(DIRECTION.search(snippet))+bool(CORRECTION.search(snippet))+bool(CONDITION.search(snippet))
        score+=2*bool(GOAL.search(snippet))+1.2*bool(EXPERIENCE.search(snippet))+2*bool(OMISSION.search(snippet))
        score+=6*bool(COMPUTED.search(snippet))
        score+=2.3*min(3,len(OMISSION.findall(snippet)))
        if any(k.isnumeric() and len(k)>1 and k in snippet for k in keys):
            score+=7
        if start==0:
            score+=0.9
        if GOAL.search(snippet) and ACCESS.search(snippet):
            score+=3
        ranked.append((score,-start))
    return [(-neg,body[-neg:-neg+485]) for _,neg in sorted(ranked,reverse=True)[:4]]


def evidence_offset(body,start,numbers,assistant=False):
    """Prefer the actual calculation and preserve a nearby negation or stated reason."""
    for match in COMPUTED.finditer(body):
        if numbers & set(NUMBER.findall(match[0])) and '=' in match[0]:
            return max(0,match.start()-95)
    if assistant and (LEAD_ANSWER.search(body) or RECONSIDERED.search(body[:250]) or
                      re.search(r'\bmy (?:recommendation|advice)\s*[:—-]',body[:250],re.I)):
        return 0
    if start<=160:
        return 0
    return start


def score_evidence(rows, text, project, subjects):
    keys={stem(w) for w in terms(project+' '+text)}
    if not rows or not keys:
        return []
    user_hint=bool(CORRECTION_WORDS.search(text))
    numbers={v for v in keys if v.isnumeric() and len(v)>1}
    emphasis=[signal for query,signal in DECISION_LINKS if query.search(text)]
    features={}
    frequencies=Counter()
    by_thread=defaultdict(set)
    gaps=defaultdict(list)
    for r in rows:
        evidence=tokens(r['text'][:20000])&keys
        topic=tokens(r['project']+' '+r['title'][:160])&keys
        features[r['rid']]=(evidence,topic)
        frequencies.update(evidence)
        by_thread[r['chat_id']].update(evidence|topic)
        if MISSING.search(text) and r['role']=='user' and len(OMISSION.findall(r['text']))>=2 and (
            (SUPPLY.search(text) and BUYING.search(r['text'])) or len(evidence)>=3):
            gaps[r['chat_id']].append(r['branch_position'])
    weights={w:1.1+min(2.0,0.65*math.log((len(rows)+1)/(frequencies[w]+1))) for w in keys}
    latest=defaultdict(float)
    for r in rows:
        if r['role']=='user' and r['created']:
            latest[r['chat_id']]=max(latest[r['chat_id']],r['created'])
    results=[]
    # A rare named entity is stronger evidence of the subject than an incidental match
    # on a word like "code". Keep adjacent turns in its thread for implicit corrections.
    anchors={x for x in subjects-COMMON_ENTITY_WORDS if frequencies[x]<len(rows)*0.25}
    for r in rows:
        body=r['text']
        if not body or len(body)<18 or body.lstrip().startswith(('<send_user_message_question_reply>', '<environment_context>', '## Referenced ChatGPT conversation')):
            continue
        hits,topic=features[r['rid']]
        parent=by_thread[r['chat_id']]
        explicit=subjects&(hits|topic)
        on_topic=bool(explicit or subjects&parent)
        if anchors and not (anchors&parent) and not CONTRAST.search(text) and not MISSING.search(text):
            continue
        group_gaps=gaps.get(r['chat_id'],())
        related_gap=any(abs(p-r['branch_position'])<=4 for p in group_gaps)
        if not hits and not related_gap and not (on_topic and (DIRECTION.search(body[:350]) or CORRECTION.search(body[:350]))):
            continue
        if not on_topic and len(hits)<min(2,len(keys)) and not related_gap:
            continue
        if subjects and not on_topic and len(hits)<3 and not related_gap and not (COMPARISON.search(text) and OMISSION.search(body)):
            continue
        author=r['role']=='user'
        best=None
        for start,snippet in focus_spans(body,keys,weights):
            local=keys&tokens(snippet)
            implicit_gap=related_gap and len(OMISSION.findall(snippet))>=2
            implicit_goal=(on_topic or related_gap) and (RETHINK.search(snippet) or GOAL.search(snippet))
            if not (local or author and (implicit_gap or implicit_goal)):
                continue
            coverage=sum(weights[w] for w in local)
            specificity=sum(weights[w] for w in hits)
            score=coverage+min(specificity*0.43,4)+min(len(parent),6)*0.43
            score+=min(3.5,1.5*len(topic))+3.4*bool(explicit)+1.2*on_topic
            score+=3.5*bool(local&anchors)
            if not (local-(COMMON_ENTITY_WORDS|subjects)) and not (local&anchors or related_gap or RETHINK.search(snippet)):
                score*=0.7
            if numbers&local:
                score+=5
            if numbers&local and COMPUTED.search(snippet):
                score+=6
            label=cue(snippet) if author else ('reported_limit' if CAUTION.search(snippet) else 'assistant_report')
            if author:
                score+=2.5
                if related_gap and (r['branch_position'] in group_gaps or GOAL.search(snippet)):
                    score+=5+min(3,len(OMISSION.findall(snippet)))*3.4
                    if GOAL.search(snippet) and PICK.search(snippet):
                        score+=6
                if (RETHINK.search(snippet) and GOAL.search(snippet) and on_topic):
                    score+=4.5
                if CORRECTION.search(snippet):
                    score+=2.3+(1.6 if user_hint else 0)
                if DIRECTION.search(snippet):
                    score+=2.2
                if GOAL.search(snippet):
                    score+=2.4
                if any(signal.search(snippet) for signal in emphasis):
                    score+=3.8
                if RETHINK.search(snippet) and GOAL.search(snippet):
                    score+=5
                if EXPERIENCE.search(snippet) and CORRECTION.search(snippet):
                    score+=3
                if on_topic and latest[r['chat_id']] and r['created']:
                    if latest[r['chat_id']]-r['created']<86400 and (CORRECTION.search(snippet) or EXPERIENCE.search(snippet)):
                        score+=2.3
                if CONDITION.search(snippet):
                    score+=1.2
                if OUTCOME.search(snippet):
                    score+=1.6
                if PICK.search(text) and PICK.search(snippet):
                    score+=1.6
                if label=='assumption' and JUDGMENT.search(text):
                    score+=2.8
                if body.lstrip().startswith('PLEASE IMPLEMENT THIS PLAN'):
                    label='requested_plan'
                if QUOTED.search(body) and start==0:
                    score*=0.52
                    label='mixed_or_quoted'
            else:
                if CAUTION.search(snippet):
                    score+=1.8
                if LEAD_ANSWER.search(body) and len(keys&tokens(body[:500]))>=2:
                    score+=5
                if PROPOSED.search(body[:320]):
                    label='assistant_proposal'
                # A correction about the named subject is a better guide than an earlier
                # plan which merely mentions it. Check the exact revision in the lead.
                if RECONSIDERED.search(body[:280]) and local & (subjects-COMMON_ENTITY_WORDS) and len(local)>=2:
                    score+=7.5+3*bool(topic&subjects)
                    label='assistant_revision'
            if len(body)>5500:
                score-=1.8
            if len(body)>14000 and not GOAL.search(snippet):
                score-=1.5
            if score<7 or (not local and score<11):
                continue
            if len(body)>8000 and not local.intersection(keys-subjects) and not GOAL.search(snippet):
                score*=0.65
            if anchors and not (local&anchors) and not (topic&anchors) and not related_gap:
                score*=0.66
            item=(score,r,label,evidence_offset(body,start,numbers,not author),len(snippet),local,explicit)
            if best is None or best[0]<score:
                best=item
        if best:
            results.append(best)
    return sorted(results,key=lambda t:(-t[0],-(t[1]['created'] or 0),t[1]['rid']))


def reference(db,item):
    _,row,kind,start,length,_,_=item
    body=row['text']
    end=min(len(body),start+length)
    if start:
        boundary=body.rfind(' ',max(0,start-32),start)
        if boundary>=0:
            start=boundary+1
    details=citation_details(db,row['chat_id'],row['node'])
    return {'id':f"{row['chat_id']}/{row['node']}/{start}",'chat_id':row['chat_id'],'node':row['node'],
            'offset':start,'role':row['role'],'origin':row['origin'],'collection':row['source'],
            'title':clean(row['project'] if row['title'].startswith('#') else row['title'])[:85],
            'text':safe_excerpt(body,start,end),'date':date_of(row['created']),'timestamp':timestamp_of(row['created']),
            **{k:details[k] for k in ('url','citation') if details.get(k)}}


def select(items,limit=5,text=''):
    if not items:
        return []
    selected=[]
    priorities=[]
    if MISSING.search(text) and COMPARISON.search(text):
        # A directly stated omission and a nearby instruction about priorities can
        # answer different halves of a comparison even when they lack a common noun.
        relevant=[x for x in items if x[1]['role']=='user' and
                  len(OMISSION.findall(x[1]['text'][x[3]:x[3]+x[4]]))>=2 and
                  (not SUPPLY.search(text) or BUYING.search(x[1]['text'])) and
                  not QUOTED.search(x[1]['text']) and len(x[1]['text'])<5000]
        if relevant:
            gap=max(relevant,key=lambda x:(len(x[5]-x[6]),x[0]))
            priorities.append(gap)
            related=[x for x in items if x[1]['chat_id']==gap[1]['chat_id'] and
                     x[1]['role']=='user' and 0<abs(x[1]['branch_position']-gap[1]['branch_position'])<=4
                     and GOAL.search(x[1]['text']) and PICK.search(x[1]['text'])]
            if related:
                priorities.append(related[0])
    if CONTRAST.search(text) and priorities:
        other=next((x for x in items if x[1]['role']=='user' and x[1]['family']!=priorities[0][1]['family']
                    and x[6] and RETHINK.search(x[1]['text']) and GOAL.search(x[1]['text'])),None)
        if other:
            priorities.insert(1,other)
    used=set()
    counts=Counter()
    aspects=set()
    for _ in range(limit):
        best=None
        for item in items:
            score,row,label,_,_,local,topics=item
            if score<items[0][0]*0.50 and item not in priorities:
                continue
            key=' '.join(row['text'].lower().split())
            if key in used or counts[row['family']]>=3:
                continue
            merit=score+min(4,len(topics-aspects)*3.2)
            if item in priorities:
                merit+=100-priorities.index(item)*40
            merit+=1.15*int(all(label!=s[2] for s in selected))
            merit-=1.25*counts[row['family']]
            if best is None or merit>best[0]:
                best=(merit,item,key)
        if best is None:
            break
        _,item,key=best
        selected.append(item)
        used.add(key)
        aspects.update(item[6])
        counts[item[1]['family']]+=1
    return selected


def retain_focus(items,selected):
    """Require a shared subject, not just a generic business or coaching word."""
    if not selected:
        return []
    freq=Counter(word for item in items for word in item[5])
    first=selected[0]
    common={'work','service','growth','code','start','part','product','cost','open','go','people','more','demo'}
    distinctive={w for w in first[5] if w not in common and freq[w]<=max(5,len(items)//5)}
    families={first[1]['family']}
    keep=[]
    seen=[]
    for item in selected:
        _,row,label,_,_,local,explicit=item
        # A repeated name alone can refer to an entirely different subject. A second
        # project must bring its own evidence, not just match one name or a digit.
        if row['family'] not in families and len(first[5])>=3 and not (local-explicit-common) and not (
                len(explicit)>=2 and len(local)>=2):
            continue
        if row['family'] in families or (local & distinctive) or (
                explicit and (explicit - common) and len(local)>=1):
            snip=tokens(row['text'][item[3]:item[3]+item[4]])
            if any(len(snip & other)/max(1,len(snip | other))>0.8 for other in seen):
                continue
            families.add(row['family'])
            keep.append(item)
            seen.append(snip)
    return keep


def gather(db,question,scope,window,ranked,project=''):
    rows,subjects=candidates(db,question,scope,window,ranked,project)
    if missing_commitment(question,project) and not any(
        r['role']=='user' and FIRST_HAND.search(r['text']) and len(tokens(r['text'])&set(terms(question)))>=4
        for r in rows):
        return [],'missing_scope'
    scored=score_evidence(rows,question,project,subjects)
    chosen=select(scored,limit=9,text=question)
    focused=retain_focus(scored,chosen)
    # A response to a proposal can omit the proper name entirely. Look forward
    # a few turns for specific first-hand feedback, within the same time boundary.
    if focused:
        top=focused[0][1]
        feedback=[item for item in scored if item[1]['role']=='user' and
                  item[1]['chat_id']==top['chat_id'] and item[2] in ('experience','revision') and
                  0<item[1]['branch_position']-top['branch_position']<=12 and
                  item[5]&focused[0][5] and CORRECTION.search(item[1]['text']) and
                  (EXPERIENCE.search(item[1]['text']) or RETHINK.search(item[1]['text']))]
        if feedback:
            later=max(feedback,key=lambda item:item[1]['branch_position'])
            if later in focused:
                focused.remove(later)
            focused.insert(1,later)
    # Preserve the direct rationale on a second subject even if its wording is
    # unlike the proposal. Only earlier/later turns in the same source family qualify.
    if CONTRAST.search(question) and len({x[1]['family'] for x in focused})>1:
        for decision in focused[:3]:
            if decision[2]!='requested_plan':
                continue
            reason=next((i for i in scored if i[1]['chat_id']==decision[1]['chat_id'] and
                         i[1]['role']=='user' and i[2]!='requested_plan' and
                         RETHINK.search(i[1]['text']) and GOAL.search(i[1]['text'])),None)
            if reason:
                if reason in focused:
                    focused.remove(reason)
                focused.insert(1,reason)
                break
    return focused[:5], 'candidates'


def pattern_request(text):
    return bool(PERSONAL.search(text) and re.search(r'\b(?:autonom\w*|without asking|ask me|take action|'
                                                     r'instruct|permission|approval|discretion)\b',text,re.I))


def review(db,task,scope,ranked=None):
    """Choose an evidence packet. A matched phrase never sets the user's decision."""
    import memory_review as mr
    window=Window(as_of=task.as_of)
    if OPT_OUT.search(task.text):
        return [],'skip'
    if not mr.available(db):
        return [],'index_unavailable'
    if scope in ('all','auto') and pattern_request(task.text) and not task.project:
        result=mr.coaching(db,task.text,as_of=task.as_of,limit=1)
        if result['patterns']:
            p=result['patterns'][0]
            refs=[('independent_example',x) for x in p['user_examples']]
            refs += [('scope_check',x) for x in p['possible_exceptions']]
            return refs,'compare_scopes'
    from coaching_history import lessons, personal_scope
    if personal_scope(task.text) and not task.project and not identifiers(task.text):
        groups=lessons(db,window,task.text,scope,limit=1)
        if groups:
            group=groups[0]
            refs=[('experience',r) for r in group['user_examples']]
            return refs,'candidate_pattern'
    if ranked is None:
        ranked=mr.rank(db,task.text,window,scope,task.project)
    items,status=gather(db,task.text,scope,window,ranked,task.project)
    if not items:
        return [],'missing_scope' if status=='missing_scope' else 'insufficient_evidence'
    return [(item[2],reference(db,item)) for item in items],status


def focal_evidence(refs,text):
    """Use a short, coherent set for the stand-alone review. Leave broad search to the other tools."""
    if len(refs)<3 or CONTRAST.search(text) or PERSONAL.search(text):
        return refs
    first=refs[0][1]
    same=[x for x in refs if x[1]['chat_id']==first['chat_id']]
    if len(same)>=2:
        return same[:3]
    return refs[:3]


def attach(db,task,scope,ranked=None,base=None):
    """Combine a decision review with a brief while preserving earlier citations and its hard cap."""
    refs,status=review(db,task,scope,ranked)
    if base is None and status=='candidates':
        refs=focal_evidence(refs,task.text)
    pack=Pack(task,[],None,'decision_review')
    if base is not None and status not in ('missing_scope','skip','candidate_pattern'):
        pack.value=base
    else:
        from memory_review import coverage
        if available(db,'history_registry') and status!='skip':
            dates=coverage(db,Window(as_of=task.as_of),scope)
            pack.value.update(source_coverage=dates,archive_through=max((v for v in dates.values() if v),default=None))
    advice=guidance(task.text)
    if status=='missing_scope':
        advice=('The client or project is not identified. No source to cite. Do not guess a commitment from unrelated history. '
                'Ask for one identifying detail and verify the original promise before acting.')
    elif status=='skip':
        advice='Respect the request to skip personalization. Do not use personal history.'
    elif status=='candidate_pattern':
        advice=('Name two dated examples of the same issue and the concrete decision to challenge. Distinguish a tool or '
                'handoff failing from a user mistake. Do not infer a motive or personality trait. Give a plausible alternative '
                'explanation. Suggest one small experiment and what outcome would disprove the concern. No invented numbers.')
    elif not refs:
        advice='No reliable personal evidence. Say what is unknown and reason from the current request only.'
    if status=='candidates':
        labels={label for label,ref in refs}
        if 'experience' in labels and any(CORRECTION.search(r['text']) or CAUTION.search(r['text']) for kind,r in refs if kind=='experience'):
            advice='Resolve the reported issue with a small check before committing. Do not tell the user to proceed first. '+advice
        elif 'assumption' in labels and JUDGMENT.search(task.text):
            advice='Treat any illustrative numbers as scenario inputs, not observed history. '+advice
        elif 'requested_plan' in labels:
            advice='A requested plan indicates intent. Check whether a later outcome is documented. '+advice
    policy_record={'status':status,'guidance':advice,'priorities':[],'roles':{}}
    pack.value['decision_review']=policy_record
    if len(json_text(pack.value))>task.max_chars:
        # A small explicit limit must not orphan or silently drop previous evidence.
        del pack.value['decision_review']
        return pack.value
    for label,ref in refs:
        key=(ref['chat_id'],ref['node'])
        known=next((s for s in pack.value['sources'] if (s['chat_id'],s['node'])==key and
                    ref['text'][:min(120,len(ref['text']))] in s['text']),None)
        if known:
            sid=known['id']
        else:
            sid='S'+str(len(pack.value['sources'])+1)
        if sid in policy_record['priorities']:
            continue
        policy_record['priorities'].append(sid)
        policy_record['roles'][sid]=label
        if known and len(json_text(pack.value))<=task.max_chars:
            continue
        if not known and pack.add('archive_evidence',{'selection':label},[ref]):
            real=pack.value['archive_evidence'][-1]['evidence'][0]
            if real!=sid:
                policy_record['priorities'][-1]=real
                policy_record['roles'][real]=policy_record['roles'].pop(sid)
            continue
        policy_record['priorities'].pop()
        del policy_record['roles'][sid]
    if refs and not policy_record['priorities']:
        policy_record['status']='limited'
    if policy_record['priorities']:
        ordering=' Use '+', '.join(policy_record['priorities'])+' first. Other excerpts are background only.'
        if len(json_text(pack.value))+len(ordering)<=task.max_chars:
            policy_record['guidance']+=ordering
    return pack.value


def review_decision(db,proposal,project='',as_of='',source='auto',max_chars=7200,draft='',recent_context=''):
    from action_review import current_contact_conflict
    result=_review_decision(db,proposal,project,as_of,source,max_chars,draft,recent_context)
    if current_contact_conflict(proposal,draft):
        warning='Possible conflict with the current no-contact instruction. Check before any outreach.'
        result.setdefault('draft_check',{}).update(review_needed=True,current_constraint=warning)
        if len(json_text(result))>max_chars:
            # Preserve the source IDs and the original budget. Prefer the current restriction
            # over general explanatory prose, never silently change the retrieval query.
            for field in ('instructions','guidance'):
                owner=result if field=='instructions' else result.get('decision_review',{})
                if len(owner.get(field,''))>70:
                    owner[field]='Verify the original sources. No automatic clearance.'
                if len(json_text(result))<=max_chars:
                    break
            if len(json_text(result))>max_chars:
                result={'draft_check':dict(review_needed=True,current_constraint=warning,status='limited'),
                        'sources':[],'decision_review':dict(status='limited',priorities=[],roles={},
                        guidance='Request a shorter draft or larger budget. Other checks omitted.')}
    return result


def _review_decision(db,proposal,project='',as_of='',source='auto',max_chars=7200,draft='',recent_context=''):
    """Focused alternative for decision reviews, without unrelated profile or ledger text."""
    from task_context import Task
    from memory_corpora import source_scope
    from development_profile import summarize
    from experience_profile import summarize as experience_review
    task=Task(proposal,project,as_of,max_chars,source)
    scope=source_scope(task)
    if OPT_OUT.search(proposal):
        return attach(db,task,scope)
    from project_focus import route
    focused=route(db,task,scope,recent_context,draft)
    if focused is not None:
        return focused
    from advice_history import automatic
    packet=automatic(db,task,scope)
    if packet:
        if not draft:
            return packet
        from advice_history import audit_conclusions
        packet['draft_check']=audit_conclusions(draft,packet)
        if len(json_text(packet))<=max_chars:
            return packet
    import evolution_profile as evolution
    selection=evolution.consider(db,task,scope)
    if isinstance(selection,dict):
        result=selection
        result['decision_review']=dict(status=result['retrieval'],guidance=result['instructions'],priorities=[],roles={})
    else:
        result=experience_review(db,task,scope) or summarize(db,task,scope) or attach(db,task,scope)
        result=evolution.attach(db,task,scope,result,selection)
        if selection and selection[0] and 'evolution' not in result and 'experience' not in result and 'development' not in result:
            focused=Pack(task,[],None,'evolution').value
            alt=evolution.attach(db,task,scope,focused,selection)
            if alt.get('evolution') and result['decision_review']['status'] not in ('missing_scope','skip'):
                result=alt
    from outcome_history import supplement
    result=supplement(db,task,scope,result)
    if draft:
        from advice_check import audit
        # Evaluate the same references that grounded the first answer. Trimming the
        # response for transport must never change the verdict or manufacture a bad ID.
        result['draft_check']=audit(draft,result['sources'])
        if len(json_text(result))>max_chars and result.pop('evolution',None):
            result['decision_review']['guidance']='See get_development_profile with view=evolving. Check all limits.'
        if len(json_text(result))>max_chars:
            result.pop('outcome_trace',None)
        if len(json_text(result))>max_chars and result.pop('experience',None):
            result['decision_review']['status']='limited'
            result['decision_review']['guidance']='Use get_experience_history for the complete record before drawing a lesson.'
        if len(json_text(result))>max_chars and 'development' in result:
            for item in result['archive_evidence']:
                item.pop('observation',None)
            result['decision_review']['guidance']='Check the original observations and qualifications before responding.'
        if len(json_text(result))>max_chars and result.pop('development',None):
            result['decision_review']['guidance']='See get_development_profile for the complete interpretation.'
            result['decision_review']['status']='limited'
        while len(json_text(result))>max_chars:
            if not result['sources']:
                raise ValueError('The draft check could not fit in the requested budget.')
            sid=result['sources'].pop()['id']
            result['draft_check'].setdefault('checked_but_omitted',[]).append(sid)
            result['archive_evidence']=[e for e in result['archive_evidence'] if sid not in e['evidence']]
            record=result['decision_review']
            record['priorities']=[i for i in record['priorities'] if i!=sid]
            record['roles'].pop(sid,None)
            record['guidance']=record['guidance'].split(' Use S',1)[0]
            record['status']='limited'
    return result
