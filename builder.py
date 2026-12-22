"""Personal Memory Builder. Offline by default, with explicit paths and one owner per release."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import stat
import warnings

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'engine'),str(HERE)]
if __name__=='__main__':
    sys.modules['builder']=sys.modules[__name__]
import memory
import memory_mcp as mcp

VERSION='1.0.0'
FORMAT='builder-release-v2'
DB='archive.sqlite3'
BASE={DB,*(name+'-v1.json' for name in
          ('advice-history','decision-journal','development-profile','evolution','experience-profile','project-focus'))}
SEMANTIC={'local-semantic/'+n for n in ('model_int8.onnx','tokenizer.json','user-excerpts.npz')}


def check(value,msg):
    if not value:
        raise ValueError(msg)


def owner_id(name):
    check(isinstance(name,str) and re.fullmatch('[a-z0-9][a-z0-9_-]{2,63}',name),
          'Use a distinct anonymous owner ID of 3 to 64 lowercase characters')
    return name


def absolute(path):
    check(isinstance(path,(Path,str)) and Path(path).is_absolute(),'Provide absolute paths')
    return Path(path).resolve()


def linked(p):
    try:
        info=p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0)&0x400)


def checked_path(value):
    check(isinstance(value,(Path,str)) and Path(value).is_absolute(),'Provide absolute paths')
    raw=Path(value)
    check('..' not in raw.parts,'Use a complete path without parent traversal')
    if os.name=='nt':
        check(not str(raw).startswith('\\\\') and all(':' not in k and k.rstrip(' .')==k
              for k in raw.parts[1:]),'Use a local drive and ordinary file names')
    # Accept the OS temporary-directory alias on macOS only after canonicalization.
    for ancestor in (raw,*raw.parents):
        if sys.platform=='darwin' and str(ancestor) in ('/tmp','/var','/etc'):
            continue
        check(not linked(ancestor),'Choose a direct path without symlinks or junctions')
    return raw.resolve()


def synced(path):
    aliases={'dropbox','icloud drive','mobile documents','google drive','googledrive','box sync','cloudstorage','icloudrive'}
    if any(s.casefold() in aliases or s.casefold().startswith(('onedrive','dropbox - ','google drive - '))
           for s in path.parts):
        return True
    return any(path.is_relative_to(Path(os.environ[k]).resolve()) for k in
               ('OneDrive','OneDriveCommercial','OneDriveConsumer') if os.environ.get(k))


def source_path(path):
    path=checked_path(path)
    if synced(path):
        warnings.warn('The selected input may already be cloud-synced. Prefer a local export.',stacklevel=1)
    return path


def private(path):
    path=checked_path(path)
    check(not path.is_relative_to(HERE) and not HERE.is_relative_to(path),
          'Use a private destination outside the checkout and its ancestors')
    check(not synced(path),'Store private data outside synced folders')
    for parent in (path,*path.parents):
        check(parent.name.casefold()!='.git' and not os.path.lexists(parent/'.git')
              and not ((parent/'HEAD').is_file() and (parent/'objects').is_dir() and (parent/'refs').is_dir()),
              'Store private files outside version-controlled folders')
    return path


def check_package():
    manifest=HERE/'SHA256SUMS.txt'
    if not manifest.exists():
        return False
    checked=set()
    check(not linked(manifest),'Linked software manifest')
    for line in manifest.read_text(encoding='utf8').splitlines():
        entry=re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_./-]+)',line)
        check(entry and all(s not in ('','.','..') for s in entry[2].split('/')),'Invalid package manifest')
        path=HERE/entry[2]
        check(path not in checked and path.is_file() and not linked(path) and path.resolve()==path
              and file_digest(path)==entry[1],'Package mismatch. Extract a clean verified release and retry.')
        checked.add(path)
    code={p for p in HERE.rglob('*.py') if not set(p.relative_to(HERE).parts)&{'.venv','.git','__pycache__'}}
    check(HERE/'builder.py' in checked and code<=checked,'Incomplete package or unlisted Python code')
    return True


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def file_digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def serialize(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def unique(items):
    result=dict(items)
    check(len(result)==len(items),'Duplicate keys in JSON')
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)


def outside_snapshot(path):
    check(not any((d/'release.json').exists() for d in path.parents),
          'Choose a private output folder outside snapshots')


def save(path,obj):
    outside_snapshot(path)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with open(path,'x',encoding='utf8',opener=lambda p,flags:os.open(p,flags,0o600)) as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')


def release_checks(folder,expected_owner):
    folder=private(folder)
    check(folder.is_dir(),'Missing release directory')
    path=folder/'release.json'
    check(path.is_file() and not linked(path),'Missing or linked manifest')
    meta=read_json(path)
    check(meta.get('format')==FORMAT,'Incompatible snapshot. Rebuild from reviewed exports with this version.')
    check(meta['format']==FORMAT and meta['owner']==owner_id(expected_owner),'Release or owner mismatch')
    names=set(meta['files'])
    check(names==BASE or names==BASE|SEMANTIC,'Unexpected release inventory')
    inventory=set()
    for item in folder.rglob('*'):
        check(not linked(item) and item.resolve()==item,'Links are prohibited in a release')
        if item.is_file():
            check(item.stat().st_nlink==1,'Hard-linked snapshot files are not permitted')
            inventory.add(item.relative_to(folder).as_posix())
        else:
            check(item.is_dir() and item==folder/'local-semantic' and names!=BASE,'Unexpected directory')
    check(inventory==names|{'release.json'},'Release has missing or unexpected files')
    for name in names:
        check(file_digest(folder/name)==meta['files'][name],'Release checksum mismatch')
    return meta


def check_readers(db,directory):
    import advice_history,experience_profile,project_focus,evolution_profile,development_profile,decision_journal
    for reader in (advice_history.read,experience_profile.read,project_focus.read,
                   evolution_profile.read,development_profile.read_book):
        check(reader(db) is not None,'A generated profile cannot be verified: '+reader.__module__)
    decision_journal.chain(read_json(directory/decision_journal.FILE))
    if (directory/'local-semantic').is_dir():
        import local_semantic as sem
        sem.verify(db,directory/'local-semantic')


def open_release(folder,expected_owner):
    folder=private(folder)
    meta=release_checks(folder,expected_owner)
    db=memory.connect(folder/DB,read_only=True)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        info=dict(db.execute('SELECT key,value FROM builder_meta'))
        check(('local_semantic' in info)==bool(SEMANTIC & set(meta['files'])),'Local index inventory mismatch')
        check(info.get('owner')==expected_owner and info.get('format')=='builder-v1','Archive identity mismatch')
        check([r[0] for r in db.execute('SELECT signature FROM archives')]==[meta['signature']],'Archive changed')
        check(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and not db.execute('PRAGMA foreign_key_check').fetchone(),'Database verification failed')
        check(not db.execute('SELECT 1 FROM chats WHERE private!=0').fetchone()
              and not db.execute("SELECT 1 FROM messages WHERE branch_position IS NULL OR created IS NULL OR role NOT IN ('user','assistant')").fetchone(),
              'Unscreened rows found')
        for name in ('chats','messages','ledger','passages','vectors','support_evidence','context_project_catalog','evidence_links'):
            check(db.execute('SELECT count(*) FROM '+name).fetchone()[0]==meta['counts'][name],'Count mismatch')
        check_readers(db,folder)
        return db
    except BaseException:
        db.close()
        raise


def publish(out,owner,populate):
    out=private(out)
    outside_snapshot(out)
    check(not out.exists(),'Choose an unused output directory. Previous releases are immutable.')
    out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.building-') as temp:
        stage=Path(temp)/'release'
        stage.mkdir(mode=0o700)
        populate(stage)
        with closing(open_release(stage,owner)):
            pass
        check(not out.exists(),'Output already exists')
        stage.rename(out)
    return read_json(out/'release.json')


def build(config,plan,out,*,demo=False):
    from intake import plan_for,SUPPLEMENT
    from assemble import assemble
    cfg,current,rows=plan_for(config)
    check(current==read_json(private(plan)),'Plan changed. Inspect again and review changes.')
    check(rows,'No eligible messages. Review screening, dates and supported inputs.')
    def populate(stage):
        counts=assemble(cfg,current,rows,stage,demo=demo)
        check(digest(serialize(read_json(private(config))))==current['config_hash']
              and current==read_json(private(plan)) and all(
                  file_digest(source_path(src['path']))==observed['sha256']
                  for src,observed in zip(cfg['sources'],current['inputs'],strict=True)),
              'Plan changed while building. Inspect again before switching releases.')
        for field in SUPPLEMENT:
            if field in cfg:
                check(file_digest(private(cfg[field]))==current['supplements'][field],'Supplement changed')
        files=BASE|SEMANTIC if 'model_dir' in cfg else BASE
        save(stage/'release.json',dict(format=FORMAT,software=VERSION,owner=cfg['owner'],signature=current['signature'],
            counts=counts,files={name:file_digest(stage/name) for name in sorted(files)}))
    return publish(out,cfg['owner'],populate)


def restore(source,owner,out):
    source=private(source)
    check(not private(out).is_relative_to(source),'Choose a separate restore location')
    meta=release_checks(source,owner)
    def copy(stage):
        for name in [*meta['files'],'release.json']:
            (stage/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/name,stage/name)
    return publish(out,owner,copy)


def demo(out):
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp).resolve()
        source=root/'conversations.json'
        shutil.copyfile(HERE/'examples'/'conversations.json',source)
        cfg=root/'owner.json'
        save(cfg,dict(format='builder-config-v1',owner='demo',shared=False,exclude=['held'],
                      sources=[dict(platform='chatgpt',path=str(source))]))
        from intake import plan_for
        plan=root/'plan.json'
        save(plan,plan_for(cfg)[1])
        return build(cfg,plan,out,demo=True)


def send(obj):
    print(json.dumps(obj,ensure_ascii=True,allow_nan=False),flush=True)


def serve(db,folder,*,authorized=lambda: True):
    # Read sealed snapshots only. A refresh requires reconnecting the client.
    def stamps():
        state={}
        for p in folder.rglob('*'):
            if linked(p):
                raise ValueError('Linked file in snapshot')
            s=p.stat()
            state[p]=(s.st_size,s.st_mtime_ns,s.st_ino,s.st_nlink)
        return state
    first=stamps()
    def valid():
        try:
            return authorized() and stamps()==first
        except Exception:
            return False
    while raw:=sys.stdin.buffer.readline(262145):
        if len(raw)>262144:
            send(dict(jsonrpc='2.0',id=None,error=dict(code=-32600,message='Frame exceeds 256 KiB. Reconnect.')))
            return
        ident=None
        try:
            req=json.loads(raw.decode('utf8'),object_pairs_hook=unique)
            if not (isinstance(req,dict) and req.get('jsonrpc')=='2.0' and isinstance(req.get('method'),str)
                    and ('id' not in req or type(req['id']) in (str,int))):
                send(dict(jsonrpc='2.0',id=None,error=dict(code=-32600,message='Invalid request')))
                continue
            if 'id' not in req:
                continue
            ident=req['id']
            params=req.get('params',{})
            check(isinstance(params,dict),'Malformed parameters')
            if not valid():
                send(dict(jsonrpc='2.0',id=ident,error=dict(code=-32603,message='Snapshot changed or access revoked. Reconnect.')))
                return
            result=mcp.dispatch(db,req['method'],params)
            body={'result':result}
        except Exception as error:
            code=-32601 if isinstance(error,LookupError) else -32700 if isinstance(error,json.JSONDecodeError) else -32602
            body={'error':dict(code=code,message='Unsupported method or malformed request')}
        if not valid():
            send(dict(jsonrpc='2.0',id=ident,error=dict(code=-32603,message='Snapshot changed or access revoked. Reconnect.')))
            return
        send(dict(jsonrpc='2.0',id=ident,**body))


def quick_demo():
    """A walkthrough with verified excerpts, not a generated assistant response."""
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp).resolve()/'practice'
        demo(folder)
        with closing(open_release(folder,'demo')) as db:
            print('Personal Memory Builder | Fictional example | Local, no API key')
            print('\nCan I send Harbor to print?\n')
            evidence=[]
            for node in ('h1','h2','h3'):
                row=mcp.call_tool(db,'get_source_message',{'chat_id':'harbor','node':node})
                evidence.append(row['text'])
                print(f"{row['date']}  {row['role']}  [{row['citation']}]")
                print(row['text']+'\n')
            check('blue covers' in evidence[0] and 'rehearsal passed' in evidence[1]
                  and all(t in evidence[2] for t in ('amber covers','signed proof','real print failed')),
                  'Unexpected evidence in the example. Recheck the software.')
            check(not mcp.call_tool(db,'get_source_message',{'chat_id':'held','node':'p1'}),
                  'Example exclusion failed')
            print('Example interpretation: Wait for the signed proof. The cover changed to amber.')
            print('The rehearsal passed, but the real print failed. Quantity is unknown.')
            print('One excluded chat stayed out. This practice copy is temporary.')
            print('\nNext: run builder.py setup in a private terminal. See START_HERE.md.')


GUIDED=('setup','review','refresh','check','connect','test-connection','disconnect','remove','serve-client')


def main():
    if sys.argv[1:2] and sys.argv[1] in GUIDED:
        import guided
        return guided.main(sys.argv[1:])
    parser=argparse.ArgumentParser(description=__doc__,epilog='Start with demo, then setup. Use COMMAND --help for options.')
    parser.add_argument('--version',action='version',version=VERSION)
    sub=parser.add_subparsers(dest='command',required=True)
    fb=sub.add_parser('feedback',help='Save one private, opt-in rating outside all snapshots')
    fb.add_argument('--out',required=True,help='Unused absolute path in private storage')
    fb.add_argument('--tool',choices=sorted(mcp.TOOLS),required=True)
    fb.add_argument('--rating',choices=('helpful','partial','unhelpful'),required=True)
    fb.add_argument('--issue',choices=('none','topic','timing','citation','incomplete','scope','speed','other'),default='none')
    for name in GUIDED:
        sub.add_parser(name)
    for cmd in ('init','inspect','build','demo','verify','restore','ask','serve','bindings','catalog','doctor','journal','queue'):
        p=sub.add_parser(cmd)
        if cmd in ('init','inspect','build'):
            p.add_argument('--config',required=True)
        if cmd in ('inspect','build'):
            p.add_argument('--plan',required=True)
        if cmd=='build':
            p.add_argument('--approve-local',required=True,action='store_true')
        if cmd in ('build','demo','restore','journal','queue'):
            p.add_argument('--out',required=cmd!='demo',help='New private directory or file (demo defaults to temporary storage)')
        if cmd in ('verify','ask','serve','restore','bindings','journal','queue'):
            p.add_argument('--release',required=True)
            p.add_argument('--owner',required=True)
        if cmd=='journal':
            p.add_argument('--request',required=True)
        if cmd=='ask':
            p.add_argument('tool',choices=sorted(mcp.TOOLS))
            p.add_argument('--args',help='JSON or - for standard input',default='{}')
    a=parser.parse_args()
    cmd=a.command
    if cmd=='feedback':
        from datetime import datetime,timezone
        path=private(a.out)
        check(not any((d/'release.json').exists() for d in path.parents),
              'Choose a private feedback folder outside snapshots')
        save(path,dict(format='builder-feedback-v1',version=VERSION,day=datetime.now(timezone.utc).date().isoformat(),
                      tool=a.tool,rating=a.rating,issue=a.issue))
        return send(dict(status='Saved locally. No question, excerpt, or account ID recorded.'))
    if cmd=='doctor':
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE VIRTUAL TABLE probe USING fts5(text)')
            db.execute("SELECT json_extract('{}','$.x')")
        check(sys.version_info>=(3,11) and sqlite3.sqlite_version_info>=(3,35,0),'Python 3.11+ and SQLite 3.35+ required')
        return send(dict(version=VERSION,python=sys.version.split()[0],sqlite=sqlite3.sqlite_version,fts5=True,
                         tools=len(mcp.TOOLS),package='verified' if check_package() else 'source without checksum manifest'))
    if cmd=='catalog':
        return send(mcp.dispatch(None,'tools/list',{}))
    if cmd=='init':
        cfg=dict(format='builder-config-v1',owner=secrets.token_hex(10),shared=True,
                 sources=[dict(platform='chatgpt',path='REPLACE_WITH_ABSOLUTE_EXPORT_PATH')],
                 exclude=[],hold_terms=[],allow={},projects={},families={})
        save(private(a.config),cfg)
        return send(dict(owner=cfg['owner'],status='Edit the private template before inspection'))
    if cmd=='inspect':
        from intake import plan_for
        plan=plan_for(a.config)[1]
        save(private(a.plan),plan)
        return send(dict(counts=plan['counts'],inputs=len(plan['inputs']),next='Review private inventory and warnings'))
    if cmd=='build':
        meta=build(a.config,a.plan,a.out)
    elif cmd=='demo':
        if not a.out:
            return quick_demo()
        meta=demo(a.out)
    elif cmd=='restore':
        meta=restore(a.release,a.owner,a.out)
    else:
        folder=private(a.release)
        with closing(open_release(folder,a.owner)) as db:
            if cmd=='serve':
                return serve(db,folder)
            if cmd=='journal':
                import decision_journal as journal,advice_history
                from screening import clean
                req=read_json(private(a.request))
                check(clean(serialize(req))==serialize(req),'Remove credentials before recording a proposal')
                data=journal.append(db,advice_history.read(db),read_json(folder/journal.FILE),req)
                save(private(a.out),dict(owner=a.owner,journal=data))
                return send(dict(entries=len(data['entries']),status='staged for the next build'))
            if cmd=='queue':
                from review_queue import prepare
                report=prepare(db,folder)
                save(private(a.out),report)
                return send(dict(status='private review queue created',groups=len(report['groups'])))
            if cmd=='bindings':
                from profile_build import snapshot
                return send(dict(snapshot(db),archive=read_json(folder/'release.json')['signature']))
            if cmd=='ask':
                args=json.loads(sys.stdin.read() if a.args=='-' else a.args,object_pairs_hook=unique)
                return send(mcp.call_tool(db,a.tool,args))
            meta=read_json(folder/'release.json')
    send(dict(status='verified',owner=meta['owner'],counts=meta['counts'],tools=len(mcp.TOOLS)))


def cli():
    if os.name=='posix':
        os.umask(0o077)
    try:
        main()
    except (ValueError,EOFError,KeyError,TypeError,sqlite3.Error,ImportError,AttributeError,OSError,OverflowError,RecursionError) as error:
        message=str(error) if type(error) is ValueError else type(error).__name__+' (check files, format, dependencies and permissions)'
        sys.exit('Stopped: '+message)


if __name__=='__main__':
    cli()
