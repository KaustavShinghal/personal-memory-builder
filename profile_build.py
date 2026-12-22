"""Compile portable, owner-reviewed companion indexes without network access."""
import copy
import json
from pathlib import Path
import re

import experience_index as exp
import evolution_index as evo
import decision_index as dec
import decision_journal as journal
import focus_index as focus
import development_profile as dev
from memory_inspection import Window
from task_context import json_text, deadline


ACTIVE_REVIEW = {'reviewed', 'approved', 'edited', 'revised'}
INACTIVE_REVIEW = {'paused', 'rejected', 'retired'}


def apply_review_states(spec):
    """Keep inactive owner decisions in the private spec, not in a served card."""
    spec = copy.deepcopy(spec)
    if any(not isinstance(spec.get(section, {}), dict) for section in
           ('experience','evolution','decisions','focus','development')):
        raise ValueError('Review sections must be objects')
    removed_events = set()
    for section, group, field in (('experience', 'episodes', 'points'),
                                  ('decisions', 'cases', 'events'),
                                  ('development', 'areas', 'evidence')):
        data = spec.get(section, {})
        if group not in data:
            continue
        cards, inactive = [], set()
        for card in data[group]:
            state = card.get('review_status')
            if state in INACTIVE_REVIEW:
                inactive.add(card['key'])
                removed_events.update(p if isinstance(p, str) else p['event'] for p in card.get(field, []))
            elif state in ACTIVE_REVIEW:
                cards.append(card)
            else:
                raise ValueError('Each review must have an explicit owner state')
        if inactive.intersection(c['key'] for c in cards):
            raise ValueError('Duplicate active and inactive review key')
        data[group] = cards
        if 'comparisons' in data:
            data['comparisons'] = [c for c in data['comparisons'] if not inactive.intersection(c['cases'])]
        if section == 'experience':
            for card in cards:
                card['related'] = [key for key in card['related'] if key not in inactive]
        if section == 'development':
            used = {p for c in cards for p in c['evidence']}
            for key in removed_events - used:
                data.get('events', {}).pop(key, None)
    retained = set(spec.get('development', {}).get('events', {})) | set(spec.get('evolution', {}).get('events', {}))
    for section, group, field in (('experience', 'episodes', 'points'), ('decisions', 'cases', 'events'),
                                  ('focus', 'projects', 'events')):
        retained.update(p['event'] for card in spec.get(section, {}).get(group, []) for p in card[field])
    for key in removed_events - retained:
        spec.get('events', {}).pop(key, None)
    return spec


def snapshot(db):
    """Return the archive bindings the owner must review before approving a spec."""
    return {'decision': dec.stamp(db), 'evolution': evo.signature(db), 'development': dev.archive_stamp(db)}


def evidence(db, events):
    if not isinstance(events, dict):
        raise ValueError('events must be a mapping')
    rows = {}
    for key, e in events.items():
        if not re.fullmatch(r'[a-z][a-z0-9_]*', key) or not isinstance(e, dict):
            raise ValueError('Invalid event key')
        if e.get('status') != 'reviewed':
            raise ValueError('Every cited event must be explicitly reviewed and not withdrawn')
        chat, node, quote = e['chat_id'], e['node'], e['quote']
        if not all(isinstance(x, str) and x for x in (chat, node, quote)):
            raise ValueError('Missing original event or quote')
        row = dev.lookup(db, chat, node)
        if not row or not row['text'] or row['text'].count(quote) != 1:
            raise ValueError('Quote must occur exactly once in the eligible original: ' + key)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='identity_review'").fetchone() and db.execute('SELECT 1 FROM identity_review WHERE chat_id=?', (chat,)).fetchone():
            raise ValueError('Source held for identity review: ' + key)
        start = row['text'].index(quote)
        end = start + len(quote)
        event = dict(chat_id=chat, node=node, kind='assistant_report' if row['role']=='assistant' else 'account',
                     label='Original conversation', note='', start=start, end=end,
                     signature=dev.event_signature(row), quote_hash=dev.fingerprint(quote))
        if not dev.checked(db, event, Window(), 'all'):
            raise ValueError('Ineligible original evidence: ' + key)
        rows[key] = (row, start, end)
    return rows


