"""End-to-end trials with contradictory unrelated owners. No archive or network needed."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import builder as b
import enrichment
from intake import plan_for
import profile_build

EXAMPLES=b.HERE/'examples'
TOOLS=b.mcp.TOOLS


def call(db,tool_name,**args):
    return b.mcp.call_tool(db,tool_name,args)


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.raw=self.root/'input.json'
        self.config=self.root/'cfg.json'
        self.cfg=dict(format='builder-config-v1',owner='alpha',shared=False,exclude=['held'],
                      sources=[dict(platform='chatgpt',path=str(self.raw))])
        self.data=b.read_json(EXAMPLES/'conversations.json')

    def freeze(self,n='1'):
        self.raw.write_text(json.dumps(self.data),encoding='utf8')
        self.config.write_text(json.dumps(self.cfg),encoding='utf8')
        path=self.root/('plan'+n+'.json')
        plan=plan_for(self.config)[1]
        b.save(path,plan)
        return path,plan

    def run_build(self,n='1'):
        plan,_=self.freeze(n)
        where=self.root/('release'+n)
        b.build(self.config,plan,where)
        return where

    def test_demo_and_every_tool_over_wire(self):
        out=self.root/'demo'
        before=b.demo(out)
        self.assertEqual(before['counts']['messages'],4)
        self.assertEqual(len(TOOLS),23)
        self.assertTrue(all(t.definition(k)['annotations']['readOnlyHint'] for k,t in TOOLS.items()))
        stream=[('initialize',{}),('tools/list',{})]
        for k,t in TOOLS.items():
            example=json.loads(json.dumps(t.example).replace('<chat_id from search>','harbor').replace('<node from search>','h1'))
            stream.append(('tools/call',dict(name=k,arguments=example)))
        stream.extend([('tools/call',dict(name='mutate',arguments={})),
                       ('tools/call',dict(name='get_source_message',arguments={'chat_id':'held','node':'p1'})),
                       ('tools/call',dict(name='search_history',arguments={'query':'x','limit':True})),
                       ('ping',{})])
        requests=''.join(json.dumps(dict(method=k,params=p,id=i,jsonrpc='2.0'))+'\n' for i,(k,p) in enumerate(stream))
        proc=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(b.HERE/'builder.py'),'serve','--release',str(out),'--owner','demo'],
                            input=requests,capture_output=True,text=True,cwd=self.root,timeout=60,check=True)
        output=[json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(output),len(stream))
        self.assertEqual(len(output[1]['result']['tools']),23)
        for i,response in enumerate(output[:-4]):
            self.assertEqual(response['id'],i)
            self.assertIn('result',response)
            self.assertFalse(response['result'].get('isError'),response)
        self.assertTrue(output[-4]['result']['isError'])
        self.assertEqual(output[-3]['result']['content'][0]['text'],'null')
        self.assertTrue(output[-2]['result']['isError'])
        self.assertEqual(output[-1]['result'],{})
        self.assertNotIn('TangerineExcluded',proc.stdout)
        self.assertEqual(before,b.release_checks(out,'demo'))

    def test_every_tool_two_owners_two_restores_refresh(self):
        locations=[]
        for tag,color,other in [('alpha','indigo','violet'),('bravo','violet','indigo')]:
            self.cfg['owner']=tag
            self.data=b.read_json(EXAMPLES/'conversations.json')
            self.data=json.loads(json.dumps(self.data).replace('amber',color))
            loc=self.run_build(tag)
            saved=self.root/('restored'+tag)
            b.restore(loc,tag,saved)
            locations.append((loc,tag))
            for where in (loc,saved):
                with closing(b.open_release(where,tag)) as db:
                    with self.assertRaises(sqlite3.OperationalError):
                        db.execute('DELETE FROM messages')
                    self.assertIn(color,call(db,'get_source_message',chat_id='harbor',node='h3')['text'])
                    for k,t in TOOLS.items():
                        args=json.loads(json.dumps(t.example).replace('<chat_id from search>','harbor').replace('<node from search>','h3'))
                        value=json.dumps(call(db,k,**args))
                        self.assertNotIn(other,value,k)
                        self.assertNotIn('TangerineExcluded',value,k)
                with self.assertRaises(ValueError):
                    b.open_release(where,'unrelated')
        original,owner=locations[0]
        self.cfg['exclude']=['held','harbor']
        new=self.run_build('withdraw')
        with closing(b.open_release(new,'bravo')) as db:
            self.assertIsNone(call(db,'get_source_message',chat_id='harbor',node='h3',include_alternate=True))
            self.assertFalse(call(db,'search_history',query='violet',match='phrase',include_alternate=True))
        with closing(b.open_release(original,owner)) as db:
            self.assertIn('indigo',call(db,'get_source_message',chat_id='harbor',node='h3')['text'])
        shutil.copyfile(original/'evolution-v1.json',locations[1][0]/'evolution-v1.json')
        with self.assertRaises(ValueError):
            b.open_release(locations[1][0],'bravo')

    def test_shared_plan_change_and_physical_erasure(self):
        self.cfg['shared']=True
        path,plan=self.freeze()
        self.assertEqual(plan['counts']['eligible_messages'],0)
        with self.assertRaises(ValueError):
            b.build(self.config,path,self.root/'first')
        self.cfg['allow']={r['chat_id']:r['sha256'] for r in plan['inventory'] if r['chat_id']=='harbor'}
        target=self.run_build('2')
        for p in target.iterdir():
            self.assertNotIn(b'TangerineExcluded',p.read_bytes())
            self.assertNotIn(b'green labels',p.read_bytes())
        self.data[0]['title']='Revised Harbor'
        self.raw.write_text(json.dumps(self.data),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'stale'):
            plan_for(self.config)

    def test_plan_and_interruption_and_repeat(self):
        plan,_=self.freeze()
        orig=b.file_digest(self.raw)
        first=b.build(self.config,plan,self.root/'one')
        self.assertEqual(b.file_digest(self.raw),orig)
        with self.assertRaises(ValueError):
            b.build(self.config,plan,self.root/'one')
        second=b.build(self.config,plan,self.root/'two')
        self.assertEqual(first['signature'],second['signature'])
        self.assertEqual(first['counts'],second['counts'])
        self.raw.write_text(json.dumps(self.data[:-1]),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'Plan changed'):
            b.build(self.config,plan,self.root/'third')
        self.cfg['review_file']=str(self.root/'reviews.json')
        b.save(Path(self.cfg['review_file']),dict(bindings={'archive':'stale'}))
        with self.assertRaisesRegex(ValueError,'different screened archive'):
            self.run_build('interrupted')
        self.assertFalse((self.root/'releaseinterrupted').exists())
        self.assertEqual(b.release_checks(self.root/'one','alpha'),first)
        for where in (b.HERE,b.HERE/'private',Path('relative')):
            with self.assertRaises(ValueError):
                b.private(where)

    def test_temporal_evidence_and_absence(self):
        out=self.root/'demo'
        b.demo(out)
        with closing(b.open_release(out,'demo')) as db:
            for tool,t in TOOLS.items():
                if 'as_of' not in t.fields:
                    continue
                args=json.loads(json.dumps(t.example).replace('<chat_id from search>','harbor').replace('<node from search>','h3'))
                args['as_of']='2025-01-01'
                output=b.serialize(call(db,tool,**args))
                self.assertNotIn('amber',output,tool)
                self.assertNotIn('real print failed',output,tool)
                self.assertNotIn('2025-01-05',output,tool)
            early=call(db,'get_task_context',task='What was decided on Harbor covers?',as_of='2025-01-01')
            self.assertIn('blue covers',b.serialize(early))
            self.assertNotIn('amber',b.serialize(early))
            now=call(db,'get_task_context',task='What should I do now?',recent_context='Harbor printing')
            self.assertIn('real print failed',b.serialize(now))
            self.assertIn('signed proof',b.serialize(now))
            self.assertFalse(call(db,'search_history',query='albatross',match='phrase'))
            proof=call(db,'verify_sources',references=[dict(chat_id='harbor',node='h3',quote='Use amber covers instead.')])
            self.assertIn('Use amber covers instead.',b.serialize(proof))

    def test_sparse_topic_named_and_ambiguous(self):
        self.data=json.loads(json.dumps(self.data).replace('Harbor','Clifftop').replace('Orchard','Grove'))
        with closing(b.open_release(self.run_build(),'alpha')) as db:
            def nodes(**kw):
                return {(r['chat_id'],r['node']) for r in
                        call(db,'get_task_context',task='What now?',**kw)['sources']}
            self.assertEqual(nodes(),set())
            self.assertIn(('harbor','h3'),nodes(project='Clifftop'))
            self.assertEqual(nodes(recent_context='Clifftop',as_of='2025-01-01'),{('harbor','h1')})
            self.assertEqual({pair[0] for pair in nodes(recent_context='Grove and Clifftop')},{'harbor','orchard'})
            self.assertEqual(nodes(recent_context='NoSuchArea'),set())
            self.assertEqual(nodes(project='Clifftop',source='claude'),set())

    def test_conflicting_privacy_across_files(self):
        later=self.root/'later.json'
        b.save(later,[dict(self.data[0],is_do_not_remember=True)])
        self.cfg['sources'].append(dict(platform='chatgpt',path=str(later)))
        with closing(b.open_release(self.run_build(),'alpha')) as db:
            self.assertIsNone(call(db,'get_source_message',chat_id='harbor',node='h3'))
            self.assertFalse(call(db,'search_history',query='amber'))

    def test_review_queue_and_approved_import(self):
        from review_queue import prepare
        base=self.run_build()
        with closing(b.open_release(base,'alpha')) as db:
            queue=prepare(db,base)
            self.assertTrue(queue['groups'])
            self.assertNotIn('TangerineExcluded',b.serialize(queue))
        fields=('harbor','h3','Check the print proof first.','Wait for a signed proof.')
        ident=enrichment.digest(enrichment.dump(fields))
        path=self.root/'candidate.jsonl'
        obj=dict(id=ident,kind='candidate',signature=queue['bindings']['archive'],
                 chat_id=fields[0],node=fields[1],candidate=fields[2],quote=fields[3])
        path.write_text(b.serialize(obj)+'\n',encoding='utf8')
        self.cfg.update(candidate_file=str(path),reviewed_candidates={ident:'decision'})
        with closing(b.open_release(self.run_build('approved'),'alpha')) as db:
            row=db.execute('SELECT statement,status FROM ledger WHERE id=?',(ident,)).fetchone()
            self.assertEqual(tuple(row),(fields[2],'candidate'))
        path.write_text(b.serialize(dict(obj,candidate='Altered'))+'\n',encoding='utf8')
        with self.assertRaises(ValueError):
            self.run_build('forged')

    def test_longitudinal_and_incomplete_evidence(self):
        self.data=b.read_json(EXAMPLES/'longitudinal-history.json')
        first=self.run_build()
        spec=b.read_json(EXAMPLES/'longitudinal-review.json')
        with closing(b.open_release(first,'alpha')) as db:
            spec['bindings']=dict(profile_build.snapshot(db),archive=b.read_json(first/'release.json')['signature'])
        self.cfg['review_file']=str(self.root/'review.json')
        b.save(Path(self.cfg['review_file']),spec)
        with closing(b.open_release(self.run_build('longitudinal'),'alpha')) as db:
            full=call(db,'get_development_profile',topic='print')
            self.assertEqual(full['areas'][0]['status'],'reviewed')
            partial=call(db,'get_development_profile',topic='print',as_of='2024-02-10')
            self.assertEqual(partial['areas'][0]['status'],'observations_only')
            self.assertNotIn('interpretation',partial['areas'][0])
            evolved=call(db,'get_development_profile',view='evolving',topic='proofs',as_of='2025-01-01')
            self.assertIn('larger print commitments',b.serialize(evolved))
            expired=call(db,'get_development_profile',view='evolving',topic='proofs',as_of='2031-01-01')
            self.assertNotIn('larger print commitments',b.serialize(expired))
        self.cfg['exclude']=['birch']
        with self.assertRaises(ValueError):
            self.run_build('incomplete')

    def test_append_only_proposal(self):
        import decision_journal,advice_history
        first=self.run_build()
        with closing(b.open_release(first,'alpha')) as db:
            spec=b.read_json(EXAMPLES/'reviews.json')
            spec['bindings']=dict(profile_build.snapshot(db),archive=b.read_json(first/'release.json')['signature'])
        self.cfg['review_file']=str(self.root/'review.json')
        b.save(Path(self.cfg['review_file']),spec)
        reviewed=self.run_build('reviewed')
        with closing(b.open_release(reviewed,'alpha')) as db:
            req=dict(kind='proposal',case='harbor_print',key='proof_case',**{k:'Sample '+k for k in decision_journal.PROMPT})
            data=decision_journal.append(db,advice_history.read(db),decision_journal.blank(),req)
        self.cfg['journal_file']=str(self.root/'journal.json')
        b.save(Path(self.cfg['journal_file']),dict(owner='alpha',journal=data))
        with closing(b.open_release(self.run_build('next'),'alpha')) as db:
            self.assertIn('proof_case',b.serialize(call(db,'trace_advice',view='predictions')))
        self.assertEqual(b.read_json(reviewed/decision_journal.FILE),decision_journal.blank())

    def test_multi_source_masking_and_restrictions(self):
        other=self.root/'c.json'
        turns=[dict(uuid='h1',sender='human',created_at='2025-01-04T00:00:00Z',
                    text='For Harbor I prefer cobalt paper. password=doNotReturnValue')]
        b.save(other,[dict(uuid='harbor',name='Harbor',chat_messages=turns)])
        self.cfg['sources'].append(dict(platform='claude',path=str(other)))
        self.data[0]['mapping']['h3']['message']['content']['parts'][0]+=' '+('z'*2280)+' api_key=superSensitiveSecret'
        out=self.run_build()
        for path in out.iterdir():
            for token in (b'doNotReturnValue',b'superSensitiveSecret'):
                self.assertNotIn(token,path.read_bytes())
        with closing(b.open_release(out,'alpha')) as db:
            for origin,yes,no in [('claude','cobalt','amber'),('chatgpt','amber','cobalt')]:
                res=b.serialize(call(db,'get_task_context',task='What is the decision on Harbor?',source=origin))
                self.assertIn(yes,res)
                self.assertNotIn(no,res)
            self.assertNotIn('cobalt',b.serialize(call(db,'get_evidence_links',topic='Harbor',source_scope='chatgpt')))

    def test_supplements_and_vector_scope(self):
        first=self.run_build()
        sig=b.read_json(first/'release.json')['signature']
        with closing(b.open_release(first,'alpha')) as db:
            batch=list(enrichment.sources(db,sig,'embeddings'))
            binding=profile_build.snapshot(db)
        vectorfile=self.root/'vectors.jsonl'
        rows=[dict(kind='embedding',id=enrichment.source_id(r),signature=sig,passage_id=r['passage_id'],vector=[3,4]) for r in batch]
        vectorfile.write_text(''.join(b.serialize(r)+'\n' for r in rows),encoding='utf8')
        self.cfg['vectors_file']=str(vectorfile)
        reviews=b.read_json(EXAMPLES/'reviews.json')
        reviews['bindings']=dict(binding,archive=sig)
        for name,data in [('review_file',reviews),
                ('cards_file',dict(signature=sig,cards=[dict(scope='print',statement='Check a physical proof.',reviewed=True,
                    evidence=[dict(chat_id='harbor',node='h3'),dict(chat_id='orchard',node='o1')])])),
                ('support_file',dict(signature=sig,records=[dict(kind='artifact',parent='harbor',reviewed=True,
                    created=1736035200,text='Synthetic presslog walkthrough for Harbor.')]))]:
            path=self.root/(name+'.json')
            b.save(path,data)
            self.cfg[name]=str(path)
        out=self.run_build('2')
        with closing(b.open_release(out,'alpha')) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM vectors').fetchone()[0],3)
            self.assertTrue(call(db,'get_working_profile')['cards'])
            self.assertTrue(call(db,'search_supporting_records',query='presslog')['evidence'])
            self.assertIn('harbor_print',b.serialize(call(db,'trace_advice',topic='Harbor')))
        rows[0]['signature']='wrong'
        vectorfile.write_text(''.join(b.serialize(r)+'\n' for r in rows),encoding='utf8')
        with self.assertRaises(ValueError):
            self.run_build('bad-vectors')
