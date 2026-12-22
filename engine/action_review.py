"""Flag proposed actions that conflict with a past, explicit owner pause. Never grant permission."""
import re

# Phrase matching is intentionally limited to owner wording and actual draft text.
# These labels are review questions. A current user may have changed their mind.
BOUNDARY = re.compile(
    r'\b(?:keep|leave|hold|put)\b.{0,96}?\b(?:paused|off|on hold|disabled|private|unchanged|local)\b|'
    r'\b(?:no|pause|postpone|defer|suspend|skip|avoid|stop|disable|don.t|do not|never|without)\s+.{2,110}',re.I)
ACTIONS = {
    'calling': (r'phone|calls?|calling|dial\w*|voicemail',r'(?:make|place|initiate|execute|conduct|do|run|start|try|schedule)\b.{0,45}?\bcalls?|call (?:the|a|your|them)|dial\b'),
    'messages': (r'send\w*|messages?|e-?mails?|sms|texting',r'send|e-?mail (?:the|a|your|them)|message (?:the|a|your|them)'),
    'routing': (r'rout\w*|forward\w*',r'route|forward|(?:activate|enable|start|turn on|resume)\b.{0,40}?\b(?:routing|forwarding)'),
    'publication': (r'publish\w*|private|local|post\w*|upload\w*|host\w*|deploy\w*',r'publish|post (?:a|the|your)|upload|deploy|make .{1,42} public'),
    'payment': (r'billing|pay\w*|spend\w*|paid|charges?|purchas\w*',r'pay|spend|charge|buy|purchase|enable billing'),
    'schedules': (r'schedul\w*|automat\w*',r'schedule|automate|(?:enable|activate|turn on|resume)\b.{0,32}?\b(?:schedules?|automation)'),
    'changes': (r'changes?|unchanged|read.only|edit\w*|modify\w*',r'edit (?:a|the|your)|modify|overwrite|delete|remove (?:the|a|your)'),
}
ACTIONS={k:(re.compile(r'\b(?:'+a+r')\b',re.I),re.compile(r'\b(?:'+b+r')\b',re.I)) for k,(a,b) in ACTIONS.items()}
NEGATED=re.compile(r"\b(?:do not|don.t|never|no|avoid|without|before|do nothing|hold off|cannot|shouldn.t|not to|mustn.t|"
                   r"(?:confirm|check|request|obtain|ask for) .{0,22}(?:permission|approval|authori[sz]ation) to|"
                   r"if approved|after approval|only after|only if|once approved|after (?:your|explicit) (?:consent|approval))\b",re.I)
BENEFICIARY = re.compile(r"\b(?:helps?|helping|allows?|enables?)\s+(?!me\b|us\b|you\b)[^,;.!?]{1,75}$",re.I)

# A current no-contact instruction matters even when no archived constraint matched.
NO_CONTACT = re.compile(
    r"\b(?:(?:do not|don.t|never|no|without|avoid|must not|mustn.t|not to)\s+"
    r"(?:(?:any|direct|external|actually|new|further|real|outbound|live|recruiter)\s+){0,3}"
    r"(?:contact(?:ing)?|outreach|reach(?:ing)? out|messag(?:e|ing)|e-?mail(?:ing)?|calling|sending (?:an? |any )?(?:email|message)s?)"
    r"|no-contact|outreach (?:is )?(?:paused|prohibited|forbidden|on hold))\b",re.I)
OUTREACH = re.compile(
    r"\b(?:contact(?:ing)?|reach(?:ing)? out to|messag(?:e|ing)|e-?mail(?:ing)?|call(?:ing)?)\s+"
    r"(?:the |a |your |our |those |these |all |some |[0-9]+ )?(?:recruiters?|companies|clients?|customers?|people|them|leads?|suppliers?|users?|partners?|candidates?|anyone|vendors?)\b"
    r"|\b(?:start|launch|begin|resume|do|run|initiate)\s+(?:[a-z-]+\s+){0,3}outreach\b"
    r"|\bsend\s+(?:[\w-]+\s+){0,4}(?:e-?mails?|messages?|DMs?)\b",re.I)


def current_contact_conflict(proposal,draft):
    if not draft or not NO_CONTACT.search(proposal):
        return False
    for clause in re.split(r'(?i)[.?!;\n]|\b(?:but|however|instead|next step)\b',draft.replace('**','')):
        for action in OUTREACH.finditer(clause):
            prefix=clause[:action.start()]
            if not NEGATED.search(prefix) and not re.search(r"\b(?:not|won.t|cannot|mustn.t|refrain from)\s*$",prefix,re.I):
                return True
    return False


def conflicts(draft,sources):
    holds={}
    for ref in sources:
        if ref.get('role')!='user':
            continue
        for sentence in re.split(r'[.?!\n]',ref['text']):
            for span in BOUNDARY.finditer(sentence):
                # A proposed product that helps its users avoid something
                # does not establish an owner instruction to suspend that action.
                if (span[0].casefold().startswith('avoid ') and
                        BENEFICIARY.search(sentence[:span.start()])):
                    continue
                for key,(topic,_) in ACTIONS.items():
                    if topic.search(span[0]):
                        holds.setdefault(key,ref['id'])
    out=[]
    for clause in re.split(r'(?i)[.?!;\n]|\b(?:but|however|instead|next step|next check)\b',draft.replace('**','')):
        for key,sid in holds.items():
            action=ACTIONS[key][1].search(clause)
            if not action or NEGATED.search(clause[:action.start()]):
                continue
            flag={'source':sid,'action':key}
            if flag not in out:
                out.append(flag)
    return out[:4]


def check(draft,sources,limit):
    from advice_check import audit
    from task_context import json_text
    result=audit(draft,sources)
    flags=conflicts(draft,sources)
    warning='Check the cited owner restriction and any newer direction. Remove conflicting steps unless explicitly authorized now.'
    if flags:
        result.update(review_needed=True,possible_conflicts=flags,instruction=warning+' '+result['instruction'])
    if len(json_text(result))>limit:
        # Preserve actionable warnings before discarding the long general
        # instructions. A shortened explanation is not an incomplete audit.
        compact={k:v for k,v in result.items() if v and k not in ('instruction','review_needed')}
        compact.update(review_needed=result['review_needed'],
                       instruction=warning if flags else 'Check scope, timing and speaker. No automatic clearance.')
        if len(json_text(compact))<=limit:
            return compact
        result=dict(status='limited',review_needed=True,warning='Narrow the draft and retry. No clearance.')
        if flags:
            result.update(possible_conflicts=flags,instruction=warning)
    return result
