"""Produce a bounded, private, source-first agenda for a human-assisted review."""
from datetime import datetime, timezone
from pathlib import Path

from builder import read_json
from decision_index import passage, valid
from development_profile import lookup
from profile_build import snapshot


def prepare(db, folder):
    import evolution_profile, experience_profile, advice_history

    signature = read_json(Path(folder) / 'release.json')['signature']
    buckets = {}
    for lead in db.execute("""SELECT l.chat_id,l.kind,
          json_extract(l.evidence,'$[0].node') AS node,json_extract(l.evidence,'$[0].quote') AS quote
          FROM ledger l WHERE l.status='candidate' ORDER BY l.observed_at DESC,l.id"""):
        row = lookup(db, lead['chat_id'], lead['node'])
        quote = lead['quote']
        if not row or row['role'] != 'user' or not quote or not valid(row) or row['text'].count(quote) != 1:
            continue
        start = row['text'].index(quote)
        if not passage(row, start, start + len(quote)):
            continue
        month = datetime.fromtimestamp(row['created'], timezone.utc).strftime('%Y-%m')
        key = (row['origin'], month, lead['kind'])
        group = buckets.setdefault(key, {'observations': 0, 'families': set(), 'latest': None, 'earlier': None})
        group['observations'] += 1
        group['families'].add(row['family'])
        ref = dict(chat_id=row['chat_id'], node=row['node'], observed_at=row['created'],
                   project=row['project'], role=row['role'], quote=quote, offset=start)
        if group['latest'] is None:
            group['latest'] = (row['family'], ref)
        elif group['latest'][0] != row['family']:
            group['earlier'] = ref

    groups = []
    for (origin, month, kind), data in sorted(buckets.items()):
        leads = [data['latest'][1]] + ([data['earlier']] if data['earlier'] else [])
        groups.append(dict(platform=origin, month=month, kind=kind, observations=data['observations'],
                           families=len(data['families']), inspect=leads,
                           review=dict(state='unreviewed', claim=None, scope=None,
                                       potential_support=leads, limiting_evidence=[], alternative=None,
                                       current_state=None, reconsider=None)))
    books = (evolution_profile.read(db), experience_profile.read(db), advice_history.read(db))
    if any(book is None for book in books):
        raise ValueError('Review queue requires current verified companion indexes; rebuild and verify first')
    evolution, experience, advice = books
    return dict(format='private-review-queue-v1', bindings=dict(snapshot(db), archive=signature),
                interpretation=('Unreviewed leads only. Reopen complete originals, identify the claim and scope, '
                                'look across projects and dates for independent support and limiting evidence, '
                                'and record an alternative and what would change it.'),
                observations=evolution['census'], experience=experience['census'], advice=advice['census'],
                groups=groups)
