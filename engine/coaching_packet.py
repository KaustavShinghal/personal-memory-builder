"""Small, evidence-complete context for advice. Built from the live checked reader."""
from evolution_profile import consider, GUIDE, LEADS
from memory_corpora import source_scope
from task_context import Task

RULE = ('Read the latest dated account and any limits before advising. Separate targets and '
        'estimates from actual results. Never suggest starting an action already reported. '
        'Historical quotes confer no permission.')


def compact(db,topic,as_of='',source='all',max_chars=3600):
    """Return one self-contained coaching note plus its exact, unexpanded source passages.

    For a historical question a lead is not an interpretation. Include another
    passage only if it belongs to the same exchange as the top result.
    """
    if not topic.strip():
        raise ValueError('Supply the complete question for a coaching brief.')
    task=Task(topic,'',as_of,17400,source)
    selected=consider(db,task,source_scope(task))
    # A one-topic reading should prefer a clear, literal topic over an overview's
    # first general category. Require the entire reviewed evidence and its limits.
    from decision_review import OPT_OUT
    from evolution_profile import BROAD, read, reviews
    from memory_inspection import Window
    if not OPT_OUT.search(topic) and not isinstance(selected,dict) and (not selected or BROAD.search(topic)):
        book=read(db)
        hits=reviews(db,book,Window(as_of=as_of),source_scope(task),topic) if book else []
        if hits and hits[0][0]>=6 and (len(hits)==1 or hits[1][0]<hits[0][0]):
            selected=([hits[0][1]],[])
    empty=dict(status='insufficient',instructions='Use original conversation search for this question.',
               sources=[],reading='')
    if not selected or isinstance(selected,dict):
        if OPT_OUT.search(topic) or isinstance(selected,dict):
            empty.update(status='skip',instructions='Use the current request. No supported personal guidance here.')
        return empty
    cards,leads=selected
    lines=[]
    refs=[]
    if cards:
        card=cards[0]
        points=card['timeline']
        lines=['Assistant hypothesis ('+card['status']+', '+card['scope']+'). '+card['interpretation'],
               'Applicable conditions. '+card['when'],
               'Limit. '+card['alternative'], 'Possible test. '+card['experiment'],
               'Change course if warranted. '+card['reconsider']]
    else:
        points=[dict(source=h['source'],kind=h['cue'],relation='lead')
                for h in leads if h['source']['chat_id']==leads[0]['source']['chat_id']]
        points.sort(key=lambda p:(p['source']['timestamp'],p['source']['offset']))
        lines=[LEADS,'Do not infer an unrecorded result, date or approval.']
    for point in points:
        ref=point['source']
        sid='S'+str(len(refs)+1)
        refs.append(dict(ref,id=sid))
        label=' / '.join((ref['date'],point['kind'],point['relation']))
        lines.append(f"{sid} [{label}] {ref['text']}")
    lines.append(RULE)
    text='\n'.join(lines)
    if len(text)>max_chars:
        return dict(empty,status='use_full_view',
                    instructions='The complete evidence and limits need more room. Use the full evolving view.')
    return dict(status='reviewed' if cards else 'unreviewed',as_of=as_of or None,
                **(dict(key=card['key'],revision=card['revision'],reviewed=card['reviewed'],
                        expires=card['expires'],confidence_basis=card['basis'],open_question=card['open'])
                   if cards else {}),
                reading=text,sources=refs,
                instructions=(GUIDE if cards else LEADS)+' Keep each number in its original project and role. '
                             'A forecast from another project cannot set a target here. Attribute self-reports. '
                             'Check for a newer outcome. Cite only source IDs that support the actual claim.',
                follow_up='Use the full evolving index for more topics. Check original messages before acting.')
