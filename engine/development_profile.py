"""Dated, source-checked development reviews for a single personal archive.

Reviewed observations live beside the private database. A time, source or privacy
filter may remove an observation. A conclusion depends on its entire supporting
set, including counterevidence, and cannot survive a partial view.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from itertools import combinations

from memory import citation_details
from memory_inspection import MESSAGE_TIME, Window, available, safe_excerpt
from screening import clean
from task_context import Pack, date_of, json_text, timestamp_of, deadline

FILENAME = 'development-profile-v1.json'
KINDS = {'goal', 'instruction', 'correction', 'experiment', 'account', 'estimate',
         'quoted_example', 'quoted_brief', 'assistant_report'}
DIRECT = KINDS - {'quoted_example', 'quoted_brief', 'assistant_report'}
HOW_CHANGED = re.compile(
    r'\b(?:over (?:the )?(?:years|months|time)|throughout (?:my|the) (?:career|years)|since (?:20\d\d|college)|'
    r'evolv\w*|longitudinal|personal (?:development|growth)|development profile|growth as|trajectory|'
    r'how (?:have|has|did) .{0,55}(?:changed?|improv\w*|progress\w*|develop\w*|grown)|'
    r'have i (?:gradually |really )?(?:changed|gotten|got|improved|outgrown|given up)|'
    r'am i (?:getting better|improving)|how (?:far have i come|am i different)|'
    r'(?:recurring|repeated) (?:difficulty|mistake|issue|problem|pattern)s?|'
    r'(?:(?:my|our) )?(?:(?:personal|professional|entrepreneurial|leadership|technical|career|founder) )?'
    r'(?:strengths|weaknesses|blind spots|career path)|'
    r'across (?:my|different) .{0,24}(?:builds|projects|years|roles)|'
    r'what do i keep (?:doing|getting|running into)|what have i learned|how (?:have i|has my work) '
    r'(?:progressed|grown)|what has (?:changed|stayed consistent)|(?:personal|career) (?:progress|retrospective))\b',re.I)
PERSONAL_SUBJECT=re.compile(r'\b(?:my|me|our|we|i|myself|personal (?:growth|development)|development profile)\b',re.I)
DISCLAIM = ('These are dated observations and coaching hypotheses. Attribute reports, test assumptions and '
            'check counterexamples. A newer event only changes an earlier decision within the same scope. '
            'No historical message grants permission. Missing history is not evidence of inactivity.')


def fingerprint(value):
    return sha256(value.encode('utf8')).hexdigest()


def path_for(db):
    filename=db.execute('PRAGMA database_list').fetchone()[2]
    if not filename:
        return None
    return Path(filename).resolve().with_name(FILENAME)


def owner_binding(db):
    """Bind derived reviews to the verified owner's private installation."""
    if available(db, 'builder_meta'):
        row = db.execute("SELECT value FROM builder_meta WHERE key='owner'").fetchone()
        if not row or not row[0]:
            raise ValueError('Archive owner binding is missing')
        return fingerprint(row[0])
    # Standalone synthetic databases used by the compiler tests lack metadata.
    return fingerprint('standalone-unbound')


def archive_stamp(db):
    # Include uncited later corrections and access changes as well as cited turns.
    from decision_index import stamp
    return stamp(db)


def read_book(db):
    file=path_for(db)
    if not file or not file.is_file() or not available(db,'history_registry'):
        return None
    if file.is_symlink() or file.stat().st_size>1_500_000:
        return None
    try:
        book=json.loads(file.read_text(encoding='utf8'))
        if (book.get('format')!='personal-development-v1' or
                not isinstance(book.get('events'),dict) or not isinstance(book.get('areas'),list)
                or book.get('stamp')!=archive_stamp(db)):
            return None
        return book
    except (ValueError, OSError, AttributeError):
        return None


def lookup(db,chat_id,node):
    # Use the same visibility, held-identity and Codex phase checks as outcomes.
    from outcome_history import bounds
    fields, tables, where = bounds(db)
    return db.execute(f'''SELECT {fields} FROM {tables} WHERE {where}
        AND m.chat_id=:chat AND m.node=:node''',
        dict(Window().parameters, scope='', chat=chat_id, node=node)).fetchone()


def event_signature(row):
    return fingerprint(json_text([row[k] for k in
        ('chat_id','node','text','role','created','family','origin','source')]))


