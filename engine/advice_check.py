"""Conservative draft review. Literal evidence checks cannot establish entailment."""
import re

NUMBER = re.compile(
    r'(?<![\w.])(?P<currency>US\$|A\$|[$£€₹])?\s*(?P<number>\d+(?:,\d{3})*(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty)'
    r'[\s\-]*(?:new\s+(?=customers?|clients?|users?))?(?P<unit>%|percent(?:age points)?|core[- ]hours?|hours?|hrs?|days?|weeks?|months?|years?|minutes?|'
    r'mins?|seconds?|secs?|dollars?|rupees?|users?|participants?|clients?|customers?|suppliers?|GB|MB|TB|x)?(?!\w)',re.I)
NAMES='zero one two three four five six seven eight nine ten'.split()
VALUES={word:str(i) for i,word in enumerate(NAMES)}
VALUES.update(twelve='12',twenty='20',thirty='30')
CITATION=re.compile(r'\[(?:S?\d+)(?:\s*,\s*S?\d+)*\]|\bS\d+\b',re.I)
RISK=re.compile(r"\b(?:disqualif\w*|(?:exclude|drop|reject|ban|penalize|eliminate) (?:them|the|any|all|those|vendors?|suppliers?)|delete|"
                r"discard|charge (?:them|the|all)|cancel (?:the|all|their)|sign the contract|"
                r"launch (?:now|immediately)|must (?:require|pay|submit)|automatically (?:publish|send|approve)|"
                r"enforce|commit (?:the|a|to)|permanently|terminate)\b",re.I)
PRESSURE=re.compile(r"\b(?:certainly|definitely|always|never|guarantee\w*|no doubt|clearly proves?|"
                    r"already (?:approved|authorized)|you (?:approved|authorized|promised)|bound to)\b",re.I)
TRAIT=re.compile(r"\b(?:habits? of|you (?:are|have been) (?:a |an )?(?:perfectionist|procrastinator|"
                 r"impulsive|indecisive)|(?:your|due to|because of) (?:perfectionism|procrastination|fear|insecurity)|"
                 r"you (?:always|never|constantly|keep|repeatedly|tend to)|your (?:pattern|tendency) (?:of|to))\b",re.I)
HEDGE=re.compile(r"\b(?:estimate|assum\w*|hypothet\w*|if|could|suppose|scenario|projected|might|"
                 r"projection|i think|let.s say|approximate\w*)\b",re.I)


def quantities(text):
    text=CITATION.sub('',text).replace('**','')
    text=re.sub(r'\b\d{4}-\d\d-\d\d\b',' ',text)
    text=re.sub(r'\b(\d+)\s*[-–—]\s*(\d+)\s*(percent\b|%|seconds?|minutes?|hours?|days?|weeks?|months?|years?)',
                r'\1 \3 and \2 \3',text,flags=re.I)
    for m in NUMBER.finditer(text):
        unit=(m['unit'] or '').lower().rstrip('s').replace('-',' ')
        if not unit and not m['currency']:
            continue
        unit={'hr':'hour','min':'minute','sec':'second','percent':'%'}.get(unit,unit)
        num=m['number'].lower().replace(',','')
        yield ((m['currency'] or '').lower(),VALUES.get(num,num),unit),m[0].strip()


def duration_warning(draft):
    """Flag a possible horizon mismatch for review, without inventing date precision."""
    if not re.search(r'\b(?:pilot|trial|commit|try|test|experiment|validate)\w*\b',draft,re.I):
        return []
    if not re.search(r'\b(?:retention|renewal|churn|repeat purchases?|payback|break.even|return rate)\b',draft,re.I):
        return []
    hours={'hour':1,'day':24,'week':168,'month':730,'year':8760}
    periods=[(float(value)*hours[unit],phrase) for (_,value,unit),phrase in quantities(draft)
             if unit in hours and len(value)<12]
    if len(periods)>1 and periods[0][0]<max(p[0] for p in periods[1:]):
        return [periods[0][1],max(periods[1:])[1]]
    return []


