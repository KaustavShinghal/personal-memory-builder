"""Publish and read dated project views grounded in the archived ledger."""

import json
import math

from memory import digest
from screening import clean
from task_context import date_of, deadline, json_text, ledger_sources, timestamp_of, words

SCHEMA = '''
CREATE TABLE IF NOT EXISTS context_project_catalog (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, item_count INTEGER NOT NULL,
    first_seen REAL, last_seen REAL
);
CREATE TABLE IF NOT EXISTS context_project_members (
    project TEXT NOT NULL REFERENCES context_project_catalog(id) ON DELETE CASCADE,
    ledger_id TEXT NOT NULL REFERENCES ledger(id) ON DELETE CASCADE,
    observed_at REAL, PRIMARY KEY(project,ledger_id)
);
CREATE TABLE IF NOT EXISTS context_project_milestones (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES context_project_catalog(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, statement TEXT NOT NULL, observed_at REAL,
    evidence_ids TEXT NOT NULL, previous_ids TEXT NOT NULL, quality INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS context_milestones_project ON context_project_milestones(project, observed_at DESC);
CREATE INDEX IF NOT EXISTS context_members_project ON context_project_members(project, observed_at DESC);
CREATE TABLE IF NOT EXISTS context_rebuild_active (
    name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, details TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


def records_for(db, ids):
    records = []
    for key in ids:
        row = db.execute('''SELECT l.* FROM ledger l JOIN chats c ON c.id=l.chat_id
                            WHERE l.id=? AND c.private=0 AND l.status<>'dismissed' ''', (key,)).fetchone()
        if row is None:
            return []
        records.append(row)
    return records


def evidence_for(db, ids, cutoff):
    records = records_for(db, ids)
    if not records:
        return []
    proof = [ledger_sources(db, row, cutoff) for row in records]
    if any(not item for item in proof):
        return []
    refs = list({ref['id']:ref for group in proof for ref in group}.values())
    refs.sort(key=lambda ref:ref['timestamp'] or '',reverse=True)
    return sorted(refs,key=lambda ref:ref['role']!='user')


def publish(db, rows, names, result, cards):
    db.executescript(SCHEMA)
    existing = db.execute("SELECT fingerprint,details FROM context_rebuild_active WHERE name='current'").fetchone()
    if existing and existing['fingerprint']==result['fingerprint']:
        return json.loads(existing['details'])
    members, projects = [], {}
    for value in rows.values():
        group, observed = value['group'], value['observed']
        members.append((group,value['id'],observed))
        stats = projects.setdefault(group,[0,observed,observed])
        stats[0] += 1
        stats[1] = min(stats[1],observed)
        stats[2] = max(stats[2],observed)
    seen, milestones = set(), []
    for phase, priority in (('reduced',2),('mapped',1)):
        for event in result[phase]['events']:
            ids = [rows[ref]['id'] for ref in event['evidence']]
            event_time = max(rows[ref]['observed'] for ref in event['evidence'])
            previous = [rows[ref]['id'] for ref in event['previous'] if rows[ref]['observed']<=event_time]
            identifier = digest(json_text([event['project'],sorted(ids),event['kind']]))
            proof = evidence_for(db, ids, None)
            if not proof or not event['statement'].strip() or identifier in seen:
                continue
            seen.add(identifier)
            kind = event['kind'] if any(item['role']=='user' for item in proof) else 'reported_status'
            milestones.append((identifier,event['project'],kind,clean(event['statement']),event_time,
                               json_text(ids),json_text(previous),priority))
    if not cards or not milestones:
        raise ValueError('The synthesis needs both source-backed profile cards and timeline events.')
    details = {'candidates_linked':len(members),'project_or_topic_timelines':len(projects),
               'profile_cards':len(cards),'synthesized_events':len(milestones),
               'curated_projects':len({entry[1] for entry in milestones if entry[-1]==2})}
    db.execute('BEGIN IMMEDIATE')
    with db:
        db.execute('DELETE FROM context_project_catalog')
        db.executemany('INSERT INTO context_project_catalog VALUES (?,?,?,?,?)',
                       ((key,names[key],*counts) for key,counts in projects.items()))
        db.executemany('INSERT INTO context_project_members VALUES (?,?,?)',members)
        db.executemany('INSERT INTO context_project_milestones VALUES (?,?,?,?,?,?,?,?)',milestones)
        db.execute('''INSERT OR IGNORE INTO context_profiles(name,cards,updated_at)
            SELECT 'working-profile-before-rebuild',cards,updated_at FROM context_profiles WHERE name='working-profile' ''')
        db.execute('''INSERT INTO context_profiles(name,cards) VALUES ('working-profile',?)
            ON CONFLICT(name) DO UPDATE SET cards=excluded.cards,updated_at=CURRENT_TIMESTAMP''', (json_text(cards),))
        db.execute('''INSERT INTO context_rebuild_active(name,fingerprint,details) VALUES ('current',?,?)
            ON CONFLICT(name) DO UPDATE SET fingerprint=excluded.fingerprint,details=excluded.details,
            published_at=CURRENT_TIMESTAMP''',(result['fingerprint'],json_text(details)))
    return details


def match_projects(db, text, count=2, *, cutoff=None, named_only=False, allow_alias=False):
    if not text.strip() or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='context_project_catalog'").fetchone():
        return []
    request_words = words(text, include_numbers=allow_alias)
    request = set(request_words)
    phrase = ' ' + ' '.join(request_words) + ' '
    ranked = []
    for row in db.execute('''SELECT * FROM context_project_catalog
        WHERE ? IS NULL OR first_seen<=?''', (cutoff, cutoff)):
        name = words(row['name'], include_numbers=allow_alias)
        terms = set(name)
        matched = request & terms
        if not terms or not matched:
            continue
        exact = row['name'].casefold() == text.strip().casefold()
        named = (len(name) >= 2 or len(name[0]) >= 5) and ' ' + ' '.join(name) + ' ' in phrase
        alias = (allow_alias and not named and len(name) >= 3 and
                 name[-1] in {'research','setup','preparation','prerequisites','development','planning','review'} and
                 ' ' + ' '.join(name[:-1]) + ' ' in phrase)
        if not (exact or named or alias) and (named_only or len(matched) < len(terms)*0.67):
            continue
        score = 90*exact + 20*named + 12*alias + 4*len(matched) + len(matched)/math.sqrt(len(terms))
        ranked.append((score, row, set(name[:-1]) if alias else terms))
    ranked.sort(key=lambda item:(-item[0],item[1]['name']))
    selected = []
    selected_terms = []
    for score, row, terms in ranked:
        if not named_only and score < ranked[0][0]*0.72:
            break
        if named_only and any(terms <= previous for previous in selected_terms):
            continue
        selected.append(row)
        selected_terms.append(terms)
        if len(selected) == count:
            break
    return selected


def project_records(db, project, cutoff):
    return {row['id']: row['chat_id'] for row in db.execute('''SELECT l.id,l.chat_id
        FROM context_project_members p JOIN ledger l ON l.id=p.ledger_id JOIN chats c ON c.id=l.chat_id
        WHERE p.project=? AND c.private=0 AND l.status<>'dismissed'
        AND (? IS NULL OR l.observed_at<=?)''', (project, cutoff, cutoff))}


def project_chats(db, project, cutoff):
    return set(project_records(db, project, cutoff).values())


def timeline_evidence(db, project, cutoff, terms=(), limit=8, include_ledger=True):
    ranked = []
    for row in db.execute('''SELECT * FROM context_project_milestones
        WHERE project=? AND (? IS NULL OR observed_at<=?) ORDER BY quality DESC, observed_at DESC''',
                          (project['id'],cutoff,cutoff)):
        validity = evidence_for(db,json.loads(row['evidence_ids']),cutoff)
        if not validity:
            continue
        previous = evidence_for(db,json.loads(row['previous_ids']),cutoff)
        statement_terms = set(words(row['statement']))
        score = 1.8*row['quality']+sum(term in statement_terms for term in terms)
        ranked.append((score,row['observed_at'],{'project':project['name'],'kind':row['kind'],
                       'statement':row['statement'],'date':date_of(row['observed_at']),
                       'observed_at':timestamp_of(row['observed_at']),
                       'status':'source_linked_synthesis','previous':bool(previous)}, validity[:2]+previous[:1]))
    ranked.sort(key=lambda item:(-item[0],-item[1]))
    if include_ledger and limit is not None and len(ranked)<limit:
        for row in db.execute('''SELECT l.* FROM context_project_members p JOIN ledger l ON l.id=p.ledger_id
            WHERE p.project=? AND l.status<>'dismissed' AND (? IS NULL OR l.observed_at<=?)
            ORDER BY l.observed_at DESC LIMIT ?''',(project['id'],cutoff,cutoff,limit*4)):
            sources = ledger_sources(db,row,cutoff)
            if sources:
                ranked.append((0,row['observed_at'],{'project':project['name'],'kind':row['kind'],
                               'statement':clean(row['statement']),'date':date_of(row['observed_at']),
                               'observed_at':timestamp_of(row['observed_at']),
                               'status':row['status']},sources[:2]))
            if len(ranked)>=limit:
                break
    return [(item,refs) for _,_,item,refs in ranked[:limit]]


def get_project_timeline(db, project, as_of='', limit=12):
    cutoff = deadline(as_of)
    matches = match_projects(db,project,1,cutoff=cutoff)
    if not matches:
        return {'project':project,'as_of':as_of or None,'events':[],'sources':[]}
    target = matches[0]
    events, sources = [], {}
    for row,refs in timeline_evidence(db,target,cutoff,limit=limit):
        refs = [{**ref,'text':ref['text'][:600]} for ref in refs]
        sources.update({ref['id']:ref for ref in refs})
        events.append({**row,'evidence':[ref['id'] for ref in refs]})
    return {'project':target['name'],'as_of':as_of or None,'candidates':target['item_count'],
            'events':sorted(events,key=lambda row:row['observed_at'] or ''),'sources':list(sources.values())}
