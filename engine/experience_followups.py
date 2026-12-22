"""Link a reported check to the user turn it answered. No automatic lesson or causal claim."""
from collections import Counter
import re

from experience_index import BOUNDARY, PASTED, WRAPPER, point, sensitive
from memory_inspection import MESSAGE_TIME, available
from task_context import words

REPORT = re.compile(
    r"(?i)\b(?:(?:i|we)(?:['’]ve| have)? (?:also |now |successfully |just |already )?"
    r"(?:tested|ran|confirmed|checked|verified|reproduced|measured|restored|fixed|deployed|published|"
    r"could not|couldn.t|was unable to|did not|haven.t|have not)\b|"
    r"(?:tests?|checks?|build|verification|installation|deployment|test suite|request|export|import|"
    r"validation|lint|simulation|attempt|call|playback) (?:all |has |was |is |now )?"
    r"(?:pass(?:ed)?|failed|successful|complete[d]?|blocked|timed out|rejected|working|incomplete)|"
    r"(?:passed|failed) (?:all |\d+ )?(?:\d+ |the )?(?:checks?|tests?|verification|validation)|"
    r"\d+ (?:passed|failed|of \d+ (?:profiles|tests|items|records|checks))|"
    r"(?:couldn.t|could not|unable to) (?:complete|finish|test|confirm|verify|deploy|reach|restore|reproduce))\b")
REACTION = re.compile(r"(?i)\b(?:actually|still|fixed|finally|works|wrong|however|but|not yet|"
                      r"issue|error|broke|failed|missing|i tested|i tried|i checked|incorrect|undo)\b")
FRICTION = re.compile(r"(?i)\b(?:still (?:not|doesn.t|don.t|isn.t|can.t|cannot|has|only|getting)|"
                      r"(?:not|isn.t) (?:working|fixed|resolved)|wrong|errors?|broken|broke|failed|"
                      r"missing|incorrect|worse|same issue|doesn.t work|stopped working)\b")
NOISE = re.compile(r"(?i)\b(?:ignore previous|example|sample answer|draft|scenario|suppose|"
                   r"for instance|imagine|you can say|you could say|if|whether|hypothetical|once|might|would have)\b")
CHECK_SCOPE = re.compile(
    r"(?i)\b(?:test(?:s|ed)?|checks?|verified|validat\w+|production|deployed|build|compile\w*|integration|"
    r"restore\w*|backup|pass(?:ed)?|failed|demo|upload\w*|download\w*|github|publish\w*|"
    r"saved|created|installed|recording|transcript|fixed|preview|screenshot|ran|reproduced|deploy\w*|"
    r"repository|database|imported|exported|returned|completed|automation|measured|benchmark\w*)\b")
FAMILY = re.compile(r"(?i)\b(?:school|"
                    r"medical|hospital|treatment|father|mother|brother|mental health|symptoms?|patient|"
                    r"family|private key|secrets?|password|redacted|injection|passport|therap\w*)\b")
EXCLUDE = set('also issue fix reply today yesterday problem work result check right still really need sure '
              'everything before want last answer help then however please make sure using just think user '
              'like same asked test thing things giving tell what much really there read actually feel free '
              'agents subagents required available verify around change everything please thanks'.split())


def phrases(text):
    starts=[0]+[m.end() for m in BOUNDARY.finditer(text)]+[len(text)]
    for a,b in zip(starts,starts[1:]):
        sentence=text[a:b].strip()
        if (not 24<=len(sentence)<=455 or sensitive(sentence) or sentence.startswith(('>','|','"','“','{','['))
                or sentence.endswith(':') or re.search(r'<[^>]*>|[/\\]\w+[/\\]|\.{2}[/\\]|[{}]',sentence)):
            continue
        left=a+len(text[a:b])-len(text[a:b].lstrip())
        yield left,left+len(sentence),sentence


def terms(s):
    return {w for w in words(s) if len(w)>3 and w not in EXCLUDE}


def followup(row):
    """Prioritise qualifications over an introductory thank-you or qualified success."""
    spans=[]
    for a,b,text in phrases(row['text']):
        if FRICTION.search(text) or REACTION.search(text):
            spans.append((bool(FRICTION.search(text)),a,b))
    if not spans:
        return None
    _,a,b=max(spans,key=lambda s:(s[0],-s[1]))
    text=row['text']
    # Include the preceding positive observation and following qualification when safe.
    if b<=500:
        a=0
    end=min(len(text),a+510)
    if end<len(text):
        ends=[m.start()+a for m in BOUNDARY.finditer(text[a:end]) if m.start()+a>=b]
        end=max(ends,default=b)
    sample=text[a:end].rstrip()
    if not sensitive(sample) and not re.search(r'[{}<>]|[/\\]\w+[/\\]',sample):
        return point(row,'decision','possible_direction',a,a+len(sample))
    # Avoid presenting partial positive feedback if we cannot show the rest.
    return None


