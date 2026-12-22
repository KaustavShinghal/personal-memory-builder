"""Offline evidence check. Does not score an AI's final answers."""
from contextlib import closing
import argparse
import json
from pathlib import Path
import time
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import builder as b


def sources(value):
    if isinstance(value,list):
        for entry in value:
            yield from sources(entry)
    if isinstance(value,dict):
        if all(k in value for k in ('chat_id','node','text','role')):
            yield value
        for entry in value.values():
            yield from sources(entry)


def test_cases(db,cases):
    report=[]
    b.check(isinstance(cases,list) and cases,'No tests supplied')
    for i,case in enumerate(cases):
        b.check(set(case)<={'tool','args','expect','forbid','empty','no_sources'},'Unsupported check field')
        b.check(case.get('expect') or case.get('forbid') or case.get('empty') is True or case.get('no_sources') is True,
                'Expected at least one assertion')
        started=time.perf_counter()
        result=b.mcp.call_tool(db,case['tool'],case['args'])
        elapsed=time.perf_counter()-started
        body=b.serialize(result)
        found=list(sources(result))
        checks=[]
        for need in case.get('expect',[]):
            b.check(isinstance(need,list) and len(need)==4 and all(isinstance(s,str) and s.strip() for s in need),
                    'Expected [chat_id,node,role,exact excerpt]')
            chat,node,role,quote=need
            row=db.execute('SELECT role,text FROM messages WHERE chat_id=? AND node=?',(chat,node)).fetchone()
            checks.append(bool(row and row[0]==role and quote in row[1] and any(s['chat_id']==chat and
                 s['node']==node and s['role']==role and quote in s['text'] for s in found)))
        for term in case.get('forbid',[]):
            b.check(isinstance(term,str) and term.strip(),'Expected nonempty disallowed text')
            checks.append(term.casefold() not in body.casefold())
        if case.get('empty') is True:
            checks.append(result is None or result==[])
        if case.get('no_sources') is True:
            checks.append(not found)
        report.append(dict(case=i+1,tool=case['tool'],passed=all(checks),checks=len(checks),
                           failures=[j+1 for j,c in enumerate(checks) if not c],
                           response_chars=len(body),elapsed_ms=round(elapsed*1000,1)))
    return dict(cases=len(cases),passed=sum(r['passed'] for r in report),results=report)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--release',type=Path,required=True)
    p.add_argument('--owner',required=True)
    p.add_argument('--cases',type=Path)
    args=p.parse_args()
    cases=b.read_json(b.private(args.cases) if args.cases else b.HERE/'examples'/'checks.json')
    with closing(b.open_release(args.release,args.owner)) as db:
        report=test_cases(db,cases)
    print(json.dumps(report))
    raise SystemExit(0 if report['passed']==report['cases'] else 1)
