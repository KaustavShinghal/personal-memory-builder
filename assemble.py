"""Turn the approved normalized rows into a fresh standalone archive."""
from array import array
from collections import defaultdict
from contextlib import closing
import json
import math
import re
import shutil
import sys

from builder import check, digest, serialize, private, read_json, file_digest
import memory
import memory_mcp
import task_context as tc
import evidence_links as links
import project_history as ph
import profile_build
from screening import clean
from experience_index import PASTED, WRAPPER, sensitive

SCHEMA = """
CREATE TABLE builder_meta(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE history_registry(chat_id TEXT PRIMARY KEY REFERENCES chats(id),origin TEXT,source TEXT,project TEXT,family TEXT);
CREATE INDEX family_index ON history_registry(family);
CREATE VIRTUAL TABLE message_search USING fts5(text,title,project,context,content='',tokenize='porter unicode61');
CREATE TABLE imported_history(chat_id TEXT PRIMARY KEY,origin TEXT,source TEXT,project TEXT,parent TEXT,transcript TEXT,support INTEGER);
CREATE TABLE imported_lines(chat_id TEXT,node TEXT,line INTEGER,PRIMARY KEY(chat_id,node));
CREATE TABLE support_evidence(id INTEGER PRIMARY KEY,chat_id TEXT,node TEXT,created REAL,text TEXT);
CREATE VIRTUAL TABLE support_search USING fts5(text,project,content='',tokenize='porter unicode61');
"""
SIGNALS = [
    ('correction',r'\b(?:correction|instead|actually|i changed|no longer|i meant|revised|replace)\b'),
    ('preference',r"\b(?:i (?:prefer|like|always|usually)|my preference|please always|by default)\b"),
    ('decision',r"\b(?:i (?:approve[d]?|chose|decided)|we decided|let.s use|only if|must|wait for|do not)\b"),
    ('feedback',r"\b(?:i tried|i found|i measured|failed|passed|improved|worked|still broken|i learned)\b")]
SIGNALS=[(k,re.compile(p,re.I)) for k,p in SIGNALS]


def index_chat(db,chat,groups,lookup):
    key=chat['id']
    project=chat['project']
    messages=chat['messages']
    dates=[m['created'] for m in messages]
    db.execute('INSERT INTO chats VALUES (?,?,?,?,?,0,?)',
               (key,chat['title'],min(dates),max(dates),messages[-1]['node'],digest(serialize(chat))))
    db.execute('INSERT INTO history_registry VALUES (?,?,?,?,?)',
               (key,chat['platform'],'export',project,chat['family']))
    previous=None
    last_owner=None
    span_number=0
    for pos,m in enumerate(messages):
        node,role,at,text=(m[x] for x in ('node','role','created','text'))
        msg=db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?,?)',(key,node,previous,role,at,pos,text))
        previous=node
        db.execute('INSERT INTO message_search(rowid,text,title,project,context) VALUES(?,?,?,?,?)',
                   (msg.lastrowid,text,chat['title'],project,''))
        for passage,refs in memory.windows([m]):
            p=db.execute('INSERT INTO passages(chat_id,position,text,sources) VALUES(?,?,?,?)',
                         (key,span_number,passage,serialize(refs)))
            db.execute('INSERT INTO passage_search(rowid,text,title) VALUES(?,?,?)',(p.lastrowid,passage,chat['title']))
            span_number+=1
        # All derived observations are provisional, verbatim excerpts with an active source.
        if WRAPPER.search(text) or PASTED.search(text) or sensitive(text) or '[REDACTED]' in text:
            last_owner=None
            continue
        cue=next(((k,match.start()) for k,rx in SIGNALS if (match:=rx.search(text))),('project_status',0))
        start=max(0,cue[1]-95)
        quote=text[start:start+420].strip()
        if not quote or text.count(quote)!=1:
            continue
        point=(key,node,quote)
        if last_owner and (role=='assistant' or cue[0]=='correction'):
            relation='reported_check' if role=='assistant' else 'revision'
            if links.verified_pair(db,relation,point,last_owner):
                db.execute('INSERT INTO evidence_links VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (digest(serialize([point,last_owner])),project,relation,
                     'Adjacent evidence. Verify whether both turns address the same issue.',*point,*last_owner))
        if role=='user':
            last_owner=point
            ident=digest(serialize([key,node,quote]))
            ev=[dict(chat_id=key,node=node,quote=quote)]
            db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?)',
                       (ident,cue[0],project,quote,serialize(ev),key,at,'candidate',None))
            groups[project].append((ident,at))
            lookup[(key,node)]=(ident,chat['family'],quote)