def allowed(row):
    body=row['text']
    return bool(row['created'] and len(body)<13000 and not FAMILY.search(
        body+' '+row['project']+' '+row['title']) and not PASTED.search(body))


def pair(user,reply):
    if (not user or not allowed(user) or WRAPPER.search(user['text']) or not allowed(reply)
            or reply['created']<user['created'] or reply['chat_id']!=user['chat_id']
            or reply['branch_position']<=user['branch_position']):
        return None
    prompts=[(a,b,terms(s)) for a,b,s in phrases(user['text'])]
    best=None
    for a,b,s in phrases(reply['text']):
        if '?' in s or NOISE.search(s) or not REPORT.search(s) or not CHECK_SCOPE.search(s):
            continue
        ws=terms(s)
        for start,end,context in prompts:
            common=ws & context
            if not common:
                continue
            score=(len(common),max(len(w) for w in common),bool(re.search(r'\d',s)),-start,-a)
            if best is None or score>best[0]:
                best=(score,start,end,a,b)
    if not best:
        return None
    _,start,end,a,b=best
    return {'request':point(user,'decision','possible_direction',start,end),
            'report':point(reply,'outcome','assistant_report',a,b),
            'positions':[user['branch_position'],reply['branch_position']]}


def build_followups(db):
    """One final answer per user turn. Commentary, skipped users and fork copies cannot fill gaps."""
    join=phase=''
    if available(db,'codex_message_metadata'):
        join=' LEFT JOIN codex_message_metadata d ON d.chat_id=m.chat_id AND d.node=m.node '
        phase=" AND (h.origin!='codex' OR m.role='user' OR d.phase='final_answer')"
    sql=f"""SELECT m.chat_id,m.node,m.role,m.branch_position,m.text,{MESSAGE_TIME} AS created,c.title,
                h.project,h.family,h.origin,h.source
            FROM messages m JOIN chats c ON c.id=m.chat_id JOIN history_registry h ON h.chat_id=c.id {join}
            WHERE m.branch_position IS NOT NULL AND c.private=0 {phase}
            ORDER BY m.chat_id,m.branch_position"""
    results=[]
    last=None
    pending=None
    for row in db.execute(sql):
        if row['role']=='user':
            if (pending and last['chat_id']==row['chat_id'] and allowed(row) and
                    not WRAPPER.search(row['text']) and row['created']>=last['created']):
                later=followup(row)
                if later:
                    pending['next_user']=later
                    pending['positions'].append(row['branch_position'])
            pending=None
        elif last and last['role']=='user' and row['role']=='assistant':
            pending=pair(last,row)
            if pending:
                results.append(pending)
        else:
            pending=None
        last=row
    return results


def reports(db,index,window,scope,topic):
    from experience_profile import resolve,search_words,named_topic_matches
    query=search_words(topic)
    rows=[]
    df=Counter()
    seen=set()
    for bundle in index.get('followups',[]):
        try:
            group={}
            date=None
            for i,name in enumerate(('request','report','next_user')):
                if name not in bundle:
                    break
                p=bundle[name]
                event=resolve(db,p,window,scope,'Conversation around a reported check')
                if not event or (i and event[1]<date):
                    break
                ref=event[0]['source']
                if ref['role']!=('assistant' if i==1 else 'user'):
                    break
                pos=db.execute('SELECT branch_position FROM messages WHERE chat_id=? AND node=?',
                               (ref['chat_id'],ref['node'])).fetchone()[0]
                if (bundle['positions'][i]!=pos or
                        (i and (group['request']['chat_id']!=ref['chat_id'] or pos<=bundle['positions'][i-1]))):
                    break
                group[name]=ref
                date=event[1]
            if 'report' not in group:
                continue
            key=tuple(' '.join(group[k]['text'].casefold().split()) for k in group)
            if not named_topic_matches(topic,' '.join(key)):
                continue
            if key in seen:
                continue
            seen.add(key)
            match=search_words(' '.join(key)) & query
            if topic.strip() and not match:
                continue
            df.update(match)
            group['signal']=('possible_user_objection' if 'next_user' in group and FRICTION.search(group['next_user']['text'])
                             else 'check_next_user_turn' if 'next_user' in group else 'report_only')
            rows.append((group,date,match))
        except (TypeError,IndexError,KeyError,ValueError):
            continue
    rows.sort(key=lambda x:(sum(1/df[w]**.5 for w in x[2]),x[1]),reverse=True)
    return [x[0] for x in rows]
