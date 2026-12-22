"""Synthetic pottery and field drawing reviews across dates, sources and owners."""
from datetime import datetime, timezone
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
sys.path.insert(0, str(ROOT))

import advice_history
import development_profile as development
import evolution_profile as evolution
import experience_profile as experience
import outcome_history as outcomes
import profile_build as build
from coaching_packet import compact
from memory_inspection import Window


def stamp(day):
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()


class CoachingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.db = sqlite3.connect(self.folder / 'archive.sqlite')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''CREATE TABLE chats(id TEXT PRIMARY KEY,title TEXT,private INTEGER);
          CREATE TABLE history_registry(chat_id TEXT,origin TEXT,source TEXT,project TEXT,family TEXT);
          CREATE TABLE messages(chat_id TEXT,node TEXT,text TEXT,role TEXT,created REAL,branch_position INTEGER);
          CREATE TABLE identity_review(chat_id TEXT);
          CREATE TABLE builder_meta(key TEXT PRIMARY KEY,value TEXT);
          INSERT INTO builder_meta VALUES ('owner','sample-owner-a');''')
        records = [
            ('kiln', 'k1', 'I tested slower kiln drying and observed fewer cracks in the sample tiles.', 'user', '2025-01-02', 'chatgpt'),
            ('clay', 'c1', 'I tested a slower drying step and observed fewer cracks in the serving bowls.', 'user', '2025-02-05', 'claude'),
            ('glaze', 'g1', 'I observed that slower kiln drying did not help when the glaze was applied unevenly.', 'user', '2025-03-04', 'chatgpt'),
            ('drawing', 'd1', 'I tested a pencil layout before drawing and measured fewer erased outlines.', 'user', '2025-04-06', 'chatgpt'),
            ('kiln', 'k2', 'I observed that a covered drying rack produced fewer cracks on thicker tiles.', 'user', '2025-08-03', 'chatgpt'),
        ]
        self.events = {}
        for chat, node, text, role, day, origin in records:
            if chat not in {v['chat_id'] for v in self.events.values()}:
                self.db.execute('INSERT INTO chats VALUES (?,?,0)', (chat, chat))
                self.db.execute('INSERT INTO history_registry VALUES (?,?,?,?,?)', (chat, origin, 'invented', chat, chat))
            pos = self.db.execute('SELECT count(*) FROM messages WHERE chat_id=?', (chat,)).fetchone()[0]
            self.db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?)', (chat, node, text, role, stamp(day), pos))
            self.events[node] = dict(chat_id=chat, node=node, quote=text, status='reviewed')
        self.db.commit()

    def version(self):
        return dict(status='supported', terms=['kiln drying', 'cracked pottery'], subject='Kiln drying',
                    scope='Ceramic batches with comparable thickness', interpretation='Slower drying is a useful candidate for fewer cracks.',
                    basis='Two owner-reported trials from distinct projects.', alternative='Uneven glaze may explain cracks.',
                    when='For comparable batches', experiment='Compare two matched tiles.', reconsider='Reassess if the matched tiles crack equally.',
                    open='The cause has not been isolated.', support=['k1', 'c1'], limits=['g1'],
                    reviewed='2025-03-10', expires='2027-03-10')

    def spec(self, versions):
        ids = {k for v in versions for k in v['support'] + v['limits']}
        return dict(bindings=build.snapshot(self.db), events={k:self.events[k] for k in ids},
                    evolution=dict(events={k:dict(kind='experiment' if k in ('k1', 'c1') else 'account') for k in ids},
                                   tracks=[dict(key='kiln_trials', type='judgment', versions=versions)]))

    def test_reviewed_brief_complete_and_unrelated_opt_out(self):
        build.compile_profiles(self.db, self.folder, self.spec([self.version()]))
        result = compact(self.db, 'How should I approach kiln drying?', as_of='2025-06-01')
        self.assertEqual(result['status'], 'reviewed')
        self.assertEqual({r['node'] for r in result['sources']}, {'k1', 'c1', 'g1'})
        self.assertIn('Uneven glaze', result['reading'])
        self.assertIn('matched tiles', result['reading'])
        self.assertNotEqual(compact(self.db, 'How should I approach kiln drying?', as_of='2025-06-01', source='chatgpt')['status'], 'reviewed')
        self.assertNotEqual(compact(self.db, 'How should I approach kiln drying?', as_of='2025-02-01')['status'], 'reviewed')
        self.assertNotEqual(compact(self.db, 'How should I approach kiln drying?', as_of='2028-01-01')['status'], 'reviewed')
        self.assertEqual(compact(self.db, 'Just translate this phrase without my personal history: kiln drying')['status'], 'skip')
        self.assertNotEqual(compact(self.db, 'How should I approach field drawing?', as_of='2025-06-01')['status'], 'reviewed')

    def test_pause_and_revise_never_resurrect_old_card(self):
        version = self.version()
        pause = dict(version, status='paused', reviewed='2025-06-05')
        revision = dict(version, reviewed='2025-08-10', support=['k2', 'c1'],
                        interpretation='Consider a covered drying rack for thick tiles.')
        build.compile_profiles(self.db, self.folder, self.spec([version, pause, revision]))
        book = evolution.read(self.db)
        self.assertIsNotNone(book)
        self.assertEqual(evolution.reviews(self.db, book, Window(as_of='2025-06-01'), 'all')[0][1]['revision'], 1)
        self.assertEqual(evolution.reviews(self.db, book, Window(as_of='2025-07-01'), 'all'), [])
        active = evolution.reviews(self.db, book, Window(as_of='2025-09-01'), 'all')
        self.assertEqual(active[0][1]['revision'], 3)
        self.assertIn('covered drying rack', active[0][1]['interpretation'])
        self.assertEqual(evolution.reviews(self.db, book, Window(as_of='2025-09-01'), 'claude'), [])

    def test_rejected_development_card_is_withheld(self):
        spec = dict(bindings=build.snapshot(self.db), events={'d1':self.events['d1']},
                    development=dict(events={'d1':dict(kind='experiment')},
                                     areas=[dict(key='drawing', review_status='rejected', evidence=['d1'])]))
        build.compile_profiles(self.db, self.folder, spec)
        self.assertEqual(development.read_book(self.db)['areas'], [])
        self.assertEqual(development.read_book(self.db)['events'], {})

    def test_stale_uncited_correction_invalidates_every_review(self):
        build.compile_profiles(self.db, self.folder, self.spec([self.version()]))
        self.db.execute("UPDATE messages SET text='I changed the pencil layout method.' WHERE node='d1'")
        self.db.commit()
        for read in (development.read_book, evolution.read, advice_history.read, experience.read):
            with self.subTest(read=read.__module__):
                self.assertIsNone(read(self.db))

    def test_owner_change_and_identity_invalidate(self):
        build.compile_profiles(self.db, self.folder, self.spec([self.version()]))
        self.db.execute("UPDATE builder_meta SET value='sample-owner-b' WHERE key='owner'")
        self.db.commit()
        for read in (development.read_book, evolution.read, advice_history.read, experience.read):
            with self.subTest(read=read.__module__):
                self.assertIsNone(read(self.db))
        self.db.execute("UPDATE builder_meta SET value='sample-owner-a' WHERE key='owner'")
        self.db.execute("INSERT INTO identity_review VALUES ('glaze')")
        self.db.commit()
        self.assertIsNone(development.lookup(self.db, 'glaze', 'g1'))
        self.assertIsNone(evolution.read(self.db))

    def test_proposals_questions_and_rehearsal_are_distinct(self):
        self.assertEqual(outcomes.label('user','Did I test the drying rack?'), 'request_or_question')
        self.assertEqual(outcomes.label('user','I tried the drying rack.'), 'user_attempt')
        self.assertEqual(outcomes.label('user','I observed that the real run failed.'), 'user_account')
        self.assertEqual(outcomes.label('assistant','The rehearsal passed.'), 'reported_check')
        self.assertEqual(outcomes.label('assistant','I will test the drying rack.'), 'assistant_proposal')
        self.assertEqual(outcomes.label('user','I have not tested the drying rack.'), 'user_account')
        stages = outcomes.phases([dict(id='S1', kind='user_attempt'), dict(id='S2', kind='user_account')])
        self.assertEqual(stages, dict(user_attempts=['S1'], user_observations=['S2']))

    def test_prediction_replay_requires_matching_conditions_and_observation(self):
        import decision_journal as journal

        self.db.execute("INSERT INTO chats VALUES ('weaving','weaving',0)")
        self.db.execute("INSERT INTO history_registry VALUES ('weaving','chatgpt','invented','weaving','weaving')")
        rows = [('w1','I want to compare two weaving patterns.','user','2025-01-01'),
                ('w2','I recommend a small sample with equal length.','assistant','2025-01-02'),
                ('w3','I observed equal thread use before trying the new pattern.','user','2025-01-08'),
                ('w4','I tried the recommended weaving pattern on two samples.','user','2025-01-10'),
                ('w5','I observed equal thread use on the new samples.','user','2025-01-13')]
        for pos,(node,text,role,day) in enumerate(rows):
            self.db.execute('INSERT INTO messages VALUES (?,?,?,?,?,?)',('weaving',node,text,role,stamp(day),pos))
        self.db.commit()
        local_events={node:dict(chat_id='weaving',node=node,quote=text,status='reviewed')
                      for node,text,_,_ in rows[:2]}
        case=dict(key='weave',review_status='approved',terms=['weaving patterns'],subject='Weaving patterns',
                  scope='Compare samples of equal length',finding='A comparison was recommended.',
                  limit='A recommendation gives no result.',next_check='Try two equally sized samples.',
                  change_course_if='A matched comparison shows no improvement.',choice='unclear',execution='unconfirmed',
                  result='unknown',assessment='unknown',reviewed='2025-01-03',
                  events=[dict(event='w1',stage='goal'),dict(event='w2',stage='advice')])
        build.compile_profiles(self.db,self.folder,dict(bindings=build.snapshot(self.db),events=local_events,
                               decisions=dict(cases=[case])))
        book=advice_history.read(self.db)
        request=dict(kind='proposal',key='weave_test',case='weave',conditions='Equal sample length and thread type',
                     question='Will the pattern reduce thread use?',recommendation='Compare two samples.',
                     prediction='Thread use will be lower.',measure='Length of thread used',
                     would_reverse='Equal or greater use',when_to_check='After weaving matched samples')
        chain=journal.append(self.db,book,journal.blank(),request,now=stamp('2025-01-05'))
        def event(kind,node,value):
            text=next(r[1] for r in rows if r[0]==node)
            return dict(kind=kind,node=node,value=value,key='weave_test',chat_id='weaving',start=0,end=len(text),
                        reviewed=True,same_scope=True,same_conditions=True)
        with self.assertRaises(ValueError):
            journal.append(self.db,book,chain,dict(event('observation','w3','inconsistent'),same_conditions=False),
                           now=stamp('2025-01-09'))
        chain=journal.append(self.db,book,chain,event('observation','w3','inconsistent'),now=stamp('2025-01-09'))
        chain=journal.append(self.db,book,chain,event('attempt','w4','tried'),now=stamp('2025-01-11'))
        result=journal.visible(self.db,book,chain,Window(as_of='2025-01-12'),'all')[0]
        self.assertEqual(result['comparison'],'unknown')
        chain=journal.append(self.db,book,chain,event('observation','w5','inconsistent'),now=stamp('2025-01-14'))
        result=journal.visible(self.db,book,chain,Window(as_of='2025-01-15'),'all')[0]
        self.assertEqual(result['comparison'],'inconsistent')
        self.assertEqual(result['proposal']['conditions'],request['conditions'])
        self.assertEqual(result['states']['choice'],'unknown')


if __name__ == '__main__':
    unittest.main()