def compile_development(db, spec, ev):
    events = {}
    for key, entry in spec.get('events', {}).items():
        row, start, end = ev[key]
        kind = entry['kind']
        if kind not in dev.KINDS:
            raise ValueError('Invalid development kind')
        item = dict(chat_id=row['chat_id'], node=row['node'], kind=kind,
                    label=entry.get('label', 'Original conversation'), note=entry.get('note', ''),
                    start=start, end=end, signature=dev.event_signature(row),
                    quote_hash=dev.fingerprint(row['text'][start:end]))
        if not dev.checked(db, item, Window(), 'all'):
            raise ValueError('Invalid development evidence')
        events[key] = item
    areas = spec.get('areas', [])
    keys, used = set(), set()
    for area in areas:
        ids = area['evidence']
        if (area['key'] in keys or not 3 <= len(ids) <= 7 or len(set(ids)) != len(ids)
            or not set(ids) <= events.keys() or not area['limits'] or not set(area['limits']) < set(ids)
            or area['confidence'] not in ('moderate', 'strong')
            or not all(isinstance(area[k], str) and area[k].strip() for k in
                       ('subject', 'interpretation', 'caveat', 'why', 'experiment', 'reconsider'))):
            raise ValueError('Invalid development area')
        keys.add(area['key']); used.update(ids)
        if 'reviewed' in area or 'expires' in area:
            reviewed, expires = deadline(area.get('reviewed', '')), deadline(area.get('expires', ''))
            if not (reviewed and expires and max(ev[k][0]['created'] for k in ids) <= reviewed < expires):
                raise ValueError('Invalid development review window')
        if 'scope' in area and (not isinstance(area['scope'],str) or not area['scope'].strip()):
            raise ValueError('Invalid development scope')
    if used != set(events):
        raise ValueError('Orphan development observations')
    book = dict(format='personal-development-v1', stamp=dev.archive_stamp(db), events=events, areas=areas)
    cards = dev.collect(db, book, '', Window(), 'all', enforce_dates=False)
    if len(cards) != len(keys) or any(c['status'] != 'reviewed' for c in cards):
        raise ValueError('Insufficient independent development evidence')
    return book


