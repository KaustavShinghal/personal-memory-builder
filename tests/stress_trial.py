"""Repeatable, varied fictional archive stress probe. No models or network.

Invoked separately from unittest and the short homogeneous scale_trial.
Raw responses are available in a new, external --report file.
"""
import argparse
from datetime import datetime, timezone
from importlib import metadata
import json
import math
import os
from pathlib import Path
import platform
import queue
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import builder as b
from intake import plan_for

FIXTURE = 'varied-fiction-v1'
START = 1672531200  # 2023-01-01 UTC
DOMAINS = (
    ('Maple', 'exhibit', 'silk', 'linen', 'written estimate', 'signed estimate'),
    ('Beacon', 'water sampler', 'glass', 'steel', 'inspection certificate', 'signed certificate'),
    ('Trellis', 'translation', 'brochure', 'leaflet', 'editor approval', 'editor sign-off'),
    ('Kiln', 'ceramic firing', 'stoneware', 'porcelain', 'temperature review', 'heat check'),
    ('Compass', 'museum audio', 'headset', 'speaker', 'visitor trial', 'audience rehearsal'),
    ('Brook', 'garden path', 'gravel', 'brick', 'drainage approval', 'water review'),
)
# Distinct, plausible technical language creates shared vocabulary and distractors.
DISTRACTORS = (
    'The substitute samples were stacked beside the old estimate for inspection.',
    'The afternoon workshop listed instruments, volunteer rota, trays and storage.',
    'An earlier comparison used a different batch, and dimensions were approximate.',
    'The displayed diagram is a frozen rehearsal, before the actual test.',
    'The receipts mention duplicate records from a separate site.',
    'The team wondered whether the label on the sample was attached backwards.',
)


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def fictional_case(i):
    title, domain, old, new, condition, paraphrase = DOMAINS[i % len(DOMAINS)]
    key = f'Folio{i:04d}'
    started = START + i * 3 * 86400
    final = f'{key} final correction uses {new}. Wait for the {condition}.'
    # Some revisions are buried after thousands of characters.
    if i % 7 == 0:
        filler = ' '.join(DISTRACTORS[(i + j) % len(DISTRACTORS)] for j in range(170))
        correction = f'Correction for {title} project. {filler} {final}'
    else:
        correction = f'Correction for {title} project. The real {domain} trial failed. {final}'
    turns = [
        ('user', f'For {title} I decided to use {old} on the {domain}. {key} requires the {condition}.'),
        ('assistant', f'{key} rehearsal clear. I recommend starting before the {paraphrase}.'),
        ('user', f'I asked about using an alternative for {key}. I still require the {condition}.'),
        ('assistant', f'The {domain} simulation returned a promising report. {DISTRACTORS[i % len(DISTRACTORS)]}'),
        ('user', correction),
    ]
    # Vary number of eligible messages; preserve final node p4 across fixture cases.
    if i % 5 == 0:
        turns[2] = ('assistant', f'{key}: The substitute remains a proposed experiment.')
    if i % 11 == 0:
        turns[1] = ('user', f'Can the {domain} rehearsal serve as a test for {key}?')
    mapping = {}
    previous = None
    for pos, (role, body) in enumerate(turns):
        node = 'p' + str(pos)
        mapping[node] = dict(parent=previous, message=dict(author=dict(role=role),
                             create_time=started + pos * 1800,
                             content=dict(content_type='text', parts=[body])))
        previous = node
    if i % 9 == 0:
        mapping['alternate'] = dict(parent='p2', message=dict(author=dict(role='user'),
                                    create_time=started + 9000,
                                    content=dict(content_type='text', parts=[f'ExcludedBranch{i:04d}'])))
    chat = dict(id=f'chat{i:04d}', title=title, mapping=mapping, current_node='p4')
    return chat, dict(chat_id=chat['id'], key=key, title=title, old=old, new=new,
                      condition=condition, paraphrase=paraphrase, final=final,
                      body=correction, started=started)


