"""Offline enrichment through a verified synthetic installation and fresh index."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import builder as b
import enrichment
from intake import plan_for

SCRIPT = b.HERE / 'enrichment.py'


class EnrichmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()
        cls.raw = cls.root / 'source.json'
        data = b.read_json(b.HERE / 'examples' / 'conversations.json')
        # Additional invented message containing a recognizable credential marker.
        data.append({
            'id': 'credential-example', 'title': 'Notes', 'current_node': 'credential-turn',
            'mapping': {'credential-turn': {'parent': None, 'message': {
                'author': {'role': 'user'}, 'create_time': 1736121600,
                'content': {'content_type': 'text', 'parts': ['The password=exampleXYZ123 is temporary.']}
            }}},
        })
        cls.raw.write_text(json.dumps(data), encoding='utf8')
        cls.cfg = {'format': 'builder-config-v1', 'owner': 'alpha', 'shared': False,
                   'exclude': ['held'], 'sources': [{'platform': 'chatgpt', 'path': str(cls.raw)}]}
        cls.config = cls.root / 'config.json'
        b.save(cls.config, cls.cfg)
        cls.plan = cls.root / 'plan.json'
        b.save(cls.plan, plan_for(cls.config)[1])
        cls.release = cls.root / 'release'
        b.build(cls.config, cls.plan, cls.release)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.run_root = Path(tempfile.mkdtemp(dir=self.root))
        self.work = self.run_root / 'batch'
        self.scope = self.run_root / 'scope.json'
        self.catalog = self.run_root / 'catalog.json'
        self.approval = None

    def run_cli(self, command, *args, ok=True, owner='alpha', release=None):
        proc = subprocess.run([sys.executable, '-B', str(SCRIPT), command, '--release',
                               str(release or self.release), '--owner', owner, *map(str, args)],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(proc.returncode == 0, ok, proc.stderr)
        return proc

    def choose(self, mode='candidates', all_records=False):
        self.run_cli('catalog', '--mode', mode, '--output', self.catalog)
        data = b.read_json(self.catalog)
        self.assertFalse(any(row['chat_id'] in ('held', 'credential-example') for row in data['records']))
        self.assertFalse(any(row['node'] == 'h2' for row in data['records']))
        self.assertNotIn('title', self.catalog.read_text(encoding='utf8'))
        selected = data['records'] if all_records else [row for row in data['records'] if row['node'] == 'h3']
        self.assertTrue(selected)
        scope = {'format': enrichment.FORMAT, 'owner': 'alpha', 'signature': data['signature'],
                 'mode': mode, 'source_ids': [row['id'] for row in selected],
                 'provider': 'Synthetic fixture service', 'data_handling': 'Synthetic response only; no upload.'}
        b.save(self.scope, scope)
        return scope

    def preview(self, mode='candidates', *extra, ok=True):
        proc = self.run_cli('preview', '--scope', self.scope, '--work', self.work, '--mode', mode,
                            '--model', 'fixture-model', '--input-rate', '1',
                            '--output-rate', '0' if mode == 'embeddings' else '2',
                            '--cap', '10', '--reserve-tokens', '100', '--max-input-tokens', '10000',
                            '--max-output-tokens', '100', '--max-chars', '1000', *extra, ok=ok)
        if ok:
            self.approval = json.loads(proc.stdout)['preview_digest']
        return proc

    def prepare(self, ok=True, approval=None):
        self.run_cli('prepare', '--scope', self.scope, '--work', self.work,
                     '--approval', approval or self.approval, ok=ok)

    def requests(self):
        return [json.loads(line) for line in (self.work / 'staged' / 'requests.jsonl').read_text(
            encoding='utf8').splitlines()]

    def response(self, *bodies):
        reqs = self.requests()
        self.assertEqual(len(reqs), len(bodies))
        rows = [{'custom_id': req['custom_id'],
                 'response': {'status_code': 200, 'request_id': f'fixture-{i}', 'body': body}}
                for i, (req, body) in enumerate(zip(reqs, bodies))]
        response = self.work / 'responses.jsonl'
        response.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf8')
        return response

    def reconcile(self, ok=True):
        self.run_cli('reconcile', '--scope', self.scope, '--work', self.work,
                     '--approval', self.approval, ok=ok)

    def candidate(self, quote='Wait for a signed proof.', finish='stop', **extra):
        return {'model': 'fixture-model', 'usage': {'prompt_tokens': 100, 'completion_tokens': 20,
                                                    'total_tokens': 120},
                'choices': [{'finish_reason': finish, 'message': {'content': json.dumps({
                    'candidates': [{'candidate': 'Check the print proof first.', 'quote': quote}]})}}], **extra}

    def verified(self):
        path = self.work / 'review' / 'verified.jsonl'
        return path, [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]

    def test_candidate_happy_and_screening_reaches_new_index(self):
        self.choose()
        self.preview()
        self.assertFalse((self.work / 'staged').exists())
        proposed = b.read_json(self.work / 'preview.json')
        self.assertEqual(len(proposed['requests']), 1)
        self.prepare(ok=False, approval='bad')
        self.prepare()
        staged = (self.work / 'staged' / 'requests.jsonl').read_text(encoding='utf8')
        self.assertIn('Wait for a signed proof.', staged)
        for denied in ('TangerineExcluded', 'The rehearsal passed. I recommend', 'green labels', 'exampleXYZ123'):
            self.assertNotIn(denied, staged)
        self.assertEqual(self.requests()[0], proposed['requests'][0]['request'])
        self.response(self.candidate())
        self.reconcile()
        path, rows = self.verified()
        row, = rows
        self.assertEqual((row['kind'], row['owner'], row['node'], row['quote']),
                         ('candidate', 'alpha', 'h3', 'Wait for a signed proof.'))
        usage = b.read_json(self.work / 'review' / 'usage.json')
        self.assertEqual(usage['cost_at_declared_rates'], 0.00014)
        self.reconcile(ok=False)

        cfg = dict(self.cfg, candidate_file=str(path), reviewed_candidates={row['id']: 'decision'})
        new_cfg, new_plan, new_release = (self.run_root / n for n in ('cfg.json', 'plan.json', 'release'))
        b.save(new_cfg, cfg)
        b.save(new_plan, plan_for(new_cfg)[1])
        b.build(new_cfg, new_plan, new_release)
        with closing(b.open_release(new_release, 'alpha')) as db:
            indexed = db.execute('SELECT statement,status FROM ledger WHERE id=?', (row['id'],)).fetchone()
            self.assertEqual(tuple(indexed), ('Check the print proof first.', 'candidate'))
            self.assertIsNone(db.execute("SELECT 1 FROM messages WHERE chat_id='held'").fetchone())

    def test_bad_quotes_truncation_and_misbound_models_fail(self):
        self.choose()
        self.preview()
        self.prepare()
        for body in (self.candidate('made up'), self.candidate(finish='length'),
                     dict(self.candidate(), model='other'),
                     dict(self.candidate(), usage={'prompt_tokens': 10, 'completion_tokens': 5000,
                                                   'total_tokens': 5010}),
                     dict(self.candidate(), usage=None)):
            self.response(body)
            self.reconcile(ok=False)
            self.assertFalse((self.work / 'review').exists())

    def test_missing_duplicate_changed_scope_or_requests_fail(self):
        scope = self.choose()
        self.preview()
        self.prepare()
        response = self.response(self.candidate())
        original = response.read_text(encoding='utf8')
        response.write_text(original * 2, encoding='utf8')
        self.reconcile(ok=False)
        response.write_text('', encoding='utf8')
        self.reconcile(ok=False)
        response.write_text(original, encoding='utf8')
        altered = json.loads(original)
        altered['custom_id'] = 'unrelated-request'
        response.write_text(json.dumps(altered) + '\n', encoding='utf8')
        self.reconcile(ok=False)
        response.write_text(original, encoding='utf8')
        staged = self.work / 'staged' / 'requests.jsonl'
        requests = staged.read_text(encoding='utf8')
        staged.write_text(requests.replace('fixture-model', 'other'), encoding='utf8')
        self.reconcile(ok=False)
        staged.write_text(requests, encoding='utf8')
        self.scope.write_text(json.dumps(dict(scope, provider='other')), encoding='utf8')
        self.reconcile(ok=False)

    def test_embedding(self):
        self.choose('embeddings')
        self.preview('embeddings')
        self.prepare()
        body = {'model': 'fixture-model', 'usage': {'prompt_tokens': 20, 'total_tokens': 20},
                'data': [{'index': 0, 'embedding': [0.1, 0.2]}]}
        self.response(dict(body, data=[{'index': 0, 'embedding': [0, 0]}]))
        self.reconcile(ok=False)
        self.response(body)
        self.reconcile()
        _, rows = self.verified()
        row, = rows
        self.assertEqual((row['kind'], row['owner'], row['vector']), ('embedding', 'alpha', [0.1, 0.2]))

    def test_cap_and_token_limit(self):
        self.choose()
        self.preview('candidates', '--input-rate', '1000000', '--cap', '0.01', ok=False)
        self.assertFalse(self.work.exists())
        self.preview('candidates', '--max-input-tokens', '1', ok=False)
        self.assertFalse(self.work.exists())
        self.preview('candidates', '--max-chars', '1', ok=False)
        self.assertFalse(self.work.exists())

    def test_unknown_record_owner_and_release_rejected(self):
        scope = self.choose()
        scope['source_ids'] = ['0' * 64]
        self.scope.write_text(json.dumps(scope), encoding='utf8')
        self.preview(ok=False)
        self.run_cli('catalog', '--mode', 'candidates', '--output', self.run_root / 'wrong.json',
                     ok=False, owner='bravo')
        self.run_cli('catalog', '--mode', 'candidates', '--output', self.run_root / 'raw.json',
                     ok=False, release=self.release / 'archive.sqlite3')
        copied = self.run_root / 'tampered-release'
        shutil.copytree(self.release, copied)
        with (copied / 'evolution-v1.json').open('a', encoding='utf8') as file:
            file.write('tampered')
        self.run_cli('catalog', '--mode', 'candidates', '--output', self.run_root / 'tampered.json',
                     ok=False, release=copied)

    def test_duplicate_provider_response_identity_fails(self):
        self.choose(all_records=True)
        self.preview()
        self.prepare()
        body = self.candidate()
        body['choices'][0]['message']['content'] = json.dumps({'candidates': []})
        path = self.response(*[body for _req in self.requests()])
        responses = [json.loads(line) for line in path.read_text(encoding='utf8').splitlines()]
        for response in responses:
            response['response']['request_id'] = 'duplicate'
        path.write_text(''.join(json.dumps(row) + '\n' for row in responses), encoding='utf8')
        self.reconcile(ok=False)


if __name__ == '__main__':
    unittest.main()
