"""Synthetic cross-file identity, screening and review regressions."""
from pathlib import Path
import json
import tempfile
import unittest
import warnings

import builder as b
from intake import plan_for


def chat(key, text, *, flags=None):
    return {'id':key, 'title':'Invented '+key, 'current_node':'a',
            'mapping':{'a':{'parent':None, 'message':{'author':{'role':'user'},
            'create_time':1704067200,'content':{'content_type':'text','parts':[text]},
            'metadata':flags or {}}}}}


class IntakeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.config=self.root/'config.json'
        self.cfg=dict(format='builder-config-v1',owner='sample',shared=True,sources=[])

    def put(self,name,platform,data):
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        self.cfg['sources'].append(dict(platform=platform,path=str(path)))
        return path

    def plan(self,**kwargs):
        self.config.write_text(json.dumps(self.cfg),encoding='utf-8')
        return plan_for(self.config,**kwargs)

    def test_restricted_cross_file_conflict_no_preview_or_derived_text(self):
        marker='RestrictedPersimmon'
        self.put('first.json','chatgpt',[chat('sample',marker),chat('public','ordinary question')])
        self.put('second.json','chatgpt',[chat('sample','changed '+marker)])
        self.put('third.json','chatgpt',[chat('sample',marker,flags={'do_not_remember':True})])
        previews={}
        _,plan,_=self.plan(previews=previews)
        restricted=next(row for row in plan['inventory'] if row['chat_id']=='sample')
        self.assertEqual(restricted['disposition'],'restricted_or_ambiguous_duplicate')
        self.assertEqual(restricted['reason'],'restricted')
        self.assertIsNone(restricted['sha256'])
        self.assertNotIn('sample',previews)
        public=next(row for row in plan['inventory'] if row['chat_id']=='public')
        self.cfg['allow']={'public':public['sha256']}
        _,approved,rows=self.plan()
        self.assertEqual([row['id'] for row in rows],['public'])
        self.assertNotIn(marker,json.dumps(approved))
        plan_path=self.root/'plan.json'
        b.save(plan_path,approved)
        destination=self.root/'release'
        b.build(self.config,plan_path,destination)
        for path in destination.iterdir():
            if path.is_file():
                self.assertNotIn(marker.encode(),path.read_bytes())

    def test_namespaces_preview_mask_owner_binding_and_exclusion(self):
        secret='two word invented secret'
        self.put('chatgpt.json','chatgpt',[chat('same','password="'+secret+'"')])
        self.put('claude.json','claude',[{'uuid':'same','name':'Invented','chat_messages':[
            {'uuid':'a','sender':'human','text':'Authorization: Basic aW52ZW50ZWQ=','created_at':'2024-01-01T00:00:00Z'}]}])
        previews={}
        _,plan,_=self.plan(previews=previews)
        self.assertEqual(set(previews),{'same','claude:same'})
        self.assertNotIn(secret,json.dumps(previews))
        self.assertNotIn('aW52ZW50ZWQ=',json.dumps(previews))
        self.assertEqual(plan['counts']['inventory_conversations'],2)
        approvals={row['chat_id']:row['sha256'] for row in plan['inventory']}
        self.cfg['allow']=approvals
        self.cfg['owner']='someone-else'
        with self.assertRaisesRegex(ValueError,'stale'):
            self.plan(previews=previews)
        self.assertEqual(previews,{})
        self.cfg['owner']='sample'
        self.cfg['exclude']=['same']
        self.cfg['allow']['same']='stale'
        _,plan,rows=self.plan(previews=previews)
        self.assertEqual([row['id'] for row in rows],['claude:same'])
        self.assertNotIn('same',previews)
        self.assertEqual(plan['counts']['excluded'],1)

    def test_unmatched_exclusions_stop_automatic_inclusion_of_provider_ids(self):
        self.put('claude.json','claude',[{'uuid':'example','chat_messages':[
            {'uuid':'a','sender':'human','text':'question','created_at':'2024-01-01T00:00:00Z'}]}])
        path=self.root/'rollout.jsonl'
        path.write_text('\n'.join(map(json.dumps,[
            {'type':'session_meta','payload':{'id':'session'}},
            {'type':'event_msg','timestamp':'2024-01-01T00:00:00Z',
             'payload':{'type':'user_message','message':'question'}}])),encoding='utf-8')
        self.cfg['sources'].append(dict(platform='codex',path=str(path)))
        self.cfg['shared']=False
        for key in ('example','session'):
            self.cfg['exclude']=[key]
            previews={'stale':[]}
            with self.subTest(key=key), self.assertWarnsRegex(UserWarning,'exclusions'), \
                    self.assertRaisesRegex(ValueError,'inventory chat_id'):
                self.plan(previews=previews)
            self.assertEqual(previews,{})
        self.cfg['exclude']=['claude:example','codex:session','absent']
        with self.assertWarnsRegex(UserWarning,'exclusions') as caught:
            _,plan,rows=self.plan()
        self.assertNotIn('absent',str(caught.warning))
        self.assertEqual(plan['counts']['unmatched_exclusions'],1)
        self.assertEqual(plan['counts']['excluded'],2)
        self.assertEqual(rows,[])

    def test_missing_chatgpt_exclusion_does_not_block_separately_reviewed_claude(self):
        self.put('claude.json','claude',[{'uuid':'example','chat_messages':[
            {'uuid':'a','sender':'human','text':'question','created_at':'2024-01-01T00:00:00Z'}]}])
        self.cfg['exclude']=['example']
        with self.assertWarnsRegex(UserWarning,'exclusions'):
            _,plan,rows=self.plan()
        self.assertEqual(rows,[])
        self.cfg['allow']={'claude:example':plan['inventory'][0]['sha256']}
        with self.assertWarnsRegex(UserWarning,'exclusions'):
            _,plan,rows=self.plan()
        self.assertEqual([row['id'] for row in rows],['claude:example'])
        self.assertEqual(plan['counts']['unmatched_exclusions'],1)

    def test_synced_source_warns_and_destination_rejected(self):
        source=self.put('OneDrive/export.json','chatgpt',[chat('sample','ordinary question')])
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            _,plan,_=self.plan()
        self.assertTrue(any('cloud-synced' in str(item.message) for item in seen))
        self.assertEqual(plan['counts']['shared_hold'],1)
        with self.assertRaises(ValueError):
            b.private(source.parent/'private.json')

    def test_unsupported_platform_and_duplicate_selection(self):
        self.put('sample.json','gemini',[chat('sample','ordinary question')])
        with self.assertRaisesRegex(ValueError,'Unsupported import platform'):
            self.plan()
        self.cfg['sources'][0]['platform']='chatgpt'
        self.cfg['sources'].append(dict(self.cfg['sources'][0]))
        with self.assertRaisesRegex(ValueError,'more than once'):
            self.plan()

    def test_cross_file_restriction_covers_all_conversation_aliases(self):
        self.put('visible.json','chatgpt',[chat('original','private example')])
        restricted=chat('alternate','private example',flags={'do_not_remember':True})
        restricted['conversation_id']='original'
        self.put('restricted.json','chatgpt',[restricted])
        self.cfg['shared']=False
        previews={}
        _,plan,rows=self.plan(previews=previews)
        self.assertEqual(rows,[])
        self.assertEqual(previews,{})
        self.assertEqual({row['chat_id']:row['reason'] for row in plan['inventory']},
                         {'original':'restricted','alternate':'restricted'})

    def test_basic_auth_masks_credentials_and_preserves_ordinary_language(self):
        from screening import clean
        text='Compare the basic package with the basic information provided.'
        self.assertEqual(clean(text),text)
        self.put('visible.json','chatgpt',[chat('sample',text)])
        self.cfg['shared']=False
        _,plan,rows=self.plan()
        self.assertEqual(rows[0]['messages'][0]['text'],text)
        self.assertEqual(plan['counts']['masked_turns'],0)
        for value in ('Authorization: Basic aW52ZW50ZWQ=', 'Basic dTpw', 'Proxy-Authorization: Basic dTpw'):
            screened=clean(value)
            self.assertIn('[REDACTED]',screened)
            self.assertNotIn('aW52ZW50ZWQ=',screened)
            self.assertNotIn('dTpw',screened)

    def test_branch_copy_guard_is_title_and_first_turn_specific(self):
        self.cfg['shared']=False
        restricted=chat('restricted','matching original',flags={'do_not_remember':True})
        restricted['title']='Notebook'
        excluded=chat('excluded','second original')
        excluded['title']='Garden'
        def branch(key,text,title):
            row=chat(key,text)
            row['title']=title
            return row
        changed_time=branch('changed-time','matching original','Branch · Notebook')
        changed_time['mapping']['a']['message']['create_time']+=1
        self.put('originals.json','chatgpt',[restricted,excluded])
        self.put('copies.json','chatgpt',[
            branch('restricted-copy','matching original','Branch · Notebook'),
            branch('excluded-copy','second original','Branch · Garden'),
            branch('nested-copy','second original','Branch · Branch · Garden'),
            branch('unrelated-title','matching original','Other notebook'),
            branch('changed-text','changed original','Branch · Notebook'),
            changed_time])
        self.put('claude.json','claude',[{'uuid':'same','name':'Branch · Notebook','chat_messages':[
            {'uuid':'a','sender':'human','text':'matching original','created_at':'2024-01-01T00:00:00Z'}]}])
        self.cfg['exclude']=['excluded']
        previews={}
        _,plan,rows=self.plan(previews=previews)
        self.assertEqual({row['id'] for row in rows},{'unrelated-title','changed-text','changed-time','claude:same'})
        self.assertEqual(set(previews),{row['id'] for row in rows})
        self.assertEqual(plan['counts']['branch_copies_withheld'],3)
        self.assertEqual({row['chat_id'] for row in plan['inventory'] if row.get('reason')=='branch_of_withheld'},
                         {'restricted-copy','excluded-copy','nested-copy'})


if __name__=='__main__':
    unittest.main()
