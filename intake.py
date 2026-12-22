"""Offline plan, source screening and identity decisions. Never mutate an input."""
from collections import Counter
from pathlib import Path
import json
import re
import warnings

import adapters
from builder import owner_id, check, read_json, digest, file_digest, private, source_path, serialize
from screening import clean

FIELDS = {'format','owner','sources','shared','exclude','hold_terms','allow','projects','families',
          'review_file','cards_file','vectors_file','support_file','model_dir','journal_file',
          'candidate_file','reviewed_candidates'}
SUPPLEMENT = ('review_file', 'cards_file', 'vectors_file', 'support_file','candidate_file','journal_file')
MAX_SOURCES=1000
MAX_REVIEW_TERMS=100
MAX_REVIEW_TERM=200
IMPERSONATION = re.compile(
    r"(?i)\b(?:using (?:my |a |someone )?(?:brother|sister|friend|parent|dad|mum|mom|father|mother|sibling|someone else)['’]s "
    r"(?:account|login)|(?:i am|i['’]m|this is) (?:his|her|their|the owner['’]s|\w+['’]s) "
    r"(?:brother|sister|friend|parent|dad|mom|father|mother|sibling))\b")


def checked_map(value):
    check(isinstance(value,dict) and all(isinstance(v,str) and v.strip() and len(v)<=140
          and v==clean(v) and not any(ord(c)<32 for c in v) for v in value.values()),'Expected a string mapping')
    return value


