from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import zipfile
import adapters


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def put(self, name, obj):
        path = self.root / name
        path.write_text(json.dumps(obj), encoding='utf-8')
        return path

    def test_chatgpt_active_branch_and_scope(self):
        def message(role, text):
            return {'author': {'role': role}, 'content': {'content_type': 'text', 'parts': [text]}, 'create_time': 123}
        data = [{'id': 'abc', 'title': 'Example', 'current_node': 'c', 'mapping': {
            'a': {'parent': None, 'message': message('user', 'hi')},
            'b': {'parent': 'a', 'message': message('assistant', 'old')},
            'c': {'parent': 'a', 'message': message('assistant', 'new')}}},
            {'id': 'private', 'is_do_not_remember': True, 'mapping': {}, 'current_node': 'x'}]
        rows, stats = adapters.parse(self.put('conversations.json', data), 'chatgpt')
        self.assertEqual([m['text'] for m in rows[0]['messages']], ['hi', 'new'])
        self.assertEqual(stats['nonactive_records'], 1)
        self.assertEqual(stats['restricted_conversations'], 1)

    def test_cycle_and_invalid_schema(self):
        rows, stats = adapters.parse(self.put('x.json', [{'id': 'x', 'current_node': 'a', 'mapping': {'a': {'parent': 'a'}}}, {'id': 'bad'}]), 'chatgpt')
        self.assertEqual(rows, [])
        self.assertEqual(stats['unsupported_records'], 2)

    def test_zip_shards(self):
        p = self.root / 'export.zip'
        with zipfile.ZipFile(p, 'w') as z:
            for name in ('conversations.json', 'folder/conversations-001.json'):
                z.writestr(name, json.dumps([{'id': name, 'current_node': 'a', 'mapping': {'a': {'parent': None}}}]))
            z.writestr('other.json', 'private')
        rows, stats = adapters.parse(p, 'chatgpt')
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(adapters.SAFE.fullmatch(row['id']) for row in rows))

    def test_claude_branch_and_dates(self):
        p = self.put('conversations.json', [{'uuid': 'c', 'name': 'Example', 'chat_messages': [
            {'uuid': 'a', 'sender': 'human', 'text': 'question', 'created_at': '2024-01-01T00:00:00Z'},
            {'uuid': 'b', 'parent_message_uuid': 'a', 'sender': 'assistant', 'text': 'old', 'created_at': '2024-01-02T00:00:00Z'},
            {'uuid': 'c', 'parent_message_uuid': 'a', 'sender': 'assistant', 'text': 'new', 'created_at': '2024-01-03T00:00:00Z'}]}])
        rows, stats = adapters.parse(p, 'claude')
        self.assertEqual([m['text'] for m in rows[0]['messages']], ['question', 'new'])
        self.assertEqual(stats['nonactive_records'], 1)
        self.assertEqual(rows[0]['messages'][0]['created'], 1704067200.0)

    def test_codex_filters_and_deduplicates(self):
        records = [
            {'type': 'session_meta', 'payload': {'id': 'session'}},
            {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'hello'}},
            {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'thinking', 'phase': 'commentary'}},
            {'type': 'event_msg', 'payload': {'type': 'agent_message', 'message': 'answer', 'phase': 'final_answer'}},
            {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'hello'}]}}]
        path = self.root / 'rollout.jsonl'
        path.write_text('\n'.join(json.dumps(x) for x in records), encoding='utf-8')
        rows, stats = adapters.parse(path, 'codex')
        self.assertEqual([m['text'] for m in rows[0]['messages']], ['hello', 'answer'])
        self.assertEqual(stats['missing_dates'], 3)
        self.assertEqual(stats['nonactive_records'], 1)
        records[0]['payload']['source'] = {'subagent': {}}
        path.write_text('\n'.join(json.dumps(x) for x in records), encoding='utf-8')
        self.assertEqual(adapters.parse(path, 'codex')[0], [])

    def test_fork_replay_and_injection(self):
        path = self.root / 'rollout.jsonl'
        records = [{'type': 'session_meta', 'payload': {'id': 'fork', 'forked_from_id': 'parent'}},
                   {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'inherited'}]}},
                   {'type': 'event_msg', 'payload': {'type': 'user_message', 'message': '<environment_context> hidden'}}]
        path.write_text('\n'.join(json.dumps(x) for x in records), encoding='utf-8')
        rows, stats = adapters.parse(path, 'codex')
        self.assertEqual(rows[0]['messages'], [])
        self.assertGreater(stats['dropped_records'], 0)

    def test_incremental_array_and_malformed_document(self):
        from unittest.mock import patch
        record = {'id': 'x', 'current_node': 'a', 'mapping': {'a': {'parent': None}}}
        path = self.put('data.json', [record, {**record, 'id': 'y'}])
        with patch.object(adapters, 'CHUNK_SIZE', 7):
            self.assertEqual(len(adapters.parse(path, 'chatgpt')[0]), 2)
            path.write_text('[{"id":"x"},]', encoding='utf-8')
            with self.assertRaises(ValueError):
                adapters.parse(path, 'chatgpt')

    def test_zip_ignores_large_attachments_and_duplicate_ids(self):
        from unittest.mock import patch
        path = self.root / 'example.zip'
        record = {'id': 'x', 'current_node': 'a', 'mapping': {'a': {'parent': None}}}
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('conversations.json', json.dumps([record]))
            z.writestr('image.bin', 'X' * 20000)
        with patch.object(adapters, 'MAX_SELECTED', 1000):
            self.assertEqual(len(adapters.parse(path, 'chatgpt')[0]), 1)
        with zipfile.ZipFile(path, 'a') as z:
            z.writestr('conversations-001.json', json.dumps([record]))
        rows, stats = adapters.parse(path, 'chatgpt')
        self.assertEqual(rows, [])
        self.assertEqual(stats['duplicate_conversations'], 1)

    def test_hidden_recipient_and_restricted_duplicate(self):
        def msg(text, **kwargs):
            return {'author': {'role': 'assistant'}, 'content': {'content_type': 'text', 'parts': [text]}, **kwargs}
        record = {'id': 'x', 'current_node': 'c', 'mapping': {
            'a': {'parent': None, 'message': msg('visible')},
            'b': {'parent': 'a', 'message': msg('hidden', metadata={'is_visually_hidden_from_conversation': True})},
            'c': {'parent': 'b', 'message': msg('tool', recipient='python')}}}
        rows, stats = adapters.parse(self.put('data.json', [record]), 'chatgpt')
        self.assertEqual([m['text'] for m in rows[0]['messages']], ['visible'])
        self.assertEqual(stats['dropped_records'], 2)
        rows, stats = adapters.parse(self.put('data.json', [record, {'id': 'x', 'metadata': {'memory_scope': 'project_only'}}]), 'chatgpt')
        self.assertEqual(rows, [])
        self.assertEqual(stats['restricted_conversations'], 1)

    def test_codex_segments_merge_and_reject_overlap(self):
        def segment(at, text, fork=None):
            return '\n'.join(json.dumps(x) for x in [
                {'type': 'session_meta', 'payload': {'id': 'session', 'forked_from_id': fork}},
                {'type': 'event_msg', 'timestamp': at, 'payload': {'type': 'user_message', 'message': text}}])
        path = self.root / 'segments.zip'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('later.jsonl', segment('2024-02-01T00:00:00Z', 'later'))
            z.writestr('earlier.jsonl', segment('2024-01-01T00:00:00Z', 'earlier'))
        rows, stats = adapters.parse(path, 'codex')
        self.assertEqual([m['text'] for m in rows[0]['messages']], ['earlier', 'later'])
        with zipfile.ZipFile(path, 'a') as z:
            z.writestr('conflict.jsonl', segment('2024-02-01T00:00:00Z', 'conflict'))
        self.assertEqual(adapters.parse(path, 'codex')[0], [])

    def test_codex_continuation_without_metadata_is_unsupported(self):
        path = self.root / 'no-header.jsonl'
        path.write_text(json.dumps({'type': 'event_msg', 'payload': {'type': 'user_message', 'message': 'text'}}), encoding='utf-8')
        rows, stats = adapters.parse(path, 'codex')
        self.assertEqual(rows, [])
        self.assertGreater(stats['unsupported_records'], 0)

    def test_message_privacy_flags_cover_alternates_and_duplicates(self):
        visible = {'id': 'sample', 'current_node': 'a', 'mapping': {
            'a': {'parent': None, 'message': {'author': {'role': 'user'},
                  'content': {'content_type': 'text', 'parts': ['test']}, 'create_time': 123}}}}
        restricted = json.loads(json.dumps(visible))
        restricted['mapping']['b'] = {'parent': 'a', 'message': {'metadata': {'memory_scope': 'project_only'}}}
        blocked, reasons = set(), {}
        rows, stats = adapters.parse(self.put('data.json', [visible, restricted]), 'chatgpt',
                                     withheld=blocked, dispositions=reasons)
        self.assertEqual(rows, [])
        self.assertEqual(blocked, {'sample'})
        self.assertEqual(reasons, {'sample': 'restricted'})
        self.assertEqual(stats['selected_conversations'], 2)
        self.assertEqual(stats['omitted_source_records'], 2)

    def test_restrictions_and_conflicting_conversation_aliases(self):
        gpt={'id':'original','current_node':'a','mapping':{'a':{'parent':None}}}
        claude={'uuid':'original','chat_messages':[{'uuid':'message','sender':'human','text':'question'}]}
        for platform,visible,primary,alternate in [
            ('chatgpt',gpt,'id','conversation_id'),('claude',claude,'uuid','id')
        ]:
            for restricted in (True,False):
                duplicate=dict(visible,**{primary:'alias',alternate:'original','do_not_remember':restricted})
                reasons={}
                rows,stats=adapters.parse(self.put('data.json',[visible,duplicate]),platform,dispositions=reasons)
                self.assertEqual(rows,[])
                reason='restricted' if restricted else 'ambiguous'
                self.assertEqual(reasons,{'original':reason,'alias':reason})
                self.assertEqual(stats['omitted_source_records'],2)
            consistent=dict(visible,**{alternate:'original'})
            rows,_=adapters.parse(self.put('data.json',[consistent]),platform)
            self.assertEqual([row['id'] for row in rows],['original'])

    def test_hidden_chatgpt_content_and_codex_envelopes(self):
        message={'author':{'role':'user'},'content':{'content_type':'text','parts':['private'],
                 'metadata':{'is_visually_hidden_from_conversation':True}}}
        row={'id':'demo','current_node':'a','mapping':{'a':{'parent':None,'message':message}}}
        rows,stats=adapters.parse(self.put('data.json',[row]),'chatgpt')
        self.assertEqual(rows[0]['messages'],[])
        self.assertEqual(stats['dropped_records'],1)
        meta={'type':'session_meta','payload':{'id':'demo'}}
        visible={'type':'event_msg','payload':{'type':'user_message','message':'private'}}
        envelope=dict(visible,metadata={'is_visually_hidden_from_conversation':True})
        hidden_block={'type':'event_msg','payload':{'type':'item_completed','item':{'type':'UserMessage',
                      'id':'question','content':[{'type':'text','text':'private','is_hidden':True}]}}}
        replay={'type':'response_item','is_hidden':True,'payload':{'type':'message','role':'user',
                'content':[{'type':'input_text','text':'private'}]}}
        for hidden in (envelope,hidden_block,replay):
            path=self.root/'rollout.jsonl'
            path.write_text('\n'.join(map(json.dumps,[meta,visible,hidden])),encoding='utf-8')
            blocked=set()
            self.assertEqual(adapters.parse(path,'codex',withheld=blocked)[0],[])
            self.assertEqual(blocked,{'demo'})

    def test_delegated_source_strings_and_duplicate_session(self):
        visible={'type':'session_meta','payload':{'id':'demo','source':'cli'}}
        event={'type':'event_msg','payload':{'type':'user_message','message':'question'}}
        for field,source in [('source','subagent'),('thread_source','SubAgent'),
                             ('source','sub-agent'),('thread_source',{'subagent':{}})]:
            delegated={'type':'session_meta','payload':dict(visible['payload'],**{field:source})}
            path=self.root/'segments.zip'
            with zipfile.ZipFile(path,'w') as archive:
                archive.writestr('visible.jsonl','\n'.join(map(json.dumps,[visible,event])))
                archive.writestr('delegated.jsonl','\n'.join(map(json.dumps,[delegated,event])))
            blocked=set()
            self.assertEqual(adapters.parse(path,'codex',withheld=blocked)[0],[])
            self.assertEqual(blocked,{'demo'})

    def test_unsafe_zip_entries_and_empty_selection(self):
        from unittest.mock import patch
        import stat
        for name in ('../conversations.json', '/conversations.json', 'C:/conversations.json',
                     'directory/../../conversations.json', 'directory\\..\\conversations.json'):
            path = self.root / 'unsafe.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr(name, '[]')
            with self.subTest(name=name), self.assertRaises(ValueError):
                adapters.parse(path, 'chatgpt')
        info = zipfile.ZipInfo('conversations.json')
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr(info, '[]')
        with self.assertRaises(ValueError):
            adapters.parse(path, 'chatgpt')
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('folder/conversations.json', '[]')
            archive.writestr('FOLDER/Conversations.json', '[]')
        with self.assertRaises(ValueError):
            adapters.parse(path, 'chatgpt')
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('attachment.txt', 'example')
        with self.assertRaisesRegex(ValueError, 'No supported'):
            adapters.parse(path, 'chatgpt')
        with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('conversations.json', ' ' * 100000 + '[]')
        with patch.object(adapters, 'MAX_RATIO', 10), self.assertRaisesRegex(ValueError, 'ratio'):
            adapters.parse(path, 'chatgpt')

    def test_strict_json_and_limits(self):
        from unittest.mock import patch
        path = self.root / 'bad.json'
        for raw in (b'[{"id":"one","id":"two"}]', b'[{"title":"\xff"}]',
                    b'[{"title":"\\ud800"}]', '[{}]'.encode('utf-16'),
                    b'[{"x":NaN}]', b'[{"x":1e999}]', b'[{},]', b'[{}] {}'):
            path.write_bytes(raw)
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                adapters.parse(path, 'chatgpt')
        path.write_bytes(('[{"x":' + '[' * 20 + '0' + ']' * 20 + '}]').encode())
        with patch.object(adapters, 'MAX_DEPTH', 10), self.assertRaisesRegex(ValueError, 'nesting'):
            adapters.parse(path, 'chatgpt')
        self.put('bad.json', [{'id':'x','current_node':'a','mapping':{'a':{'parent':None}}}])
        with patch.object(adapters, 'MAX_NORMALIZED_BYTES', 1), self.assertRaisesRegex(ValueError, 'memory'):
            adapters.parse(path,'chatgpt')

    def test_unicode_code_and_dst_cutoff(self):
        message = {'author': {'role': 'user'}, 'content': {'content_type': 'text',
                   'parts': ['# AGENTS.md instructions\nअक्सरコード\n\\"\n    print("Hello")']}}
        data = [{'id':'港', 'title':'港', 'current_node':'b', 'mapping':{
            'a':{'parent':None, 'message':dict(message,create_time='2024-11-03T01:30:00-04:00')},
            'b':{'parent':'a', 'message':dict(message,create_time='2024-11-03T01:30:00-05:00')}}}]
        path = self.root/'data.json'
        path.write_text(json.dumps(data,ensure_ascii=False), encoding='utf-8-sig')
        rows,stats = adapters.parse(path,'chatgpt')
        self.assertEqual(rows[0]['title'],'港')
        self.assertTrue(rows[0]['id'].startswith('sha256-'))
        self.assertIn('अक्सरコード',rows[0]['messages'][0]['text'])
        self.assertIn('    print("Hello")', rows[0]['messages'][0]['text'])
        self.assertEqual(rows[0]['messages'][1]['created']-rows[0]['messages'][0]['created'],3600)
        self.assertEqual(stats['retained_messages'],2)

    def test_claude_ambiguous_leaves_and_missing_identifiers(self):
        messages = [
            {'uuid':'a','sender':'human','text':'question','created_at':'2024-01-01T00:00:00Z'},
            {'uuid':'b','parent_message_uuid':'a','sender':'assistant','text':'old','created_at':'2024-01-02T00:00:00Z'},
            {'uuid':'c','parent_message_uuid':'a','sender':'assistant','text':'new','created_at':'2024-01-02T00:00:00Z'}]
        data = [{'uuid':'c','chat_messages':messages}]
        self.assertEqual(adapters.parse(self.put('data.json',data),'claude')[0],[])
        data[0]['current_message_uuid']='c'
        self.assertEqual([m['node'] for m in adapters.parse(self.put('data.json',data),'claude')[0][0]['messages']], ['a','c'])
        messages[0].pop('uuid')
        self.assertEqual(adapters.parse(self.put('data.json',data),'claude')[0],[])

    def test_claude_active_selectors_must_agree_for_flat_and_linked_chats(self):
        for linked in (False, True):
            messages = [{'uuid':key,'sender':'human','text':key,'created_at':'2024-01-01T00:00:00Z'}
                        for key in ('a','b','c')]
            if linked:
                for item in messages[1:]:
                    item['parent_message_uuid']='a'
            record = {'uuid':'example','chat_messages':messages,'current_node':'c'}
            for selector in ('b', False, [], ''):
                with self.subTest(linked=linked, selector=selector):
                    record['current_message_uuid']=selector
                    withheld=set()
                    rows,stats=adapters.parse(self.put('data.json',[record]),'claude',withheld=withheld)
                    self.assertEqual(rows,[])
                    self.assertEqual(withheld,{'example'})
                    self.assertEqual(stats['estimated_current_branch'],0)
            for selector in ('c', None):
                record['current_message_uuid']=selector
                rows,_=adapters.parse(self.put('data.json',[record]),'claude')
                self.assertEqual([m['node'] for m in rows[0]['messages']],['a','c'] if linked else ['a','b','c'])

    def test_current_codex_item_records_and_legacy_phase(self):
        def item(identifier,kind,text,phase=None):
            return {'type':'event_msg','timestamp':'2024-01-01T00:00:00Z','payload':{'type':'item_completed',
                    'item':{'id':identifier,'type':kind,'content':[{'type':'Text','text':text}],'phase':phase}}}
        records=[{'type':'session_meta','payload':{'id':'current'}}, item('u','UserMessage','question'),
                 item('c','AgentMessage','commentary','commentary'),item('h','AgentMessage','ambiguous'),
                 item('a','AgentMessage','answer','final_answer'),item('a','AgentMessage','answer','final_answer')]
        path=self.root/'rollout.jsonl'
        path.write_text('\n'.join(map(json.dumps,records)),encoding='utf-8')
        rows, stats=adapters.parse(path,'codex')
        self.assertEqual([(m['node'],m['text']) for m in rows[0]['messages']],[('u','question'),('a','answer')])
        self.assertEqual(stats['nonactive_records'],1)
        records[-1]['payload']['item']['content'][0]['text']='conflicting answer'
        path.write_text('\n'.join(map(json.dumps,records)),encoding='utf-8')
        self.assertEqual(adapters.parse(path,'codex')[0],[])

    def test_codex_truncated_private_duplicate_and_rollback(self):
        meta={'type':'session_meta','payload':{'id':'sample'}}
        event={'type':'event_msg','payload':{'type':'user_message','message':'question'}}
        encoded='\n'.join(map(json.dumps,[meta,event]))
        options=[encoded+'\n{"type":',
                 encoded+'\n'+json.dumps({'type':'event_msg','payload':{'type':'thread_rolled_back'}}),
                 '\n'.join(map(json.dumps,[meta,dict(event,payload=dict(event['payload'],metadata={'do_not_remember':True}))]))]
        for bad in options:
            path=self.root/'segments.zip'
            with zipfile.ZipFile(path,'w') as archive:
                archive.writestr('visible.jsonl',encoded)
                archive.writestr('other.jsonl',bad)
            blocked=set()
            self.assertEqual(adapters.parse(path,'codex',withheld=blocked)[0],[])
            self.assertEqual(blocked,{'sample'})
        path=self.root/'rollout.jsonl'
        path.write_bytes(b'{"type":')
        with self.assertRaisesRegex(ValueError,'before session metadata'):
            adapters.parse(path,'codex')


if __name__ == '__main__':
    unittest.main()
