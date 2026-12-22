"""Synthetic decision and scope tests. No owner export or live model needed."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import builder
import assemble
import local_semantic
import memory
import memory_mcp as mcp

START = 1735689600


def chat(label, turns, platform='chatgpt', project=None):
    ident = ('' if platform == 'chatgpt' else platform + ':') + label.lower()
    messages = [dict(node=f'n{i}', created=START + day*86400, role=role, text=text)
                for i, (day, role, text) in enumerate(turns)]
    return dict(id=ident, family=ident, title=label, project=project or label,
                platform=platform, messages=messages)


def samples():
    return [
        chat('Orchid', [
            (0, 'user', 'Orchid printing requires approval. Do not order yet. Keep the paper matte.'),
            (1, 'assistant', 'May I print ten Orchid labels on matte paper?'),
            (2, 'user', 'Yes, only after a proof.'),
            (2, 'assistant', 'I prepared the proof.'),
            (4, 'user', 'Actually, replace the Orchid order with five labels. Keep matte paper.'),
            (3, 'assistant', 'The revised proof is ready.'),
            (5, 'user', 'Orchid labels need a final check. ' + 'More details. '*30 +
             'Only if the manager signs may you print them.'),
            (6, 'user', 'Cancel the Orchid print order. Keep the proof.')]),
        chat('Saffron', [(0, 'user', 'Saffron only needs hand lettering on cotton labels.'),
                         (1, 'assistant', 'The saffron sample is complete.')], platform='claude'),
        chat('Orchid East', [(1, 'user', 'Orchid East labels use an unrelated amber stamp.')]),
        chat('Canal One', [(0, 'user', 'Canal labels must stay on the old shelves.')], project='Canal North'),
        chat('Canal Two', [(0, 'user', 'Canal labels must stay on the new shelves.')], project='Canal South')]


class Reader(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        assemble.assemble(dict(owner='reader'), dict(signature='synthetic'), samples(), self.directory)
        self.db = memory.connect(self.directory / 'archive.sqlite3', read_only=True)
        self.addCleanup(self.db.close)

    def call(self, tool, **args):
        return mcp.call_tool(self.db, tool, args)

    def test_catalog(self):
        self.assertEqual(len(mcp.dispatch(self.db, 'tools/list', {})['tools']), 23)
        with self.assertRaises(ValueError):
            mcp.dispatch(self.db, 'tools/list', dict(cursor='unexpected'))
        with self.assertRaises(ValueError):
            mcp.dispatch(self.db, 'initialize', dict(protocolVersion=[]))
        for version in (*mcp.VERSIONS, 'unrecognized'):
            result = mcp.dispatch(self.db, 'initialize', dict(protocolVersion=version))
            self.assertEqual(result['serverInfo']['version'], '1.0.0')
            self.assertEqual(result['protocolVersion'], version if version in mcp.VERSIONS else mcp.VERSIONS[0])

    def test_follow_change(self):
        result = self.call('read_conversation', chat_id='orchid', question='What changed about Orchid printing?',
                           center_node='n2', as_of='2025-01-05')
        turns = result['messages']
        self.assertEqual([r['node'] for r in turns], ['n0', 'n1', 'n2', 'n3', 'n4', 'n5'])
        self.assertIn('revision', turns[4]['cues'])
        self.assertIn('clock_conflict', turns[5]['cues'])
        self.assertIn('reply', turns[2]['cues'])
        self.assertNotIn('Cancel', json.dumps(result))
        self.assertEqual(turns[4]['timestamp'], '2025-01-05T00:00:00+00:00')
        self.assertEqual(turns[5]['role'], 'assistant')
        self.assertEqual(turns[4]['role'], 'user')
        self.assertEqual([r['position'] for r in turns], list(range(6)))

    def test_clipped_rule(self):
        result = self.call('read_conversation', chat_id='orchid', question='What about the proof?',
                           center_node='n6', center_offset=27, characters_per_message=200, limit=1)
        item = result['messages'][0]
        text = self.call('get_source_message', chat_id='orchid', node='n6')['text']
        self.assertEqual(item['offset'], 27)
        self.assertIn('manager signs', item['additional_spans'][-1]['text'])
        for span in [item, *item['additional_spans']]:
            self.assertEqual(text[span['offset']:span['end']], span['text'])
        self.assertEqual(result['omitted'], 7)
        check = self.call('verify_sources', references=[dict(chat_id='orchid', node='n6',
                                                              quote=item['additional_spans'][-1]['text'])])
        self.assertEqual(check['checks'][0]['status'], 'quote_verified')

    def test_missing_anchor_and_paging(self):
        with self.assertRaises(ValueError):
            self.call('read_conversation', chat_id='orchid', question='Which proof?')
        with self.assertRaises(ValueError):
            self.call('read_conversation', chat_id='orchid', question='Which proof?',
                      center_node='n1', center_offset=999)
        self.assertIsNone(self.call('read_conversation', chat_id='orchid', question='Which proof?',
                                    center_node='n2', as_of='2025-01-01'))
        page = self.call('read_conversation', chat_id='orchid', offset=1, limit=2)
        self.assertEqual(page['next_offset'], 3)
        self.assertEqual([r['node'] for r in page['messages']], ['n1', 'n2'])
        focused = self.call('read_conversation', chat_id='orchid', question='Which proof?', center_node='n2',
                            since='2025-01-03')
        self.assertIn('missing_predecessor', focused['messages'][0]['cues'])
        self.assertNotIn('ten Orchid', json.dumps(focused))

    def test_origin_project_date_role(self):
        for match in ('terms', 'phrase', 'hybrid'):
            rows = self.call('search_history', query='Orchid', project='Orchid', role='assistant',
                             origin='chatgpt', as_of='2025-01-02', match=match)
            self.assertEqual([(r['chat_id'], r['sources'][0]['node']) for r in rows], [('orchid','n1')])
            self.assertFalse(self.call('search_history', query='Orchid', project='Orchid',
                                       origin='claude', match=match))
        result = self.call('search_history', query='MAY   I PRINT', match='phrase', diagnostics=True)
        self.assertEqual(result['results'][0]['sources'][0]['node'], 'n1')
        with self.assertRaises(ValueError):
            self.call('search_history', query='labels', project='Canal')

        missing = self.call('search_history', query='labels', project='Canal', diagnostics=True)
        self.assertEqual(missing['diagnostics']['status'], 'project_not_resolved')
        self.assertIsNone(missing['diagnostics']['match_used'])

    def test_compare_and_fallback(self):
        result = self.call('search_history', query='Compare Orchid and Saffron', match='hybrid',
                           role='user', diagnostics=True, limit=2)
        self.assertEqual({r['chat_id'] for r in result['results']}, {'orchid','claude:saffron'})
        details = result['diagnostics']
        self.assertEqual(details['match_used'], 'terms')
        self.assertEqual(details['fallback_reason'], 'no_local_index')
        result = self.call('search_history', query='Orchid', match='hybrid', as_of='2025-01-01',
                           diagnostics=True)
        self.assertEqual(result['diagnostics']['fallback_reason'], 'historical_cutoff')
        self.assertEqual(len(result['results']), 1)
        for chat_id, status in [('orchid','no_matching_text'),('missing','empty_scope')]:
            output = self.call('search_history', query='marmalade', chat_id=chat_id,
                               match='hybrid', diagnostics=True)
            self.assertEqual(output['results'], [])
            self.assertEqual(output['diagnostics']['status'], status)

    def test_lanes(self):
        result = self.call('compare_projects', projects=['Orchid', 'Saffron', 'Canal'], topic='labels')
        self.assertEqual([r['status'] for r in result['projects']],
                         ['evidence_found','evidence_found','project_not_resolved'])
        self.assertEqual(len(result['projects'][2]['suggestions']), 2)
        self.assertEqual(result['projects'][1]['original_user_messages'][0]['chat_id'], 'claude:saffron')

    def test_project_scope_and_ambiguity(self):
        for extra in ({}, {'recent_context':'Canal'}, {'project':'Canal'},
                      {'project':'Missing'}, {'project':'Orchid', 'source':'claude'}):
            response = self.call('get_task_context', task='What now?', **extra)
            self.assertEqual(response['sources'], [])
            self.assertEqual(response['focus']['status'], 'missing_scope')
        for name in ('Orchid', self.call('list_projects', query='Orchid')['projects'][0]['project_id']):
            response = self.call('get_task_context', task='What are my latest rules for labels?', project=name)
            self.assertEqual({r['chat_id'] for r in response['sources']}, {'orchid'})
            self.assertIn('n7', {r['node'] for r in response['sources']})
        response = self.call('get_task_context', task='What now?', recent_context='Orchid East')
        self.assertEqual({r['chat_id'] for r in response['sources']}, {'orchid east'})

    def test_clarify_distinct_owner_descriptions(self):
        from contextlib import closing

        root = self.directory / 'clarify'
        root.mkdir()
        cases = [chat('thread-one', [(0, 'user', 'The Indigo restoration is for our archive of paper maps.'),
                                     (1, 'assistant', 'Indigo restoration is probably complete.')]),
                 chat('thread-two', [(2, 'user', 'The Indigo restoration is for the garden fountain.')],
                      platform='claude'),
                 chat('thread-three', [(0, 'user', 'How can I repair this table?'),
                                       (0, 'assistant', 'The Indigo restoration concerns furniture.')])]
        for i, item in enumerate(cases):
            item['title'] = item['project'] = f'Hidden title {i}'
        assemble.assemble(dict(owner='reader'), dict(signature='synthetic'), cases, root)
        with closing(memory.connect(root / 'archive.sqlite3', read_only=True)) as db:
            def ask(task='What should I do about the Indigo restoration now?', **args):
                return mcp.call_tool(db, 'get_task_context', dict(task=task, **args))

            for result in (ask(), ask('What now?', recent_context='Indigo restoration'),
                           ask(as_of='2025-01-03', max_chars=3200)):
                self.assertEqual(result['focus']['status'], 'missing_scope')
                self.assertEqual(result['focus']['projects'], [])
                self.assertEqual([v['basis'] for v in result['focus']['options']], ['unreviewed']*2)
                self.assertEqual({v['id'] for v in result['focus']['options']}, {r['id'] for r in result['sources']})
                self.assertEqual({r['role'] for r in result['sources']}, {'user'})
                self.assertEqual({r['chat_id'] for r in result['sources']}, {'thread-one','claude:thread-two'})
                self.assertNotIn('Hidden title', json.dumps(result))
                self.assertNotIn('complete', json.dumps(result))
                self.assertIn('paper maps', json.dumps(result))
                self.assertIn('garden fountain', json.dumps(result))
            for result in (ask('What now?'), ask('What about Indigo?'), ask('What now?', recent_context='Indigo'),
                           ask('What is my next project step?'), ask('No memory. What about the Indigo restoration?'),
                           ask(source='chatgpt'), ask(as_of='2025-01-02')):
                self.assertNotIn('options', result.get('focus', {}))
                self.assertFalse(result['sources'])

    def test_unreviewed_leads_stay_separate(self):
        import decision_index
        import focus_index
        import project_focus

        book = project_focus.read(self.db)
        row = focus_index.fetch(self.db, 'orchid', 'n0')
        event = decision_index.point(row, 0, len(row['text']), 'choice')
        book['projects'] = [dict(name='Orchid', aliases=[], key='orchid', reviewed='2025-01-01',
                                 expires='2099-01-01', question='What did we decide?',
                                 test='Check the proof.', reconsider='Read a newer correction.',
                                 events=[event])]
        with patch.object(project_focus, 'read', return_value=book):
            brief = self.call('get_task_context', task='What changed about printing?', project='Orchid')
            card = brief['focus']['projects'][0]
            self.assertEqual(card['basis'], 'reviewed')
            self.assertEqual(len(card['events']), 1)
            nodes = {r['id']: r['node'] for r in brief['sources']}
            self.assertEqual(nodes[card['events'][0]['id']], 'n0')
            self.assertIn('n7', {nodes[lead['id']] for lead in card['unreviewed_leads']})
            historical = self.call('get_task_context', task='What changed about printing?', project='Orchid',
                                   as_of='2025-01-01')
            self.assertNotIn('unreviewed_leads', historical['focus']['projects'][0])

    def test_comparison_balance(self):
        for task, extra in [('What now?', {'recent_context':'Orchid and Saffron'}),
                            ('Compare Orchid and Saffron', {})]:
            response = self.call('get_task_context', task=task, max_chars=3200, **extra)
            self.assertEqual({r['chat_id'] for r in response['sources'][:2]}, {'orchid', 'claude:saffron'})
            self.assertLessEqual(len(builder.serialize(response)), 3200)
        result = self.call('get_task_context', task='Compare Orchid and Unseen')
        self.assertTrue(result['focus']['partial'])
        self.assertIn('missing side', result['instructions'])

    def test_registered_chat_without_ledger_entry(self):
        from contextlib import closing

        root = self.directory / 'registered'
        root.mkdir()
        cases = [chat('early', [(0, 'user', 'I approved the Garden lamp order.')], project='Garden'),
                 chat('late', [(2, 'user', 'Correction for Garden lamp order. DO NOT ORDER until signed proof. '
                                           'See https://example.invalid/.')], project='Garden'),
                 chat('elsewhere', [(3, 'user', 'A different Garden lamp order uses white bulbs.')]),
                 chat('unindexed', [(1, 'user', 'Maple details at https://example.invalid/closed.')], project='Maple')]
        cases[0]['title'] = cases[1]['title'] = 'Garden'
        assemble.assemble(dict(owner='reader'), dict(signature='synthetic'), cases, root)
        with closing(memory.connect(root / 'archive.sqlite3', read_only=True)) as db:
            def call(name, **args):
                return mcp.call_tool(db, name, args)
            self.assertEqual(db.execute("SELECT count(*) FROM ledger WHERE chat_id='late'").fetchone()[0], 0)
            pid = call('list_projects', query='Garden')['projects'][0]['project_id']
            for match in ('phrase', 'terms', 'hybrid'):
                for label in ('Garden', pid):
                    rows = call('search_history', query='Garden', match=match, project=label)
                    self.assertEqual({r['chat_id'] for r in rows}, {'early', 'late'})
                    rows = call('search_history', query='Garden', match=match, project=label, since='2025-01-02')
                    self.assertEqual([r['chat_id'] for r in rows], ['late'])
                self.assertEqual([r['chat_id'] for r in call('search_history', query='Maple',
                                                              match=match, project='Maple')], ['unindexed'])
            historical = call('get_task_context', task='Can I order?', project='Garden', as_of='2025-01-01')
            self.assertEqual(historical['archive_through'], '2025-01-01')
            self.assertFalse(historical.get('focus', {}).get('partial'))
            brief = call('get_task_context', task='Can I order?', project='Garden')
            self.assertEqual(brief['archive_through'], '2025-01-03')
            self.assertTrue(brief['focus']['partial'])
            self.assertIn('search_history', brief['instructions'])
            self.assertNotIn('https://', json.dumps(brief))
            self.assertNotIn('elsewhere', json.dumps(brief))
            self.assertFalse(call('get_task_context', task='Can I order?', project='Garden', source='claude')['sources'])

    def test_optional_inventory_roundtrip(self):
        from contextlib import closing
        from intake import plan_for

        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional NumPy is unavailable.')

        def fake_encode(texts, runtime):
            return np.eye(1, 384, dtype=np.float32).repeat(len(texts), axis=0)

        root = self.directory.resolve()
        assets = root / 'assets'
        assets.mkdir()
        for name in local_semantic.ASSETS:
            (assets / name).write_bytes(name.encode())
        raw = root / 'raw.json'
        builder.save(raw, builder.read_json(builder.HERE / 'examples' / 'conversations.json'))
        cfg, plan = root / 'cfg.json', root / 'plan.json'
        builder.save(cfg, dict(format='builder-config-v1', owner='kit', shared=False, exclude=['held'],
                               sources=[dict(path=str(raw), platform='chatgpt')], model_dir=str(assets)))
        builder.save(plan, plan_for(cfg)[1])
        source, restored = root / 'original', root / 'copy'
        with patch.object(local_semantic, 'encoder', return_value=object()), \
             patch.object(local_semantic, 'encode', side_effect=fake_encode):
            built = builder.build(cfg, plan, source)
            self.assertEqual(set(built['files']), builder.BASE | builder.SEMANTIC)
            self.assertEqual(builder.restore(source, 'kit', restored), built)
            with closing(builder.open_release(restored, 'kit')) as db:
                result = mcp.call_tool(db, 'search_history', dict(query='Harbor', match='hybrid'))
                self.assertEqual(result[0]['match_used'], 'hybrid')
            (restored / 'local-semantic' / local_semantic.INDEX_FILENAME).write_bytes(b'stale')
            with self.assertRaises(ValueError):
                builder.open_release(restored, 'kit')
            with self.assertRaises(ValueError):
                builder.open_release(source, 'different')

    def test_simulated_local_encoder(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional NumPy is unavailable.')

        def fake_encode(texts, runtime):
            result = np.zeros((len(texts), 384), dtype=np.float32)
            for i, text in enumerate(texts):
                related = any(w in text.casefold() for w in ('prepared', 'finished', 'complete', 'lettering'))
                result[i, 0 if related else 1] = 1
            return result

        path = self.directory / 'local-semantic'
        path.mkdir()
        for name in local_semantic.ASSETS:
            (path / name).write_bytes(name.encode())
        with patch.object(local_semantic, 'encoder', return_value=object()) as encoder, \
             patch.object(local_semantic, 'encode', side_effect=fake_encode):
            db = memory.connect(self.directory / 'archive.sqlite3')
            self.addCleanup(db.close)
            with db:
                meta = local_semantic.build(db, path)
            self.assertEqual(meta, local_semantic.verify(self.db, path))
            self.assertEqual(meta['chunks']['assistant'], 4)
            for role, project, expected in [('assistant', 'Orchid', 'n3'), ('user', 'Saffron', 'n0')]:
                hits = self.call('search_history', query='finished', role=role, project=project,
                                 match='hybrid', diagnostics=True)
                self.assertEqual(hits['diagnostics']['match_used'], 'hybrid')
                self.assertEqual([r['sources'][0]['node'] for r in hits['results']], [expected])
            empty = self.call('search_history', query='finished', role='user', origin='chatgpt',
                              match='hybrid', diagnostics=True)
            self.assertEqual(empty['results'], [])
            self.assertIsNone(empty['diagnostics']['fallback_reason'])
            encoder.reset_mock()
            for name in (*local_semantic.ASSETS, local_semantic.INDEX_FILENAME):
                asset = path / name
                original = asset.read_bytes()
                asset.write_bytes(b'wrong')
                with self.assertRaises(ValueError):
                    local_semantic.verify(self.db, path)
                asset.write_bytes(original)
            # A reused offset map must fail even when its new file hash was recorded.
            index = path / local_semantic.INDEX_FILENAME
            original = index.read_bytes()
            with np.load(index, allow_pickle=False) as archive:
                data = dict(archive)
            data['spans'][0, 1] += 1
            np.savez(index, **data)
            altered = json.loads(json.dumps(meta))
            altered['sha256'].update(local_semantic.hashes({index.name: index.read_bytes()}))
            with db:
                db.execute("UPDATE builder_meta SET value=? WHERE key='local_semantic'", (json.dumps(altered),))
            with self.assertRaises(ValueError):
                local_semantic.verify(self.db, path)
            index.write_bytes(original)
            with db:
                db.execute("UPDATE builder_meta SET value=? WHERE key='local_semantic'", (json.dumps(meta),))
                db.execute("UPDATE builder_meta SET value='different' WHERE key='owner'")
            with self.assertRaises(ValueError):
                local_semantic.verify(self.db, path)
            encoder.assert_not_called()


if __name__ == '__main__':
    unittest.main()