def plan_for(filename, *, previews=None):
    if previews is not None:
        previews.clear()
    filename = private(filename)
    cfg=read_json(filename)
    check(isinstance(cfg,dict) and not set(cfg)-FIELDS and cfg.get('format')=='builder-config-v1',
          'Unknown or malformed config. Use init to create a fresh template.')
    owner=owner_id(cfg['owner'])
    check(type(cfg['shared']) is bool,'State whether any source is shared. Use true if uncertain.')
    check(isinstance(cfg['sources'],list) and 0<len(cfg['sources'])<=MAX_SOURCES,
          'Select at least one supported source within the file-count limit')
    lists=[]
    for key in ('exclude','hold_terms'):
        v=cfg.get(key,[])
        check(isinstance(v,list) and all(isinstance(s,str) and s.strip() for s in v),'Invalid hold/exclude list')
        lists.append(set(v))
    excluded, terms=lists
    check(len(terms)<=MAX_REVIEW_TERMS and all(len(term)<=MAX_REVIEW_TERM for term in terms),
          'Too many hold terms or hold term exceeds length limit')
    allow, projects, families=(checked_map(cfg.get(key,{})) for key in ('allow','projects','families'))
    stats=Counter()
    files=[]
    seen={}
    withheld=set()
    blocked_reasons={}
    conflicts=set()
    paths=set()
    branch_identities=[]
    source_bytes=0
    for src in cfg['sources']:
        check(isinstance(src,dict) and set(src)=={'platform','path'},'Each source needs platform and path only')
        platform=src['platform']
        check(platform in ('chatgpt','claude','codex'),
              'Unsupported import platform. Select a ChatGPT, Claude account export or Codex rollout.')
        path=source_path(src['path'])
        check(path.is_file(),'Missing source file')
        check(path not in paths,'Source file selected more than once')
        paths.add(path)
        source_bytes+=path.stat().st_size
        check(source_bytes<=adapters.MAX_SOURCE_FILE,'Selected source files exceed total size limit')
        before=file_digest(path)
        blocked=set()
        dispositions={}
        rows,counters=adapters.parse(path,platform,withheld=blocked,dispositions=dispositions,
                                     branch_identities=branch_identities)
        withheld.update(k if platform=='chatgpt' else platform+':'+k for k in blocked if k)
        for raw_id,reason in dispositions.items():
            key=raw_id if platform=='chatgpt' else platform+':'+raw_id
            if blocked_reasons.get(key)!='restricted':
                blocked_reasons[key]=reason
        check(before==file_digest(path),'Input changed during inspection. Use a frozen export.')
        files.append(dict(platform=platform,bytes=path.stat().st_size,sha256=before,parsed=len(rows),counts=counters))
        stats.update(counters)
        check(stats['selected_bytes']<=adapters.MAX_SELECTED and stats['normalized_bytes']<=adapters.MAX_NORMALIZED_BYTES
              and stats['normalized_messages']<=adapters.MAX_NORMALIZED_MESSAGES
              and stats['normalized_conversations']<=adapters.MAX_NORMALIZED_CONVERSATIONS
              and stats['selected_conversations']<=adapters.MAX_CONVERSATIONS,
              'Combined export exceeds import memory limits. Select a smaller complete set.')
        for row in rows:
            key=row['id'] if platform=='chatgpt' else platform+':'+row['id']
            check(clean(key)==key and all(m['node'] and clean(m['node'])==m['node'] for m in row['messages']),
                  'Unsafe identifier. Correct the adapter before proceeding.')
            stamp=digest(serialize([owner,platform,row]))
            if key in seen:
                if seen[key][0]!=stamp:
                    conflicts.add(key)
                stats['duplicate_chats']+=1
                continue
            seen[key]=(stamp,platform,row)
    branch_groups={}
    for key,fingerprint,depth in branch_identities:
        branch_groups.setdefault(fingerprint,[]).append((key,depth))
    original_blocks=withheld|excluded
    for group in branch_groups.values():
        earliest=min((depth for key,depth in group if key in original_blocks),default=None)
        if earliest is None:
            continue
        for key,depth in group:
            if depth>earliest and key not in original_blocks and key not in withheld:
                withheld.add(key)
                blocked_reasons[key]='branch_of_withheld'
                stats['branch_copies_withheld']+=1
    check(not (conflicts-withheld-excluded),'Conflicting versions of an ID. Select one complete export per conversation.')
    known=set(seen)|withheld
    unmatched=excluded-known
    if unmatched:
        stats['unmatched_exclusions']=len(unmatched)
        warnings.warn('Some exclusions have no matching inventory ID. Check missing sources and exact chat_id values, '
                      'including claude: and codex: prefixes.',stacklevel=1)
        # A missing ChatGPT ID may legitimately share its suffix with a separately
        # approved conversation. Never let that ambiguity lead to automatic inclusion.
        if not cfg['shared']:
            available=known-excluded-withheld
            for key in unmatched:
                normalized=adapters._id(key)
                check(not available.intersection((normalized,'claude:'+normalized,'codex:'+normalized)),
                      'An exclusion matches a source ID but not its inventory chat_id. '
                      'Use the exact inventory chat_id or switch to shared review.')
    check(set(allow).union(projects,families)<=known|excluded,
          'Review map has unknown chat IDs. Remove stale entries.')
    included=[]
    inventory=[]
    reviewed_previews={}
    # A known restricted ID has no preview, title or digest in the inventory.
    for key in sorted(withheld):
        platform='chatgpt' if ':' not in key else key.split(':',1)[0]
        stats['restricted_or_ambiguous_duplicate']+=1
        inventory.append(dict(chat_id=key,sha256=None,title='Withheld conversation',platform=platform,
                              disposition='restricted_or_ambiguous_duplicate',reason=blocked_reasons.get(key,'ambiguous'),
                              dated=0,first=None,last=None))
    for key,(stamp,platform,row) in sorted(seen.items()):
        if key in withheld:
            continue
        check(key in excluded or key not in allow or allow[key]==stamp,'An approval is stale. Recheck the changed conversation.')
        raw=row['messages']
        check(len(raw)==len({m['node'] for m in raw}),'Duplicate message identifiers. Inspect the source.')
        title=clean(row['title']).strip()[:170] or f'{platform} {key[-12:]}'
        clues=any(IMPERSONATION.search(m['text']) for m in raw if m['role']=='user')
        held=any(t.casefold() in s.casefold() for t in terms for s in [row['title'],*(m['text'] for m in raw)])
        messages=[]
        undated=masked=empty=0
        for m in raw:
            if m['created'] is None or not 0<m['created']<4102444800:
                stats['undated_or_out_of_range']+=1
                undated+=1
                continue
            body=clean(m['text']).replace('\0',' ').strip()
            stats['masked_turns']+=int(body!=m['text'])
            masked+=int(body!=m['text'])
            if body:
                messages.append(dict(m,text=body))
            else:
                empty+=1
                stats['empty_turns']+=1
        reason='included'
        if key in excluded:
            reason='excluded'
        elif not any(m['role']=='user' for m in messages):
            reason='no_dated_owner_turn'
        elif key not in allow:
            if clues or held:
                reason='identity_or_topic_hold'
            elif cfg['shared']:
                reason='shared_hold'
        if reason=='included':
            project=projects.get(key,title)[:140]
            included.append(dict(id=key,platform=platform,title=title,project=project,
                                 family=families.get(key,key),messages=messages))
        if previews is not None and reason in ('included','shared_hold','identity_or_topic_hold'):
            reviewed_previews[key]=messages
        stats[reason]+=1
        dates=[m['created'] for m in messages]
        inventory.append(dict(chat_id=key,sha256=stamp,title=title,platform=platform,disposition=reason,
                              dated=len(messages),first=min(dates,default=None),last=max(dates,default=None),
                              turns=dict(selected=len(raw),undated=undated,masked=masked,empty=empty,dated=len(messages))))
    inventory.sort(key=lambda row:row['chat_id'])
    stats['inventory_conversations']=len(inventory)
    stats['eligible_messages']=sum(len(c['messages']) for c in included)
    check(('candidate_file' in cfg)==('reviewed_candidates' in cfg),'Supply reviewed candidate IDs with the candidate file')
    signature=digest(serialize(['builder-v1',owner,included]))
    extra={}
    for k in SUPPLEMENT:
        if k in cfg:
            extra[k]=file_digest(private(cfg[k]))
    if 'model_dir' in cfg:
        model=private(cfg['model_dir'])
        for name in ('tokenizer.json','model_int8.onnx'):
            extra[name]=file_digest(private(model/name))
    plan=dict(format='builder-plan-v1',owner=owner,config_hash=digest(serialize(cfg)),signature=signature,
              counts=dict(stats),inputs=files,supplements=extra,inventory=inventory)
    if previews is not None:
        previews.clear()
        previews.update(reviewed_previews)
    return cfg,plan,included