def build_projects(db,groups):
    for name,rows in sorted(groups.items()):
        pid=digest(name)[:24]
        dates=[t for _,t in rows]
        db.execute('INSERT INTO context_project_catalog VALUES(?,?,?,?,?)',(pid,name,len(rows),min(dates),max(dates)))
        db.executemany('INSERT INTO context_project_members VALUES(?,?,?)',[(pid,k,t) for k,t in rows])


def import_approved(db,path,approval,signature,groups):
    """Import only selected claims as candidates. Recheck every source before use."""
    import enrichment
    check(isinstance(approval,dict) and approval,'Expected a nonempty candidate ID to category mapping')
    pending=dict(approval)
    with path.open(encoding='utf8') as f:
        for line in f:
            r=json.loads(line)
            if 'owner' in r:
                check(r['owner']==db.execute("SELECT value FROM builder_meta WHERE key='owner'").fetchone()[0],
                      'Candidate belongs to another owner')
            check(r['kind']=='candidate' and r['signature']==signature,'Wrong candidate archive')
            ident=r['id']
            if ident not in pending:
                continue
            k=pending.pop(ident)
            chat,node,claim,quote=(r[n] for n in ('chat_id','node','candidate','quote'))
            check(k in memory_mcp.KINDS and enrichment.digest(enrichment.dump((chat,node,claim,quote)))==ident,
                  'Unknown category or edited candidate')
            row=db.execute("""SELECT m.text,m.created,r.project FROM messages m JOIN history_registry r
                        ON r.chat_id=m.chat_id WHERE m.chat_id=? AND m.node=? AND m.role='user'""",(chat,node)).fetchone()
            check(row and 1<=len(quote)<=520 and row[0].count(quote)==1 and 1<=len(claim)<=620
                  and not (sensitive(claim) or sensitive(row[0]) or WRAPPER.search(row[0]) or PASTED.search(row[0])),
                  'Restricted, missing or ambiguous source')
            db.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?)',(ident,k,row[2],claim,
                       serialize([dict(chat_id=chat,node=node,quote=quote)]),chat,row[1],'candidate',None))
            groups[row[2]].append((ident,row[1]))
    check(not pending,'Approved candidate IDs missing from the reviewed file')


def add_cards(db,filename,lookup,signature):
    spec=read_json(filename)
    check(spec['signature']==signature,'Stale working profile. Review all sources before updating.')
    cards=[]
    for card in spec['cards']:
        check(card.get('reviewed') is True and 1<=len(card['statement'])<=620 and 1<=len(card['scope'])<=100,
              'Every working card needs explicit review, a statement and scope')
        refs=[lookup[(e['chat_id'],e['node'])] for e in card['evidence']]
        check(2<=len(refs)<=6 and len({r[1] for r in refs})>=2 and
              len({' '.join(r[2].lower().split()) for r in refs})>=2,'Independent source families required')
        cards.append(dict(scope=card['scope'],statement=card['statement'],evidence_ids=[r[0] for r in refs]))
    check(tc.save_profile(db,cards)==len(cards),'A working card failed validation')


def vectors(db,path,signature):
    import enrichment
    check(sys.byteorder=='little','Embedding reader requires little-endian hardware')
    want={r['passage_id']:enrichment.source_id(r) for r in enrichment.sources(db,signature,'embeddings')}
    dimension=None
    with path.open(encoding='utf8') as f:
        for line in f:
            row=json.loads(line)
            if 'owner' in row:
                check(row['owner']==db.execute("SELECT value FROM builder_meta WHERE key='owner'").fetchone()[0],
                      'Vector belongs to another owner')
            pid=row['passage_id']
            check(row['kind']=='embedding' and row['signature']==signature and type(pid) is int
                  and pid in want and want.pop(pid)==row['id'],'Stale, duplicate or unknown vector')
            vs=row['vector']
            check(isinstance(vs,list) and 1<=len(vs)<=16384 and
                  all(type(x) in (int,float) and math.isfinite(x) for x in vs),'Invalid vector')
            dimension=dimension or len(vs)
            length=math.hypot(*vs)
            check(dimension==len(vs) and math.isfinite(length) and length>0,'Vector dimensions or norm invalid')
            db.execute('INSERT INTO vectors VALUES(?,?)',(pid,array('f',[v/length for v in vs]).tobytes()))
    check(not want and dimension,'Incomplete vector set')