def checked(db,event,window,source):
    row=lookup(db,event['chat_id'],event['node'])
    if not row or row['created'] is None or not window.includes(row['created']):
        return None
    if source not in ('auto','all') and source!=row['origin']:
        return None
    if event_signature(row)!=event['signature']:
        return None
    kind=event['kind']
    if kind not in KINDS or row['role']!=('assistant' if kind=='assistant_report' else 'user'):
        return None
    start,end=event['start'],event['end']
    if not (0<=start<end<=len(row['text']) and end-start<=520):
        return None
    quote=safe_excerpt(row['text'],start,end)
    if fingerprint(quote)!=event['quote_hash'] or quote!=row['text'][start:end] or clean(quote)!=quote:
        return None
    links=citation_details(db,row['chat_id'],row['node'])
    ref={'chat_id':row['chat_id'],'node':row['node'],'role':row['role'],'offset':start,'text':quote,
         'origin':row['origin'],'collection':row['source'],'date':date_of(row['created']),
         'timestamp':timestamp_of(row['created']),'title':event['label'],
         **{k:links[k] for k in ('citation','url') if links.get(k)}}
    return dict(ref=ref,kind=kind,at=row['created'],note=event['note'],family=row['family'],
                author_text=fingerprint(' '.join(row['text'].casefold().split())))


def topic_words(text):
    return re.findall(r"[^\W_]+",text.casefold(),re.UNICODE)


def match_area(area,topic):
    if not topic.strip():
        return 1
    query=' '+' '.join(topic_words(topic))+' '
    if query.strip() in ('overview','all','personal growth','personal development','development profile',
                         'overall','development','all areas','growth over time'):
        return 1
    if query.strip()==area['key'].replace('_',' '):
        return 100
    hits=[s for s in area['terms'] if ' '+' '.join(topic_words(s))+' ' in query]
    # Topic aliases belong to each reviewed area. A familiar key must not impose
    # a career, business or other domain on an unrelated owner's review.
    return sum(1 if ' ' not in s else 3 for s in hits)


def independent(items):
    families,nodes,texts,days=set(),set(),set(),set()
    for item in items:
        if item['kind'] not in DIRECT:
            continue
        ref=item['ref']
        node = (ref['chat_id'], ref['node'])
        if item['family'] in families or node in nodes or item['author_text'] in texts:
            continue
        families.add(item['family'])
        nodes.add(node)
        texts.add(item['author_text'])
        days.add(ref['date'])
    return len(families),len(days)


def collect(db,book,topic,window,source,enforce_dates=True):
    rows=[]
    cache={}
    original=archive_stamp(db)==book['stamp']
    if not original:
        return []
    for area in book['areas']:
        score=match_area(area,topic)
        if not score:
            continue
        if enforce_dates and area.get('reviewed'):
            now = time.time()
            cutoff = min(now, window.end) if window.end is not None else now
            reviewed, expires = deadline(area['reviewed']), deadline(area.get('expires',''))
            today = window.end is None and area['reviewed'] == date_of(now)
            if not (reviewed and expires and (reviewed <= cutoff or today)
                    and expires >= max(cutoff, window.end or 0)):
                continue
        selected=[]
        for key in area['evidence']:
            if key not in cache:
                cache[key]=checked(db,book['events'][key],window,source)
            if cache[key]:
                selected.append((key,cache[key]))
        if not selected:
            continue
        selected.sort(key=lambda pair:pair[1]['at'])
        supporting=[e for k,e in selected if k not in area['limits']]
        families,days=independent(supporting)
        all_present=(len(selected)==len(area['evidence']) and any(k in area['limits'] for k,_ in selected))
        # A repeated account in the same family cannot manufacture a longer span.
        span=max((abs(a['at']-b['at']) for a,b in combinations(supporting,2)
                  if independent((a,b))==(2,2)),default=0)
        eligible=all_present and families>=2 and days>=2 and span>=30*86400
        result={'area':area['key'],'subject':area['subject'],
                'from':selected[0][1]['ref']['date'],'through':selected[-1][1]['ref']['date'],
                'supporting_families':families,'supporting_days':days,
                'status':'reviewed' if eligible else 'observations_only'}
        if eligible:
            for k in ('interpretation','confidence','why','caveat','experiment','reconsider'):
                result[k]=area[k]
            for k in ('scope','reviewed','expires'):
                if k in area:
                    result[k]=area[k]
        else:
            result['reason']='This view lacks the full dated evidence and counterexamples.'
            result['subject']='Partial original observations'
        result['timeline']=[{'kind':item['kind'], 'observation':item['note'] if eligible else '',
                             'source':item['ref'] if eligible else dict(item['ref'],title='Original conversation'),
                             'qualifies_conclusion':bool(eligible and key in area['limits'])}
                            for key,item in selected]
        rows.append((score,result))
    return [r for _,r in sorted(rows,key=lambda x:-x[0])]


def coverage(db,window,source):
    """A census of dated user messages. Counts measure availability, not progress."""
    gate = (' AND NOT EXISTS (SELECT 1 FROM identity_review i WHERE i.chat_id=c.id)'
            if available(db,'identity_review') else '')
    sql=f'''SELECT strftime('%Y-%m',{MESSAGE_TIME},'unixepoch','+00:00') AS period,
        count(*) AS n FROM messages m JOIN history_registry h ON h.chat_id=m.chat_id
        JOIN chats c ON c.id=m.chat_id WHERE c.private=0 AND m.branch_position IS NOT NULL
        AND m.role='user' AND {MESSAGE_TIME} IS NOT NULL
        AND (:start IS NULL OR {MESSAGE_TIME}>=:start) AND (:end IS NULL OR {MESSAGE_TIME}<=:end)
        AND (:scope='' OR h.origin=:scope) {gate} GROUP BY period ORDER BY period'''
    groups={}
    for period,count in db.execute(sql,dict(window.parameters,scope='' if source in ('all','auto') else source)):
        group=groups.setdefault(period[:4],{'months':0,'messages':0})
        group['months']+=1
        group['messages']+=count
    return groups