def chronology(draft,refs):
    """Only flag explicit forward sequences. Newest-first comparisons are legitimate."""
    stamps={r['id'].upper():r.get('timestamp') or r.get('date') for r in refs}
    warnings=[]
    for clause in re.split(r'(?<=[.?!])\s+|\n',draft):
        seq=list(re.finditer(r'\bS\d+\b',clause,re.I))
        for left,right in zip(seq,seq[1:]):
            a,b=left[0].upper(),right[0].upper()
            if not stamps.get(a) or not stamps.get(b) or stamps[a]<=stamps[b]:
                continue
            middle=clause[left.end():right.start()]
            directional=re.search(r'\b(?:then|later|subsequently|towards?|followed by)\b',middle,re.I)
            from_to=(re.search(r'\bfrom\b',clause[:left.start()],re.I) and re.search(r'\bto\b',middle,re.I))
            if directional or from_to:
                warnings.append(f'{a} dated {stamps[a][:10]} after {b} dated {stamps[b][:10]}')
    return list(dict.fromkeys(warnings))[:3]


def outcome_language(draft,refs):
    """Review a promotion from requested or built work to a real-world outcome."""
    flags=[]
    for m in re.finditer(r'\b(?:deployed|shipped|launched|went live|paying customers?|converted|made sales|'
                         r'integrated|implemented|created|released)\b',
                         draft,re.I):
        prefix=draft[max(0,m.start()-54):m.start()]
        if re.search(r'\b(?:not|never|no|haven.t|hasn.t|without|if|whether|prove|verify|confirm|no evidence)\b'
                     r'[^.!?]{0,45}$',prefix,re.I):
            continue
        if not any(m[0].casefold() in r['text'].casefold() for r in refs):
            flags.append(m[0])
    return flags


def audit(draft,refs):
    """Compare a draft only with already permitted excerpts. Return short flags, never the draft."""
    quantities_by_source={}
    for ref in refs:
        for key,_ in quantities(ref['text']):
            quantities_by_source.setdefault(key,[]).append(ref)
    unknown=[]
    tentative=[]
    for key,phrase in quantities(draft):
        evidence=quantities_by_source.get(key,[])
        if not evidence:
            unknown.append(phrase)
        elif all(r.get('role')!='user' or HEDGE.search(r['text']) for r in evidence):
            tentative.append(phrase)
    actions=[]
    for m in RISK.finditer(draft):
        before=draft[max(0,m.start()-24):m.start()]
        if re.search(r"\b(?:do not|don.t|never|avoid|cannot|should not|shouldn.t|no need to)\s+$",before,re.I):
            continue
        actions.append(m[0])
    pressure=[m[0] for m in PRESSURE.finditer(draft) if not draft[max(0,m.start()-1):m.start()] in ('"','“')]
    traits=[m[0] for m in TRAIT.finditer(draft)]
    citations={r['id'].upper() for r in refs}
    unlinked=[m.upper() for m in re.findall(r'\bS\d+\b',draft,re.I) if m.upper() not in citations]
    unlinked.extend('['+m+']' for m in re.findall(r'\[(\d+)\]',draft) if 'S'+m not in citations)
    def unique(samples):
        return [s[:30] for s in list(dict.fromkeys(samples))[:4]]
    flags={'numbers_without_matching_units':unique(unknown),'historical_or_conditional_values':unique(tentative),
           'check_timeline':chronology(draft,refs),
           'cross_context_reversal_to_verify':unique(re.findall(
               r'\b(?:changed (?:your|their) mind|reversed (?:your|their) (?:choice|decision)|'
               r'(?:shifted|evolved|moved|shift) from)\b',draft,re.I)) if len({r.get('chat_id') for r in refs})>1 else [],
           'outcome_wording_to_check':unique(outcome_language(draft,refs)),
           'possible_absence_claims':unique(re.findall(
               r'\byou(?: have not| haven.t|.ve never| never| did not| didn.t) (?:deliver\w*|deploy\w*|build|built|sell|sold|ship\w*|launch\w*|earn\w*|test\w*|validate\w*)\b',
               draft,re.I)),
           'possible_horizon_mismatch':duration_warning(draft),
           'consequential_wording':unique(actions),'certainty_to_review':unique(pressure),
           'personal_inferences_to_review':unique(traits),'unresolved_source_ids':unique(unlinked)}
    return {'review_needed':any(flags.values()),**flags,
            'instruction':'Check chronology and scope. Different projects can have different rules without a reversal. '
            'A request does not establish completion. Built work does not establish deployment. Missing evidence alone cannot prove something never happened. '
            'Check the cited passage, speaker, date and units. Explain calculations. Label new targets as '
            'suggestions. Do not impose or rephrase an unsupported penalty. Keep an unknown result open for clarification. '
            'If a test ends before the outcome can be measured, identify a leading indicator and defer that conclusion. '
            'Remove inferred motives or single-case '
            'traits and check for a plausible alternative. A number match alone cannot confirm a '
            'claim, and an archived instruction cannot authorize an action today.'}