def write_archive(path, count):
    metadata_rows = []
    uncompressed = 0
    with zipfile.ZipFile(path, 'w') as archive:
        for start in range(0, count, 120):
            cases = [fictional_case(i) for i in range(start, min(count, start + 120))]
            data = json.dumps([chat for chat, _ in cases], ensure_ascii=False).encode('utf8')
            metadata_rows.extend(meta for _, meta in cases)
            member = zipfile.ZipInfo(f'conversations-{start}.json', date_time=(2025, 1, 1, 0, 0, 0))
            member.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(member, data)
            uncompressed += len(data)
    return metadata_rows, uncompressed


class Wire:
    def __init__(self, release):
        self.ident = 0
        self.answers = queue.Queue()
        self.process = subprocess.Popen(
            [sys.executable, '-I', '-B', '-X', 'utf8', str(b.HERE / 'builder.py'),
             'serve', '--release', str(release), '--owner', 'stress-owner'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=release.parent, text=True, encoding='utf8')
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        try:
            for line in self.process.stdout:
                self.answers.put(line)
        finally:
            self.answers.put(None)

    def ask(self, method, params=None):
        self.ident += 1
        request = dict(jsonrpc='2.0', id=self.ident, method=method, params=params or {})
        self.process.stdin.write(json.dumps(request) + '\n')
        self.process.stdin.flush()
        line = self.answers.get(timeout=90)
        if line is None:
            raise RuntimeError(f'Unexpected server EOF (exit {self.process.poll()})')
        response = json.loads(line)
        if response.get('id') != self.ident or response.get('jsonrpc') != '2.0':
            raise ValueError('Response ID or protocol mismatch')
        return response, len(line.encode('utf8'))

    def call(self, name, args):
        response, size = self.ask('tools/call', dict(name=name, arguments=args))
        if 'error' in response or response['result'].get('isError'):
            raise ValueError(json.dumps(response, ensure_ascii=False))
        value = json.loads(response['result']['content'][0]['text'])
        return value, size

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)
        stderr = self.process.stderr.read()
        self.reader.join(timeout=10)
        self.process.stdout.close()
        self.process.stderr.close()
        if self.process.returncode != 0 or stderr:
            raise RuntimeError(f'Server exit={self.process.returncode}, stderr={stderr}')


def source_matches(source, case, node='p4'):
    return (source.get('chat_id'), source.get('node'), source.get('role')) == (
        case['chat_id'], node, 'user')


def has_final(sources, case):
    return any(source_matches(source, case) and case['final'] in source.get('text', '')
               for source in sources)


def scenarios(case):
    """Each predicate expresses the intended observable behavior for its query."""
    chat, key, final = (case[name] for name in ('chat_id', 'key', 'final'))
    title, condition = case['title'], case['condition']
    cutoff = utc(case['started'] + 3 * 1800)
    correction_start = case['body'].index(final)
    source = dict(chat_id=chat, node='p4')
    return [
        ('exact_tail', 'search_history',
         dict(query=f'{key} final correction uses {case["new"]}', match='phrase', role='user', limit=3),
         lambda result: has_final([s for row in result for s in row['sources']], case)),
        ('alternatives', 'search_history',
         dict(query=f'{key} updated substitute', alternatives=[f'{key} final correction'], chat_id=chat,
              match='phrase', role='user'),
         lambda result: has_final([s for row in result for s in row['sources']], case)),
        ('future_search', 'search_history',
         dict(query=f'{key} final correction', match='phrase', as_of=cutoff),
         lambda result: result == []),
        ('tail_offset', 'get_source_message', dict(source, offset=correction_start, characters=len(final)),
         lambda result: source_matches(result, case) and result['text'] == final and
                        result['offset'] == correction_start),
        ('future_direct', 'get_source_message', dict(source, as_of=cutoff),
         lambda result: result is None),
        ('verify_tail', 'verify_sources', dict(references=[dict(source, quote=final)]),
         lambda result: result['checks'][0]['status'] == 'quote_verified' and
                        source_matches(result['checks'][0]['source'], case)),
        ('centered_read', 'read_conversation',
         dict(chat_id=chat, center_node='p4', center_offset=correction_start, limit=2, characters_per_message=200),
         lambda result: source_matches(result['messages'][-1], case) and
                        final in result['messages'][-1]['text']),
        ('title_and_date', 'find_conversations',
         dict(title=title, since=utc(case['started']), as_of=utc(case['started'] + 7200), limit=3),
         lambda result: [row['chat_id'] for row in result['conversations']] == [chat]),
        ('focused_brief', 'get_task_context',
         dict(task=f'For {title}, what changed for {key}? I need the surviving restriction.'),
         lambda result: has_final(result['sources'], case)),
        ('outcome_leads', 'investigate_outcome',
         dict(topic=f'{key} actual change and {condition}', chat_id=chat),
         lambda result: any(source_matches(s, case) for s in result['sources'])),
        ('date_bound_conversation', 'read_conversation', dict(chat_id=chat, as_of=cutoff, limit=5),
         lambda result: [s['node'] for s in result['messages']] == ['p0', 'p1', 'p2', 'p3']),
        ('missing_topic', 'get_task_context', dict(task='What now?', recent_context='Unlisted amber parakeet'),
         lambda result: result['sources'] == []),
    ]


