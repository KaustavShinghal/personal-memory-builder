"""Synthetic regressions for release boundaries. Never read a user profile."""
from contextlib import closing
from pathlib import Path
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import builder as b
import guided
from intake import plan_for


class Boundaries(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.path = self.root / 'copy'

    def test_snapshot_rejects_nested_reports_and_releases(self):
        self.path.mkdir()
        b.save(self.path/'release.json', {})
        target = self.path/'subfolder'/'report.json'
        with self.assertRaisesRegex(ValueError, 'outside snapshots'):
            b.save(target, {})
        with self.assertRaisesRegex(ValueError, 'outside snapshots'):
            b.publish(self.path/'subfolder', 'demo', lambda stage: None)
        self.assertFalse(target.parent.exists())

    def test_storage_and_package(self):
        for marker in ('.git', 'archive/.git'):
            (self.root / marker).parent.mkdir(exist_ok=True)
            (self.root / marker).touch()
            with self.assertRaisesRegex(ValueError, 'version-controlled'):
                b.private(self.root / 'archive' / 'secret')
            (self.root / marker).unlink()
        for alias in ('OneDrive - Example','Dropbox','Google Drive','iCloud Drive'):
            with self.assertRaisesRegex(ValueError, 'synced'):
                b.private(self.root / alias / 'owner')
        with self.assertRaises(ValueError):
            b.private(self.root/'archive'/'..'/'new')
        with patch.object(b,'HERE',self.root):
            self.assertFalse(b.check_package())
            code = self.root/'builder.py'
            code.write_text('x=1')
            manifest = self.root/'SHA256SUMS.txt'
            manifest.write_text(b.file_digest(code)+'  builder.py\n')
            self.assertTrue(b.check_package())
            (self.root/'new.py').touch()
            with self.assertRaises(ValueError):
                b.check_package()
            manifest.write_text(b.file_digest(code)+'  ../builder.py\n')
            with self.assertRaises(ValueError):
                b.check_package()

    def test_opt_out_before_routing(self):
        b.demo(self.path)
        with closing(b.open_release(self.path,'demo')) as db:
            for phrase in ('Do not use my chat history.', 'Do not consult any personal history.',
                           'Don’t access past chats.', 'Without reading my previous conversations,'):
                for tool, key in [('get_task_context','task'), ('review_decision','proposal')]:
                    obj = b.mcp.call_tool(db, tool, {key:phrase+' Should I print Harbor?', 'recent_context':'Harbor'})
                    self.assertFalse(obj.get('sources'))
                    self.assertNotIn('amber',json.dumps(obj))

    def test_distinct_punctuation_and_named_alternatives(self):
        rows=[]
        for i,(project,subject) in enumerate((('C++','indoor shade'), ('C#','outdoor parasol'), ('C','entry canopy'))):
            row=b.read_json(b.HERE/'examples'/'conversations.json')[0]
            row.update(id='choice'+str(i),title=project)
            for node,body in zip(('h1','h2','h3'),(
                'I approved the Plum upgrade for the '+subject+'.',
                'I tested the '+subject+'.',
                'Correction for the Plum upgrade. Wait for the '+subject+' sample.')):
                row['mapping'][node]['message']['content']['parts']=[body]
            rows.append(row)
        raw=self.root/'conversations.json'
        cfg=self.root/'input.json'
        plan=self.root/'plan.json'
        b.save(raw,rows)
        b.save(cfg,dict(owner='test_owner',format='builder-config-v1',shared=False,
                        sources=[dict(platform='chatgpt',path=str(raw))]))
        b.save(plan,plan_for(cfg)[1])
        b.build(cfg,plan,self.path)
        with closing(b.open_release(self.path,'test_owner')) as db:
            for name in ['C++','C#','C']:
                for selector in (name,b.digest(name)[:24]):
                    hits=b.mcp.call_tool(db,'get_evidence_links',dict(topic='Plum upgrade',project=selector))
                    self.assertEqual({e['project'] for e in hits['links']},{name})
            ambiguous=b.mcp.call_tool(db,'get_task_context',dict(task='What should I do with the Plum upgrade now?'))
            self.assertEqual(ambiguous['focus']['status'],'missing_scope')
            self.assertEqual(len(ambiguous['focus']['options']),3)

    def test_masked_title_is_individual_only(self):
        row=dict(chat_id='t',title='Bearer [REDACTED]',platform='chatgpt',dated=1,changed=False,
                 sha256='123',disposition='shared_hold',turns=dict(selected=1,masked=0,undated=0,empty=0))
        self.assertEqual(guided.skip_batch(row,dict(seen={'t':'123'},exclude=[],allow={}),{'t':[1]}),'masked title')

    def test_private_feedback_is_separate(self):
        args=['builder.py','feedback','--tool','get_task_context','--rating','partial','--out']
        b.demo(self.path)
        with patch('sys.argv',args+[str(self.path/'feedback.json')]),self.assertRaises(ValueError):
            b.main()
        file=self.root/'rating.json'
        with patch('sys.argv',args+[str(file)]),patch('sys.stdout',new_callable=io.StringIO):
            b.main()
        self.assertEqual(set(b.read_json(file)),{'tool','rating','version','format','issue','day'})

    def test_hardlinked_snapshot_fails(self):
        b.demo(self.path)
        try:
            os.link(self.path/b.DB,self.root/'linked.db')
        except OSError:
            self.skipTest('Hard links unavailable')
        with self.assertRaises(ValueError):
            b.open_release(self.path,'demo')

    def test_input_edit_during_assembly(self):
        import assemble
        raw=self.root/'conversations.json'
        cfg=self.root/'input.json'
        plan=self.root/'plan.json'
        b.save(raw,b.read_json(b.HERE/'examples'/'conversations.json'))
        b.save(cfg,dict(owner='test_owner',format='builder-config-v1',shared=False,exclude=['held'],
                        sources=[dict(platform='chatgpt',path=str(raw))]))
        b.save(plan,plan_for(cfg)[1])
        real=assemble.assemble
        def changing(*args,**kwargs):
            result=real(*args,**kwargs)
            raw.write_text('[]')
            return result
        with patch.object(assemble,'assemble',changing),self.assertRaisesRegex(ValueError,'Plan changed'):
            b.build(cfg,plan,self.path)
        self.assertFalse(self.path.exists())
