"""Optional disposable throughput and retrieval check. No personal data."""
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
import time
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import builder as b
from intake import plan_for

def run(count=2500):
    def case(i):
        name='Notebook'+str(i)
        prev=None
        turns={}
        for pos,(role,body) in enumerate([
                ('user',f'For {name} I decided to choose linen once a written estimate arrives.'),
                ('assistant','I recommend selecting linen now. The preview passed.'),
                ('user',f'Correction for {name}. Use cotton instead. The sample shrank. Still wait for the written estimate.')]):
            node='p'+str(pos)
            turns[node]={'parent':prev,'message':{'author':{'role':role},'create_time':1704067200+i*60+pos,
                'content':{'content_type':'text','parts':[body]}}}
            prev=node
        return dict(id='chat'+str(i),title=name,current_node=prev,mapping=turns)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        source=root/'example.zip'
        with zipfile.ZipFile(source,'w',zipfile.ZIP_DEFLATED) as z:
            for first in range(0,count,500):
                z.writestr('conversations-'+str(first)+'.json',json.dumps([case(i) for i in range(first,min(count,first+500))]))
        cfg=root/'config.json'
        plan=root/'plan.json'
        out=root/'release'
        b.save(cfg,dict(format='builder-config-v1',owner='synthetic',sources=[dict(platform='chatgpt',path=str(source))],
                        shared=False,exclude=['chat7']))
        start=time.perf_counter()
        b.save(plan,plan_for(cfg)[1])
        inspected=time.perf_counter()
        meta=b.build(cfg,plan,out)
        built=time.perf_counter()
        b.check(meta['counts']['chats']==count-1 and meta['counts']['messages']==(count-1)*3,'Coverage drift')
        with closing(b.open_release(out,'synthetic')) as db:
            verified=time.perf_counter()
            for i in (1, count//2, count-1):
                result=b.mcp.call_tool(db,'get_task_context',dict(task='What now?',recent_context=f'Notebook{i}'))
                b.check({s['chat_id'] for s in result['sources']}=={'chat'+str(i)},'Focus leaked across topics')
                b.check(any(s['node']=='p2' and 'cotton' in s['text'] for s in result['sources']),'Correction missed')
            b.check(b.mcp.call_tool(db,'get_source_message',dict(chat_id='chat7',node='p0')) is None,'Excluded source')
            elapsed=time.perf_counter()
        print(json.dumps(dict(inputs=count,counts=meta['counts'],inspected_s=round(inspected-start,3),
              build_s=round(built-inspected,3),verified_s=round(verified-built,3),queries_s=round(elapsed-verified,3),
              release_bytes=sum(f.stat().st_size for f in out.iterdir()),checks=4)))

if __name__=='__main__':
    run()