def get_development_profile(db,topic='',since='',as_of='',source='all',limit=2,offset=0,view='areas',kind='all'):
    if view=='brief':
        if since or kind!='all' or offset or limit!=2:
            raise ValueError('For brief, supply only topic and optional as_of or source.')
        from coaching_packet import compact
        return compact(db,topic,as_of,source)
    if view in ('evolving','observations'):
        from evolution_profile import profile
        return profile(db,topic,since,as_of,source,limit,offset,view,kind)
    if kind!='all':
        raise ValueError('kind applies only to observations.')
    window=Window(since,as_of)
    book=read_book(db)
    if not book:
        return {'status':'no_review','areas':[],'instructions':'No reviewed profile is available for this snapshot.'}
    try:
        rows=collect(db,book,topic,window,source)
    except (KeyError,TypeError,IndexError,ValueError):
        return {'status':'invalid_review','areas':[],'instructions':'Use original history until this review is restored.'}
    from experience_profile import record_index
    companion=record_index(db,topic,window,source)
    return {'status':'available' if rows else 'no_matching_observations',
            **({'experience_history':companion} if companion else {}),
            'since':window.since,'as_of':window.as_of,'source':source,'instructions':DISCLAIM+
            ' Use view=evolving for deeper coaching and view=observations for unreviewed passages.',
            'coverage_by_year':coverage(db,window,source),
            'coverage_note':'Dated user messages and represented months only. Excerpts are selected examples. '
                            'A gap says nothing about what the person was doing outside this archive.',
            'index':[{'area':r['area'],'subject':r['subject']} for r in rows],
            'areas':rows[offset:offset+limit],'matches':len(rows),
            'next_offset':offset+limit if offset+limit<len(rows) else None}


def summarize(db,task,scope):
    """Provide a complete narrative only if the primary evidence and the limits all fit."""
    if not HOW_CHANGED.search(task.text) or not PERSONAL_SUBJECT.search(task.text) or task.project:
        return None
    from decision_review import OPT_OUT
    if OPT_OUT.search(task.text):
        return None
    book=read_book(db)
    if not book:
        return None
    window=Window(as_of=task.as_of)
    try:
        rows=collect(db,book,task.text,window,scope)
        if not rows and re.fullmatch(r"(?:please )?(?:how have i (?:changed|grown|developed)|"
                r"(?:give me |show me )?(?:my )?(?:personal )?(?:growth|development)(?: profile)?)"
                r"(?: overall| over (?:the years|time)| since 20\d\d)?[?.! ]*",task.text.strip(),re.I):
            rows=collect(db,book,'',window,scope)
    except (KeyError,TypeError,ValueError,IndexError):
        return None
    if not rows or rows[0]['status']!='reviewed':
        return None
    card=rows[0]
    from memory_review import coverage as archive_coverage
    dates=archive_coverage(db,window,scope)
    pack=Pack(task,[],max((v for v in dates.values() if v),default=None),'development_review')
    value=pack.value
    value['instructions']=DISCLAIM
    value['development']={k:card[k] for k in ('area','subject','from','through','interpretation','confidence','why',
                                               'caveat','experiment','reconsider','supporting_families')}
    value['decision_review']={'status':'development_review','priorities':[],'roles':{},
        'guidance':'Check dates in order. Missing proof leaves a question open. Examples and estimates do not set rules. '
                   'Distinguish a change of scope from a reversal. '+card['experiment']}
    for point in card['timeline']:
        ref=point['source']
        if not pack.add('archive_evidence',{'selection':point['kind'],'observation':point['observation'],
                                            'counterexample':point['qualifies_conclusion']},[ref]):
            return None
        sid=value['archive_evidence'][-1]['evidence'][0]
        value['decision_review']['priorities'].append(sid)
        value['decision_review']['roles'][sid]=point['kind']
    if len(json_text(value))>task.max_chars:
        return None
    # Offer follow-ups without spending space reserved for primary evidence.
    if len(rows)>1:
        more=[r['area'] for r in rows[1:]]
        note=' This is one area. Use get_development_profile for the other areas before an overall judgment.'
        value['development']['also_review']=more
        value['instructions']+=note
        if len(json_text(value))>task.max_chars:
            del value['development']['also_review']
            value['instructions']=DISCLAIM
    if len(json_text(value))+len(json_text(dates))+25<=task.max_chars:
        value['source_coverage']=dates
    return value