def support(db,path,signature):
    data=read_json(path)
    check(data['signature']==signature,'Review supporting material for the current screening')
    for i,r in enumerate(data['records'],1):
        check(r['reviewed'] is True and r['kind'] in ('artifact','subagent') and type(r['created']) in (int,float)
              and 0<r['created']<4102444800,'Review supporting records first')
        title=db.execute('SELECT project FROM history_registry WHERE chat_id=?',(r['parent'],)).fetchone()
        check(title and 0<len(r['text'])<=16000,'Supporting material needs an included parent and bounded text')
        body=clean(r['text'])
        chat='support:'+str(i)
        origin='antigravity' if r['kind']=='artifact' else 'subagent'
        db.execute('INSERT INTO imported_history VALUES(?,?,?,?,?,?,1)',
                   (chat,origin,'reviewed',title[0],r['parent'],'reviewed-record'))
        db.execute('INSERT INTO imported_lines VALUES(?,?,?)',(chat,'item',i))
        db.execute('INSERT INTO support_evidence VALUES(?,?,?,?,?)',(i,chat,'item',r['created'],body))
        db.execute('INSERT INTO support_search(rowid,text,project) VALUES(?,?,?)',(i,body,title[0]))


def import_journal(db,folder,cfg):
    import advice_history, decision_journal as journal
    from development_profile import checked, owner_binding
    from memory_inspection import Window
    source=read_json(private(cfg['journal_file']))
    check(source['owner']==cfg['owner'],'Journal belongs to another owner')
    cases=advice_history.read(db)
    index={c['key']:c for c in cases['cases']}
    for entries in journal.chain(source['journal']).values():
        first=entries[0]
        check(first.get('owner')==owner_binding(db),'Journal proposal owner binding missing or changed')
        anchor=index.get(first['case'])
        check(anchor and journal.binding(anchor)==first['binding'],'Journal case changed')
        for entry in entries[1:]:
            e=entry['event']
            check(e['chat_id'] not in cases['exclusions'] and checked(db,e,Window(),'all'),
                  'Recheck journal evidence after refresh')
    destination=folder/journal.FILE
    check(read_json(destination)==journal.blank(),'Expected a fresh journal')
    destination.write_text(tc.json_text(source['journal']),encoding='utf8')


def assemble(cfg,plan,chats,directory,*,demo=False):
    signature=plan['signature']
    groups=defaultdict(list)
    lookup={}
    path=directory/'archive.sqlite3'
    with closing(memory.connect(path)) as db:
        db.executescript(SCHEMA+ph.SCHEMA+links.SCHEMA+tc.SCHEMA)
        with db:
            db.execute('INSERT INTO archives VALUES(?)',(signature,))
            db.executemany('INSERT INTO builder_meta VALUES(?,?)',[('format','builder-v1'),('owner',cfg['owner'])])
            for chat in chats:
                index_chat(db,chat,groups,lookup)
            if 'candidate_file' in cfg:
                import_approved(db,private(cfg['candidate_file']),cfg['reviewed_candidates'],signature,groups)
            build_projects(db,groups)
            if 'support_file' in cfg:
                support(db,private(cfg['support_file']),signature)
            if 'vectors_file' in cfg:
                vectors(db,private(cfg['vectors_file']),signature)
        tc.index_user_messages(db)
        if 'cards_file' in cfg:
            add_cards(db,private(cfg['cards_file']),lookup,signature)
        if demo:
            from builder import HERE
            spec=read_json(HERE/'examples'/'reviews.json')
            spec['bindings']=profile_build.snapshot(db)
            spec['bindings']['archive']=signature
        else:
            spec=read_json(private(cfg['review_file'])) if 'review_file' in cfg else {}
        if spec:
            check(spec['bindings'].pop('archive')==signature,'Review file belongs to a different screened archive')
            check(clean(serialize(spec))==serialize(spec),'Remove credentials before reviewing notes')
        profile_build.compile_profiles(db,directory,spec)
        if 'journal_file' in cfg:
            import_journal(db,directory,cfg)
        if 'model_dir' in cfg:
            import local_semantic
            folder=directory/'local-semantic'
            folder.mkdir()
            for name in ('tokenizer.json','model_int8.onnx'):
                shutil.copyfile(private(cfg['model_dir'])/name,folder/name)
                check(file_digest(folder/name)==plan['supplements'][name],'Model asset changed during installation')
            local_semantic.build(db,folder)
        db.commit()
        return {k:db.execute('SELECT COUNT(*) FROM '+k).fetchone()[0] for k in
            ('chats','messages','passages','ledger','context_project_catalog','evidence_links','vectors','support_evidence')}
