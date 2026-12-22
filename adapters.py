"""Read-only, bounded adapters for portable conversation exports."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import io
import math
import re
import stat
import struct
import sys
import unicodedata
import zipfile
import zlib

MAX_SELECTED = 2 * 1024 * 1024 * 1024
MAX_CONVERSATION = 32 * 1024 * 1024
MAX_CODEX_SEGMENT = 128 * 1024 * 1024
MAX_MEMBERS = 100000
MAX_CONVERSATIONS = 1000000
MAX_SOURCE_FILE = 8 * 1024 * 1024 * 1024
MAX_CENTRAL_DIRECTORY = 32 * 1024 * 1024
MAX_DEPTH = 80
MAX_RECORD_ITEMS = 250000
MAX_NORMALIZED_BYTES = 192 * 1024 * 1024
MAX_NORMALIZED_MESSAGES = 250000
MAX_NORMALIZED_CONVERSATIONS = 100000
MAX_RATIO = 1000
MAX_CODEX_LINE = 32 * 1024 * 1024
CHUNK_SIZE = 256 * 1024
SAFE = re.compile(r'^[A-Za-z0-9._-]{1,120}$')
CONTROL = re.compile(r'^\s*(?:# AGENTS\.md instructions|<(?:local-command|bash-stdout|command-name|command-message|task-notification|system-reminder|bash-stderr|synthetic|turn_aborted|user_shell_command|permissions instructions|environment_context|developer_instruction|collaboration_mode|available_skills|subagent_notification|system_instruction)|This session is being continued from a previous conversation)', re.I)
CLIENT_CONTEXT = re.compile(r'\s*<environment_context>[\s\S]*?</environment_context>\s*\Z', re.I)
ROOTS = {None, '', '00000000-0000-0000-0000-000000000000', '00000000-0000-4000-8000-000000000000'}


def _id(value):
    if not isinstance(value, str) or not value:
        return None
    if SAFE.fullmatch(value):
        return value
    return 'sha256-' + sha256(value.encode('utf-8')).hexdigest()


def _identity_fields(platform):
    return ('id','conversation_id') if platform=='chatgpt' else ('uuid','id')


def _identity_conflict(obj, platform):
    supplied=[obj[k] for k in _identity_fields(platform) if k in obj and obj[k] not in (None,'')]
    return any(not isinstance(value,str) for value in supplied) or len(set(supplied))>1


def _date(value, stats):
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            result = float(value)
            if abs(result) > 100000000000:
                result /= 1000
        elif isinstance(value, str):
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            result = parsed.timestamp() if parsed.utcoffset() is not None else None
        else:
            result = None
        if result is None or not math.isfinite(result):
            raise ValueError
        return result
    except (ValueError, OverflowError, OSError):
        stats['missing_dates'] += 1
        return None


def _text(parts):
    if isinstance(parts, str):
        return parts.strip()
    if not isinstance(parts, list):
        return ''
    out = []
    for part in parts:
        if isinstance(part, str):
            out.append(part)
        elif (isinstance(part, dict) and not _hidden(part) and part.get('type') in
              ('text', 'Text', 'input_text', 'output_text') and isinstance(part.get('text'), str)):
            out.append(part['text'])
    return '\n'.join(out).strip()


def _message(node, role, text, created, stats, *, client_wrappers=False):
    if client_wrappers and role == 'user':
        text = CLIENT_CONTEXT.sub('', text).strip()
    if (role not in ('user', 'assistant') or not text or
        (client_wrappers and role == 'user' and CONTROL.match(text))):
        stats['dropped_records'] += 1
        return None
    return {'node': _id(str(node)), 'role': role, 'created': _date(created, stats), 'text': text}


def _restricted(obj):
    metadata = obj.get('metadata') if isinstance(obj.get('metadata'), dict) else {}
    for source in (obj, metadata):
        if source.get('is_do_not_remember') or source.get('do_not_remember'):
            return True
        if source.get('ephemeral') or source.get('is_ephemeral'):
            return True
        if source.get('memory_mode') not in (None, 'enabled'):
            return True
        scope = source.get('memory_scope')
        if isinstance(scope, str) and scope.strip().lower() in ('project', 'project_only', 'project-only', 'none', 'disabled'):
            return True
    return False


def _messages_restricted(items):
    """A restriction anywhere in a conversation withholds the entire identity."""
    pending=list(items)
    while pending:
        item=pending.pop()
        if isinstance(item, dict):
            if _restricted(item):
                return True
            for key in ('message', 'content', 'item', 'parts', 'author', 'payload'):
                nested = item.get(key)
                if isinstance(nested, dict) and _restricted(nested):
                    return True
                if isinstance(nested, dict):
                    pending.append(nested)
                elif isinstance(nested, list):
                    pending.extend(nested)
    return False


def _hidden(obj):
    if not isinstance(obj,dict):
        return False
    meta = obj.get('metadata')
    return any(
        source.get('is_visually_hidden_from_conversation') or source.get('is_hidden')
        for source in (obj, meta) if isinstance(source, dict)
    )


def _dialogue_hidden(obj):
    """An envelope or block can carry a visibility flag on a mirrored Codex turn."""
    if isinstance(obj,list):
        return any(_dialogue_hidden(item) for item in obj)
    if not isinstance(obj,dict):
        return False
    return _hidden(obj) or any(_dialogue_hidden(obj.get(key)) for key in ('payload','item','message','content','parts'))


def _delegated(meta):
    for field in ('source','thread_source'):
        source=meta.get(field)
        if isinstance(source,dict):
            return True
        if isinstance(source,str):
            normalized=re.sub(r'[^a-z0-9]','',source.casefold())
            if normalized.startswith(('subagent','delegated')):
                return True
    return False


def _unique_messages(messages):
    return all(m['node'] for m in messages) and len(messages) == len({m['node'] for m in messages})


def _chatgpt_chain(mapping,current):
    if not isinstance(mapping,dict) or not isinstance(current,str) or current not in mapping:
        return None
    seen,chain=set(),[]
    node=current
    while node is not None:
        if node in seen or node not in mapping or not isinstance(mapping[node],dict):
            return None
        seen.add(node)
        chain.append((node,mapping[node]))
        node=mapping[node].get('parent')
        if node is not None and not isinstance(node,str):
            return None
    return list(reversed(chain))


def _chatgpt_turn(node,item,stats):
    msg=item.get('message')
    if not isinstance(msg,dict):
        return None
    author=msg.get('author') or {}
    content=msg.get('content') or {}
    if (_hidden(item) or _hidden(msg) or _hidden(content) or _hidden(author) or
        msg.get('recipient') not in (None,'all')):
        stats['dropped_records']+=1
        return None
    role=author.get('role') if isinstance(author,dict) else None
    parts=content.get('parts') if isinstance(content,dict) and content.get('content_type') in ('text','multimodal_text') else None
    return _message(node,role,_text(parts),msg.get('create_time'),stats)


def _branch_identity(obj,row):
    """Fingerprint an exact title family and first turn; never persist restricted text."""
    title=obj.get('title')
    if not isinstance(title,str) or not title.strip():
        return None
    prefix='Branch · '
    title=title.strip()
    depth=0
    while title.startswith(prefix):
        title=title[len(prefix):]
        depth+=1
        if depth>MAX_DEPTH:
            return None
    if not title:
        return None
    if row is not None:
        first=next(iter(row['messages']),None)
    else:
        chain=_chatgpt_chain(obj.get('mapping'),obj.get('current_node'))
        first=None
        for node,item in chain or ():
            first=_chatgpt_turn(node,item,Counter())
            if first:
                break
    if (not first or not first['node'] or first['created'] is None or
        not 0<first['created']<4102444800):
        return None
    # Include text and role to avoid linking routine placeholder node IDs and timestamps.
    signature=json.dumps([title,first],sort_keys=True,ensure_ascii=False,separators=(',',':'))
    return sha256(signature.encode('utf-8')).hexdigest(),depth


def _chatgpt(obj, stats):
    mapping = obj.get('mapping')
    if _restricted(obj) or (isinstance(mapping,dict) and _messages_restricted(mapping.values())):
        stats['restricted_conversations'] += 1
        return None
    key = _id(obj.get('id') or obj.get('conversation_id'))
    current = obj.get('current_node')
    if (_hidden(obj) or _identity_conflict(obj,'chatgpt') or not key or not isinstance(mapping, dict) or
        not isinstance(current, str) or current not in mapping):
        stats['unsupported_records'] += 1
        return None
    chain=_chatgpt_chain(mapping,current)
    if chain is None:
        stats['unsupported_records']+=1
        return None
    stats['nonactive_records'] += len(mapping)-len(chain)
    messages = []
    for node,item in chain:
        m=_chatgpt_turn(node,item,stats)
        if m:
            messages.append(m)
    if not _unique_messages(messages):
        stats['unsupported_records'] += 1
        return None
    return {'id': key, 'title': obj.get('title') if isinstance(obj.get('title'), str) else '', 'messages': messages}


def _claude(obj, stats):
    items = obj.get('chat_messages')
    if _restricted(obj) or (isinstance(items,list) and _messages_restricted(items)):
        stats['restricted_conversations'] += 1
        return None
    key = _id(obj.get('uuid') or obj.get('id'))
    if (_hidden(obj) or _identity_conflict(obj,'claude') or not key or not isinstance(items, list) or
        any(not isinstance(m, dict) for m in items)):
        stats['unsupported_records'] += 1
        return None
    if any(m.get('parent_message_uuid') is not None and not isinstance(m.get('parent_message_uuid'), str) for m in items):
        stats['unsupported_records'] += 1
        return None
    if any(not isinstance(m.get('uuid'),str) or not m['uuid'] for m in items):
        stats['unsupported_records'] += 1
        return None
    if len(items)!=len({m['uuid'] for m in items}):
        stats['unsupported_records'] += 1
        return None
    selectors = [obj[k] for k in ('current_node', 'current_message_uuid') if obj.get(k) is not None]
    if any(not isinstance(value, str) or not value.strip() for value in selectors) or len(set(selectors)) > 1:
        stats['unsupported_records'] += 1
        return None
    selected = selectors[0] if selectors else None
    if any(m.get('parent_message_uuid') for m in items):
        byid = {m.get('uuid'): m for m in items if isinstance(m.get('uuid'), str) and m.get('uuid')}
        if len(byid) != len(items):
            stats['unsupported_records'] += 1
            return None
        parents = {m.get('parent_message_uuid') for m in items}
        leaves = [m for m in items if m['uuid'] not in parents]
        # Prefer an explicit active leaf; otherwise only a uniquely latest dated leaf is defensible.
        if selected:
            last = byid.get(selected)
            if not last or selected not in {m['uuid'] for m in leaves}:
                stats['unsupported_records'] += 1
                return None
        elif len(leaves) == 1:
            last = leaves[0]
        else:
            dates = []
            for m in leaves:
                tmp = Counter()
                date = _date(m.get('created_at'), tmp)
                dates.append(date)
            if not dates or None in dates or dates.count(max(dates)) != 1:
                stats['unsupported_records'] += 1
                return None
            last = leaves[dates.index(max(dates))]
            stats['estimated_current_branch'] += 1
        seen, chain, node = set(), [], last['uuid']
        while node not in ROOTS:
            if node in seen or node not in byid:
                stats['unsupported_records'] += 1
                return None
            seen.add(node)
            chain.append(byid[node])
            node = byid[node].get('parent_message_uuid')
        stats['nonactive_records'] += len(items) - len(seen)
        items = list(reversed(chain))
    elif selected and (not items or selected != items[-1]['uuid']):
        stats['unsupported_records']+=1
        return None
    messages = []
    for item in items:
        if _hidden(item) or _hidden(item.get('content')) or item.get('recipient') not in (None, 'all'):
            stats['dropped_records'] += 1
            continue
        sender=item.get('sender')
        role = {'human': 'user', 'user': 'user', 'assistant': 'assistant'}.get(sender) if isinstance(sender,str) else None
        parts = item.get('content') if item.get('content') else item.get('text')
        m = _message(item['uuid'], role, _text(parts), item.get('created_at'), stats)
        if m:
            messages.append(m)
    if not _unique_messages(messages):
        stats['unsupported_records'] += 1
        return None
    return {'id': key, 'title': obj.get('name') if isinstance(obj.get('name'), str) else '', 'messages': messages}


def _codex(data, stats, excluded_ids):
    segment_hash = sha256(data).hexdigest()
    channels = {'item': [], 'event': [], 'replay': []}
    meta = None
    malformed = invalid = edited = restricted = hidden_dialogue = False
    for number, line in enumerate(io.BytesIO(data), 1):
        if len(line) > MAX_CODEX_LINE:
            raise ValueError('Codex line exceeds size limit')
        if not line.strip():
            continue
        try:
            if number==1:
                line=line.removeprefix(b'\xef\xbb\xbf')
            record, = _array(io.BytesIO(b'['+line+b']'))
        except (ValueError, UnicodeError, RecursionError):
            if meta is None:
                raise ValueError('Malformed Codex segment before session metadata') from None
            stats['unsupported_records'] += 1
            malformed = invalid = True
            continue
        if not isinstance(record, dict) or not isinstance(record.get('payload'), dict):
            if meta is None:
                raise ValueError('Malformed Codex segment before session metadata')
            stats['unsupported_records'] += 1
            malformed = invalid = True
            continue
        p = record['payload']
        kind, typ = record.get('type'), p.get('type')
        restricted |= _restricted(record) or _messages_restricted([p])
        if kind == 'session_meta':
            if meta is not None:
                stats['unsupported_records'] += 1
                malformed = True
                excluded_ids.add(_id(p.get('id')))
                continue
            meta = p
            hidden_dialogue |= _dialogue_hidden(record)
            continue
        if typ in ('thread_rolled_back', 'thread_rollback', 'message_edited', 'turn_edited', 'turn_aborted'):
            # A rollout may retain text removed from the visible thread.
            edited = True
        if meta is None:
            malformed = True
        role = phase = native = text = None
        at = record.get('timestamp')
        if kind == 'event_msg' and typ == 'item_completed' and isinstance(p.get('item'), dict):
            item = p['item']
            if _dialogue_hidden(record):
                hidden_dialogue |= str(item.get('type','')).lower() in ('usermessage','agentmessage')
                stats['dropped_records'] += 1
                continue
            role = {'usermessage': 'user', 'agentmessage': 'assistant'}.get(str(item.get('type', '')).lower())
            text, phase, native = _text(item.get('content') or item.get('text')), item.get('phase'), item.get('id')
            at = p.get('started_at_ms') or p.get('completed_at_ms') or at
            channel = 'item'
        elif kind == 'event_msg' and typ in ('user_message', 'agent_message'):
            if _dialogue_hidden(record):
                hidden_dialogue=True
                stats['dropped_records'] += 1
                continue
            role = 'user' if typ == 'user_message' else 'assistant'
            text, phase, native = _text(p.get('message')), p.get('phase'), p.get('id')
            channel = 'event'
        elif kind == 'response_item' and typ == 'message' and p.get('role') in ('user', 'assistant'):
            if _dialogue_hidden(record):
                hidden_dialogue=True
                stats['dropped_records'] += 1
                continue
            role, text, phase, native = p['role'], _text(p.get('content')), p.get('phase'), p.get('id')
            channel = 'replay'
        else:
            stats['dropped_records'] += 1
            continue
        if role and (role != 'assistant' or phase == 'final_answer'):
            if native is not None and not isinstance(native,str):
                malformed=True
                continue
            m = _message(native or ('line-' + segment_hash + '-' + str(number)), role, text, at, stats, client_wrappers=True)
            if m:
                channels[channel].append((number, m))
        else:
            stats['dropped_records'] += 1
    if not meta or not _id(meta.get('id')):
        stats['unsupported_records'] += 1
        if invalid:
            # Unidentified corrupt data could be a restricted duplicate of an eligible session.
            # A valid continuation lacking a header is a known unsupported input.
            raise ValueError('Malformed Codex segment without identifiable session')
        return None
    if restricted:
        stats['restricted_conversations'] += 1
        excluded_ids.add(_id(meta.get('id')))
        return None
    if malformed or edited or hidden_dialogue:
        stats['unsupported_records'] += 1
        excluded_ids.add(_id(meta.get('id')))
        return None
    if _delegated(meta):
        excluded_ids.add(_id(meta.get('id')))
        stats['dropped_records'] += 1
        return None
    # Replay may contain inherited or injected context. Visibility requires a completed
    # item/event. Pair duplicate channels in sequence, never by global text counts.
    stats['nonactive_records'] += len(channels['replay'])
    primary, legacy = channels['item'], channels['event']
    def signature(row):
        msg = row[1]
        return msg['role'], msg['text'].replace('\r\n', '\n')
    def compatible(a,b):
        aid,bid=a[1]['node'],b[1]['node']
        line_prefix='line-'+segment_hash+'-'
        return signature(a)==signature(b) and (aid==bid or aid.startswith(line_prefix) or bid.startswith(line_prefix))
    def subsequence(shorter, longer):
        matches = []
        for index,row in enumerate(longer):
            if len(matches) < len(shorter) and compatible(row,shorter[len(matches)]):
                matches.append(index)
        return matches if len(matches) == len(shorter) else None
    identities={}
    for row in primary+legacy:
        node=row[1]['node']
        if node in identities and identities[node]!=signature(row):
            stats['unsupported_records']+=1
            excluded_ids.add(_id(meta.get('id')))
            return None
        identities[node]=signature(row)
    def repeat_free(channel):
        kept=[]
        nodes=set()
        for row in channel:
            node=row[1]['node']
            if node in nodes:
                stats['nonactive_records']+=1
            else:
                nodes.add(node)
                kept.append(row)
        return kept
    primary,legacy=repeat_free(primary),repeat_free(legacy)
    if not primary or not legacy:
        chosen = primary or legacy
    else:
        matches = subsequence(legacy, primary)
        if matches is not None:
            chosen = primary
            stats['nonactive_records'] += len(legacy)
        else:
            matches = subsequence(primary, legacy)
            if matches is not None:
                chosen = list(legacy)
                for row,index in zip(primary,matches):
                    chosen[index] = row
                stats['nonactive_records'] += len(primary)
            elif not ({signature(row) for row in primary} & {signature(row) for row in legacy}):
                chosen = sorted(primary+legacy, key=lambda row: row[0])
            else:
                stats['unsupported_records'] += 1
                excluded_ids.add(_id(meta.get('id')))
                return None
    if not _unique_messages([m for _,m in chosen]):
        stats['unsupported_records'] += 1
        excluded_ids.add(_id(meta.get('id')))
        return None
    return ({'id': _id(meta['id']), 'title': '', 'messages': [m for _, m in chosen]},
            (meta.get('forked_from_id'), json.dumps(meta.get('source'), sort_keys=True), meta.get('thread_source')))


def _zip_name(info):
    name=info.orig_filename.replace('\\', '/')
    parts=name.rstrip('/').split('/')
    mode=stat.S_IFMT(info.external_attr >> 16)
    if ('\0' in name or not parts or any(part in ('', '.', '..') or ':' in part for part in parts)
        or len(parts)>MAX_DEPTH or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
        or bool(info.external_attr & 0x400) or (mode==stat.S_IFDIR and not info.is_dir())):
        raise ValueError('Unsafe archive name or special member')
    # Refuse duplicate names including aliases on common case-insensitive filesystems.
    return unicodedata.normalize('NFC', '/'.join(parts)).casefold()


def _documents(path, platform, stats):
    """Yield selected streams, ignoring unrelated attachments without reading them."""
    path=path.absolute()
    if '..' in path.parts:
        raise ValueError('Input path must not traverse parent directories')
    for item in (path,*path.parents):
        if sys.platform=='darwin' and str(item) in ('/tmp','/var','/etc'):
            continue
        info=item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('Input path must not use symlinks or junctions')
    if not path.is_file() or path.stat().st_size>MAX_SOURCE_FILE:
        raise ValueError('Input must be a regular unlinked file within the size limit')
    if zipfile.is_zipfile(path):
        with path.open('rb') as f:
            # Check the directory before ZipFile allocates and decodes all member entries.
            end=zipfile._EndRecData(f)
            if (not end or end[zipfile._ECD_ENTRIES_TOTAL]>MAX_MEMBERS
                or end[zipfile._ECD_SIZE]>MAX_CENTRAL_DIRECTORY):
                raise ValueError('Archive directory exceeds limits')
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                raise ValueError('Archive has too many entries')
            selected = []
            names=set()
            for info in infos:
                canonical=_zip_name(info)
                if canonical in names:
                    raise ValueError('Duplicate archive member name')
                names.add(canonical)
                name = Path(info.filename.replace('\\', '/')).name.lower()
                match = (platform == 'chatgpt' and re.fullmatch(r'conversations(?:-[^/]*)?\.json', name)) or (platform == 'claude' and name == 'conversations.json') or (platform == 'codex' and name.endswith('.jsonl'))
                if match and not info.is_dir():
                    selected.append(info)
            stats['selected_documents'] += len(selected)
            stats['ignored_members'] += len(infos)-len(selected)
            if not selected:
                raise ValueError('No supported conversation documents in selected archive')
            stats['selected_bytes'] += sum(info.file_size for info in selected)
            if sum(info.file_size for info in selected) > MAX_SELECTED:
                raise ValueError('Selected data exceeds size limit')
            for info in selected:
                if info.flag_bits & 1 or (platform == 'codex' and info.file_size > MAX_CODEX_SEGMENT):
                    raise ValueError('Selected member exceeds limits or is encrypted')
                if info.file_size > max(1, info.compress_size)*MAX_RATIO:
                    raise ValueError('Selected member exceeds compression ratio limit')
                with archive.open(info) as stream:
                    yield stream
    else:
        size = path.stat().st_size
        if size > MAX_SELECTED or (platform == 'codex' and size > MAX_CODEX_SEGMENT):
            raise ValueError('Selected data exceeds size limit')
        stats['selected_documents'] += 1
        stats['selected_bytes'] += size
        with path.open('rb') as stream:
            yield stream


def _decoder():
    def pairs(items):
        result=dict(items)
        if len(result)!=len(items):
            raise ValueError('Duplicate JSON object keys')
        return result
    def invalid_constant(_):
        raise ValueError('Non-finite JSON number')
    return json.JSONDecoder(object_pairs_hook=pairs, parse_constant=invalid_constant)


def _validate_tree(obj):
    """Bound decoded structure and reject unpaired surrogates that cannot be UTF-8."""
    remaining=MAX_RECORD_ITEMS
    pending=[(obj,0)]
    while pending:
        value,depth=pending.pop()
        remaining-=1
        if remaining<0 or depth>MAX_DEPTH:
            raise ValueError('JSON record exceeds nesting or item limits')
        if isinstance(value,dict):
            if len(value)*2>remaining:
                raise ValueError('JSON record exceeds item limit')
            for key,child in value.items():
                key.encode('utf-8')
                pending.append((child,depth+1))
                remaining-=1
        elif isinstance(value,list):
            if len(value)>remaining:
                raise ValueError('JSON record exceeds item limit')
            pending.extend((child,depth+1) for child in value)
        elif isinstance(value,str):
            value.encode('utf-8')
        elif isinstance(value,float) and not math.isfinite(value):
            raise ValueError('Non-finite JSON number')


def _array(stream):
    """Incrementally decode one bounded JSON array, checking its complete syntax."""
    reader = io.TextIOWrapper(stream, encoding='utf-8-sig')
    decoder = _decoder()
    parts=[]
    state='start'
    count=length=depth=items=0
    quoted=escaped=False
    try:
        while block:=reader.read(CHUNK_SIZE):
            begin=0
            for index,char in enumerate(block):
                if state!='record':
                    if char in ' \r\n\t':
                        continue
                    if state=='start' and char=='[':
                        state='first'
                        continue
                    if state=='first' and char==']':
                        state='end'
                        continue
                    if state in ('first','next'):
                        state='record'
                        begin=index
                    else:
                        raise ValueError('Malformed JSON array')
                if quoted:
                    if escaped:
                        escaped=False
                    elif char=='\\':
                        escaped=True
                    elif char=='"':
                        quoted=False
                    continue
                if char=='"':
                    quoted=True
                elif char in '[{':
                    depth+=1
                    if depth>MAX_DEPTH:
                        raise ValueError('JSON record exceeds nesting limit')
                elif not depth and char in ',]':
                    parts.append(block[begin:index])
                    candidate=''.join(parts)
                    if len(candidate.encode('utf-8'))>MAX_CONVERSATION:
                        raise ValueError('Conversation exceeds size limit')
                    count+=1
                    if count>MAX_CONVERSATIONS:
                        raise ValueError('Too many conversations')
                    value=decoder.decode(candidate.rstrip(' \r\n\t'))
                    _validate_tree(value)
                    parts=[]
                    length=items=0
                    state='next' if char==',' else 'end'
                    yield value
                elif char in ']}':
                    depth-=1
                    if depth<0:
                        raise ValueError('Malformed JSON array')
                if char in '[{,:"':
                    items+=1
                    if items>MAX_RECORD_ITEMS*2:
                        raise ValueError('JSON record exceeds item limit')
            if state=='record':
                parts.append(block[begin:])
                length+=len(block)-begin
                if length>MAX_CONVERSATION:
                    raise ValueError('Conversation exceeds size limit')
        if state!='end':
            raise ValueError('Malformed JSON array')
    finally:
        reader.detach()


def parse(path: Path, platform: str, *, withheld=None, dispositions=None, branch_identities=None):
    """Return (conversations, integer counters); never modify the input."""
    if platform not in ('chatgpt', 'claude', 'codex'):
        raise ValueError('Unsupported import platform. Select ChatGPT, Claude account export or Codex rollout.')
    stats = Counter({key:0 for key in (
        'missing_dates','dropped_records','unsupported_records','nonactive_records',
        'restricted_conversations','duplicate_conversations','selected_documents','ignored_members',
        'selected_bytes','selected_conversations','estimated_current_branch','normalized_bytes',
        'normalized_messages','normalized_conversations','unidentified_records'
    )})
    output = []
    excluded_ids = set()
    omitted={}
    def mark(key, reason):
        if not key:
            return
        if omitted.get(key)!='restricted':
            omitted[key]=reason
        excluded_ids.add(key)
    def retain(row):
        stats['normalized_bytes']+=len(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
        stats['normalized_messages']+=len(row['messages'])
        stats['normalized_conversations']+=1
        if (stats['normalized_bytes']>MAX_NORMALIZED_BYTES or stats['normalized_messages']>MAX_NORMALIZED_MESSAGES
            or stats['normalized_conversations']>MAX_NORMALIZED_CONVERSATIONS):
            raise ValueError('Normalized import exceeds memory limits. Select a smaller complete export.')
    def selected():
        stats['selected_conversations']+=1
        if stats['selected_conversations']>MAX_CONVERSATIONS:
            raise ValueError('Too many selected conversation records')
    def finish(rows, accepted):
        if withheld is not None:
            withheld.update(key for key in excluded_ids if key)
        if dispositions is not None:
            dispositions.update(omitted)
        stats['accepted_source_records']=accepted
        stats['omitted_source_records']=stats['selected_conversations']-accepted
        stats['retained_conversations']=len(rows)
        stats['retained_messages']=sum(len(row['messages']) for row in rows)
        stats['withheld_known_ids']=len(omitted)
        return rows,dict(stats)
    try:
        for stream in _documents(Path(path), platform, stats):
            if platform == 'codex':
                selected()
                data=stream.read(MAX_CODEX_SEGMENT + 1)
                if len(data)>MAX_CODEX_SEGMENT:
                    raise ValueError('Selected segment exceeds size limit')
                blocked=set()
                before=stats['restricted_conversations']
                segment = _codex(data, stats, blocked)
                for key in blocked:
                    mark(key,'restricted' if stats['restricted_conversations']>before else 'ambiguous')
                if segment:
                    retain(segment[0])
                    output.append(segment)
                elif not any(blocked):
                    stats['unidentified_records']+=1
                continue
            for obj in _array(stream):
                selected()
                if not isinstance(obj, dict):
                    stats['unsupported_records'] += 1
                    stats['unidentified_records'] += 1
                    continue
                before=stats['restricted_conversations']
                row = _chatgpt(obj, stats) if platform == 'chatgpt' else _claude(obj, stats)
                aliases={_id(obj.get(field)) for field in _identity_fields(platform)}-{None}
                if platform=='chatgpt' and branch_identities is not None and aliases:
                    fingerprint=_branch_identity(obj,row)
                    if fingerprint:
                        branch_identities.extend((key,*fingerprint) for key in sorted(aliases))
                        if len(branch_identities)>MAX_NORMALIZED_CONVERSATIONS:
                            raise ValueError('Branch identity inspection exceeds memory limits')
                if row:
                    retain(row)
                    output.append(row)
                else:
                    for key in aliases:
                        mark(key,'restricted' if stats['restricted_conversations']>before else 'ambiguous')
                    if not aliases:
                        stats['unidentified_records']+=1
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, NotImplementedError, UnicodeError,
            RecursionError, TypeError, KeyError, zlib.error, EOFError, OverflowError, struct.error):
        raise ValueError('Unable to read input archive or file') from None
    except json.JSONDecodeError:
        raise ValueError('Malformed conversation JSON') from None
    if platform == 'codex':
        # Merge only disjoint, timestamp-ordered segments with matching identity metadata.
        groups = {}
        for row, identity in output:
            groups.setdefault(row['id'], []).append((row, identity))
        merged = []
        accepted=0
        for key, segments in groups.items():
            if key in excluded_ids:
                stats['unsupported_records'] += len(segments)
                continue
            if len(segments) == 1:
                merged.append(segments[0][0])
                accepted+=1
                continue
            stats['duplicate_conversations'] += len(segments) - 1
            identities = [identity for _, identity in segments]
            messages = [row['messages'] for row, _ in segments]
            if any(identity != identities[0] for identity in identities) or any(not part or any(m['created'] is None for m in part) for part in messages):
                stats['unsupported_records'] += len(segments)
                mark(key,'ambiguous')
                continue
            if any(any(a['created'] > b['created'] for a, b in zip(part, part[1:])) for part in messages):
                stats['unsupported_records'] += len(segments)
                mark(key,'ambiguous')
                continue
            messages.sort(key=lambda part: part[0]['created'])
            flat = [m for part in messages for m in part]
            if any(a[-1]['created'] >= b[0]['created'] for a, b in zip(messages, messages[1:])) or len({m['node'] for m in flat}) != len(flat):
                stats['unsupported_records'] += len(segments)
                mark(key,'ambiguous')
                continue
            merged.append({'id': segments[0][0]['id'], 'title': '', 'messages': flat})
            accepted+=len(segments)
        return finish(merged,accepted)
    ids = Counter(row['id'] for row in output)
    stats['duplicate_conversations'] = sum(n - 1 for n in ids.values() if n > 1)
    # Reject all versions, including identical ones, rather than silently choose a branch.
    for key,n in ids.items():
        if n>1:
            mark(key,'duplicate')
    rows=[row for row in output if row['id'] not in excluded_ids]
    return finish(rows,len(rows))