def compile_profiles(db, directory: Path, spec: dict):
    """Write six new private companion files; reject stale or unreviewed annotations."""
    if not isinstance(spec, dict):
        raise ValueError('Review spec must be an object')
    allowed = {'bindings', 'events', 'experience', 'evolution', 'decisions', 'focus', 'development'}
    if set(spec) - allowed:
        raise ValueError('Unknown review section')
    directory = Path(directory).resolve()
    db_path = Path(db.execute('PRAGMA database_list').fetchone()[2]).resolve()
    if not directory.is_dir() or db_path.parent != directory:
        raise ValueError('Companions must be beside the database')
    names = [exp.FILENAME, evo.FILE, dec.FILE, journal.FILE, focus.FILE, dev.FILENAME]
    if any((directory / n).exists() or (directory / n).is_symlink() for n in names):
        raise ValueError('Refusing to overwrite existing companions or journal')
    spec = apply_review_states(spec)
    def reject_withdrawn(value):
        if isinstance(value, dict):
            # Rejected evolution versions are explicit historical review decisions.
            if (value.get('status') == 'withdrawn' or value.get('review_status') == 'withdrawn'
                or (value.get('status') == 'rejected' and 'support' not in value)):
                raise ValueError('Withdrawn or rejected review')
            for item in value.values():
                reject_withdrawn(item)
        elif isinstance(value, list):
            for item in value:
                reject_withdrawn(item)
    reject_withdrawn(spec)
    events = evidence(db, spec.get('events', {}))
    sections = [spec.get(k, {}) for k in ('experience', 'evolution', 'decisions', 'focus', 'development')]
    if any(not isinstance(s, dict) for s in sections):
        raise ValueError('Review sections must be objects')
    initial_snapshot = snapshot(db)
    if any(sections) or events:
        if spec.get('bindings') != initial_snapshot:
            raise ValueError('Archive changed or review bindings missing; recheck originals and bind again')
    experience, evolution, decisions, projects, development = copy.deepcopy(sections)
    allowed_sections = ({'episodes', 'comparisons'}, {'events', 'tracks', 'exclude_chats'},
                        {'cases', 'comparisons', 'exclude_chats'},
                        {'projects', 'connections', 'exclude_chats'}, {'events', 'areas'})
    if any(set(section) - allowed for section, allowed in zip(sections, allowed_sections)):
        raise ValueError('Unknown review field')
    for section, group in ((experience, 'episodes'), (decisions, 'cases'), (projects, 'projects'), (development, 'areas')):
        for card in section.get(group, []):
            if card.pop('review_status', None) not in ACTIVE_REVIEW:
                raise ValueError('Each review must be explicitly approved')
    used = set()
    def pick(key):
        if key not in events:
            raise ValueError('Unknown evidence key: ' + str(key))
        used.add(key)
        return events[key]
    for card in experience.get('episodes', []):
        pts = []
        for ref in card['points']:
            row, a, b = pick(ref['event'])
            pts.append(exp.point(row, ref['kind'], ref['state'], a, b))
        card['points'] = pts
    exp_book = exp.compile_index(db, {'episodes': experience.get('episodes', []), 'comparisons': experience.get('comparisons', [])})
    evspec = dict(schema=evo.FORMAT, reviewed_signature=evo.signature(db), events={},
                  tracks=evolution.get('tracks', []), exclude_chats=evolution.get('exclude_chats', []))
    erows = {(r['chat_id'], r['node']): r for r in evo.rows(db)}
    for key, item in evolution.get('events', {}).items():
        row, a, b = pick(key)
        full = erows.get((row['chat_id'], row['node']))
        if full is None or evo.exclusion(full):
            raise ValueError('Evolution source unavailable')
        evspec['events'][key] = evo.locate(full, a, b, item['kind'])
    evo_book = evo.compile_index(db, evspec)
    drows = {(r['chat_id'], r['node']): r for r in dec.stream(db)}
    def decision_point(ref):
        row, a, b = pick(ref['event'])
        full = drows.get((row['chat_id'], row['node']))
        if full is None:
            raise ValueError('Decision source unavailable')
        return dec.point(full, a, b, ref['stage'])
    for card in decisions.get('cases', []):
        card['events'] = [decision_point(p) for p in card['events']]
    dspec = dict(schema=dec.SCHEMA, reviewed_stamp=dec.stamp(db), cases=decisions.get('cases', []),
                 comparisons=decisions.get('comparisons', []), exclude_chats=decisions.get('exclude_chats', []))
    dec_book = dec.compile_book(db, dspec)
    for card in projects.get('projects', []):
        card['events'] = [decision_point(p) for p in card['events']]
    fspec = dict(schema=focus.SCHEMA, reviewed_stamp=dec_book['stamp'], projects=projects.get('projects', []),
                 connections=projects.get('connections', []), exclude_chats=projects.get('exclude_chats', []))
    focus_book = focus.compile_focus(db, fspec, book=dec_book)
    for key in development.get('events', {}):
        pick(key)
    dev_book = compile_development(db, development, events)
    if used != set(events):
        raise ValueError('Unused evidence; remove it or include it in a reviewed section')
    if snapshot(db) != initial_snapshot:
        raise ValueError('Archive changed during compilation')
    outputs = [exp_book, {'digest': dev.fingerprint(json.dumps(evo_book, sort_keys=True, ensure_ascii=False, separators=(',', ':'))), 'payload': evo_book},
               {'digest': dev.fingerprint(json_text(dec_book)), 'payload': dec_book}, journal.blank(),
               {'digest': dev.fingerprint(json_text(focus_book)), 'payload': focus_book}, dev_book]
    created = []
    try:
        for name, obj in zip(names, outputs):
            path = directory / name
            with path.open('x', encoding='utf8', newline='\n') as f:
                created.append(path)
                f.write(json_text(obj))
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return names