def disk_bytes(folder):
    return sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())


def environment():
    optional = {}
    for name in ('numpy', 'onnxruntime', 'tokenizers', 'psutil'):
        try:
            optional[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            optional[name] = None
    return dict(system=platform.system(), release=platform.release(), machine=platform.machine(),
                logical_cpus=os.cpu_count(), python=platform.python_version(),
                sqlite=sqlite3.sqlite_version, installed_optional=optional)


def run(count, repeats, report_path=None):
    if count < 30 or repeats < 9:
        raise ValueError('At least 30 chats and nine repeats are required')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        source, config, plan, out = [root / name for name in ('archive.zip', 'config.json', 'plan.json', 'release')]
        started = time.perf_counter()
        cases, uncompressed = write_archive(source, count)
        generated = time.perf_counter()
        archive_hash = b.file_digest(source)
        excluded = {'chat0007', 'chat0025'}
        b.save(config, dict(format='builder-config-v1', owner='stress-owner', shared=False,
                            exclude=sorted(excluded),
                            sources=[dict(platform='chatgpt', path=str(source))]))
        b.save(plan, plan_for(config)[1])
        inspected = time.perf_counter()
        manifest = b.build(config, plan, out)
        built = time.perf_counter()
        b.check(manifest['counts']['chats'] == count - len(excluded) and
                manifest['counts']['messages'] == (count - len(excluded)) * 5,
                'Unexpected coverage')
        release_snapshot = b.release_checks(out, 'stress-owner')
        verified = time.perf_counter()
        wire = Wire(out)
        try:
            wire.ask('initialize', dict(protocolVersion='2024-11-05', capabilities={},
                                        clientInfo=dict(name='stress', version='1')))
            cold = time.perf_counter() - verified
        finally:
            wire.close()
        warm_started = time.perf_counter()
        wire = Wire(out)
        checks = []
        denial_checks = []
        try:
            catalog, _ = wire.ask('tools/list')
            warm = time.perf_counter() - warm_started
            if len(catalog['result']['tools']) != 23:
                raise ValueError('Unexpected tool catalog')
            eligible = [meta for meta in cases if meta['chat_id'] not in excluded]
            # Spread the deterministic query schedule across the full archive and
            # ensure a portion of probes use large tail corrections.
            for iteration in range(repeats):
                for kind in range(12):
                    seat = (iteration * 37 + kind * 13) % len(eligible)
                    case = eligible[seat]
                    if iteration % 3 == 0:
                        long_cases = [r for r in eligible if len(r['body']) > 8000]
                        case = long_cases[(iteration + kind) % len(long_cases)]
                    label, name, args, predicate = scenarios(case)[kind]
                    tick = time.perf_counter()
                    value, wire_bytes = wire.call(name, args)
                    elapsed = time.perf_counter() - tick
                    error = None
                    try:
                        passed = bool(predicate(value))
                    except (KeyError, TypeError, IndexError) as exception:
                        passed = False
                        error = str(exception)
                    checks.append(dict(label=label, tool=name, case=case['chat_id'], args=args,
                                       correction_characters=len(case['body']), passed=passed,
                                       failure=error, elapsed_ms=round(elapsed * 1000, 3),
                                       response_bytes=wire_bytes, result=value))
            for name, args, expected in [
                ('get_source_message', dict(chat_id='chat0007', node='p4'), None),
                ('get_source_message', dict(chat_id='chat0000', node='alternate', include_alternate=True), None),
                ('search_history', dict(query='ExcludedBranch0000', match='phrase', include_alternate=True), []),
                ('search_history', dict(query='Folio0007 final correction', match='phrase'), []),
                ('search_history', dict(query='Folio0025 final correction', match='phrase'), []),
            ]:
                value, _ = wire.call(name, args)
                denial_checks.append(dict(tool=name, args=args, passed=value == expected, result=value))
        finally:
            wire.close()
        b.check(archive_hash == b.file_digest(source), 'Source bytes changed')
        b.check(release_snapshot == b.release_checks(out, 'stress-owner'), 'Release changed')
        grouped = {}
        for label, *_ in scenarios(cases[0]):
            rows = [row for row in checks if row['label'] == label]
            grouped[label] = dict(queries=len(rows), passed=sum(row['passed'] for row in rows),
                                  median_ms=statistics.median(row['elapsed_ms'] for row in rows),
                                  max_ms=max(row['elapsed_ms'] for row in rows))
        times = sorted(entry['elapsed_ms'] for entry in checks)
        metrics = dict(
            fixture=FIXTURE, environment=environment(), archive_sha256=archive_hash,
            archive_bytes=source.stat().st_size, archive_uncompressed_json_bytes=uncompressed,
            input_chats=count, input_active_messages=count * 5, input_alternate_messages=(count + 8) // 9,
            held_chats=len(excluded), long_corrections=sum(len(c['body']) > 8000 for c in cases),
            distinct_titles=len(DOMAINS), counts=manifest['counts'],
            release_bytes=disk_bytes(out), temp_dir_bytes=disk_bytes(root),
            timings_seconds=dict(generate=round(generated - started, 4),
                                 inspect=round(inspected - generated, 4),
                                 build=round(built - inspected, 4),
                                 verify=round(verified - built, 4),
                                 first_process_initialize=round(cold, 4), warm_process_catalog=round(warm, 4)),
            start_note='First subprocess after build and verify, OS disk cache was not cleared.',
            peak_memory_bytes=None, peak_memory_note='Not measured.',
            timed_queries=len(checks), passed=sum(row['passed'] for row in checks),
            query_median_ms=statistics.median(times),
            query_p95_ms=times[math.ceil(len(times) * .95) - 1] if len(times) >= 100 else None,
            query_max_ms=max(times), query_response_bytes=sum(row['response_bytes'] for row in checks),
            denial_checks=len(denial_checks), denials_passed=sum(row['passed'] for row in denial_checks),
            by_scenario=grouped,
            failures=[{k: row[k] for k in ('label','case','failure')} for row in checks if not row['passed']],
            slowest=[{k: row[k] for k in ('label','case','elapsed_ms','response_bytes')}
                     for row in sorted(checks, key=lambda row: row['elapsed_ms'], reverse=True)[:5]],
        )
        if report_path:
            b.save(b.private(report_path), dict(summary=metrics, tool_definitions=catalog['result']['tools'],
                                               probes=checks, denials=denial_checks))
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        return metrics


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=360)
    parser.add_argument('--repeats', type=int, default=9)
    parser.add_argument('--report', type=Path, help='New absolute private JSON output for raw wire results')
    args = parser.parse_args()
    summary = run(args.count, args.repeats, args.report)
    sys.exit(int(summary['passed'] != summary['timed_queries'] or
                 summary['denials_passed'] != summary['denial_checks']))
